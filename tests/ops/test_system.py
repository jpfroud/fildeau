"""Appels réels de la commande fildeau (classe System) : sous-processus sans shell."""

import contextlib
import http.server
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time

import pytest

from tests.ops.fakes import fildeau


class HealthHandler(http.server.BaseHTTPRequestHandler):
    """/ok répond comme /healthz en service, /ko comme une base injoignable."""

    def do_GET(self):  # noqa: N802 (nom imposé par http.server)
        if self.path == "/casse":
            self.wfile.write(b"PAS HTTP\r\n\r\n")  # ligne d'état mal formée
            return
        answers = {"/ok": (200, b'{"status": "ok"}'), "/ko": (503, b'{"status": "unavailable"}')}
        status, body = answers.get(self.path, (404, b"pas de page"))
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_probe_is_true_only_for_a_healthy_answer():
    """FR-054 : seul « ok » compte ; erreur, page inattendue ou serveur absent : injoignable."""
    server = http.server.HTTPServer(("127.0.0.1", 0), HealthHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        system = fildeau.System()
        assert system.probe(base + "/ok") is True
        assert system.probe(base + "/ko") is False
        assert system.probe(base + "/autre") is False
        assert system.probe(base + "/casse") is False
    finally:
        server.shutdown()
        server.server_close()
    assert fildeau.System().probe(base + "/ok") is False


def test_run_returns_the_output_and_the_code():
    script = "import sys; print('ok'); sys.exit(3)"
    result = fildeau.System().run([sys.executable, "-c", script])
    assert (result.returncode, result.stdout.strip()) == (3, "ok")


def test_run_streams_files_without_loading_them(tmp_path):
    source = tmp_path / "entree"
    source.write_bytes(b"dump fictif")
    target = tmp_path / "sortie"
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    result = fildeau.System().run(
        [sys.executable, "-c", script], stdin_path=source, stdout_path=target
    )
    assert (result.returncode, result.stdout) == (0, "")
    assert target.read_bytes() == b"dump fictif"


def test_missing_program_is_reported():
    assert fildeau.System().run(["fildeau-commande-absente"]).returncode == 127


def test_log_is_timestamped_on_stderr(capsys, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "test")  # comme sous systemd : pas de syslog
    fildeau.System().log("étape : backup")
    assert capsys.readouterr().err.rstrip().endswith("étape : backup")


# --- Surveillance (spec 006) : signal avec corps, API de GitHub, disque, certificat ---------


class SignalHandler(http.server.BaseHTTPRequestHandler):
    """Service d'alerte simulé : /ping et /ping/fail acceptent (« OK »), le reste non."""

    received: list[tuple[str, str, str | None, str]] = []

    def do_GET(self):  # noqa: N802 (nom imposé par http.server)
        self.received.append(("GET", self.path, None, ""))
        self.answer()

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        self.received.append(("POST", self.path, self.headers.get("Content-Type"), body))
        self.answer()

    def answer(self):
        answers = {
            "/ping": (200, b"OK"),
            "/ping/fail": (200, b"OK"),
            "/refus": (200, b"not found"),
            "/api": (200, b'{"workflow_runs": []}'),
            "/api/casse": (200, b"{pas du json"),
        }
        status, body = answers.get(self.path, (404, b"not found"))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def local_service(handler):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def test_notify_posts_the_body_and_says_whether_it_was_accepted():
    SignalHandler.received = []
    system = fildeau.System()
    with local_service(SignalHandler) as base:
        assert system.notify(base + "/ping") is True
        assert system.notify(base + "/ping/fail", "Disque rempli à 90 %") is True
        assert system.notify(base + "/refus", "corps") is False
        with pytest.raises(OSError):
            system.notify(base + "/inconnu")
    assert SignalHandler.received[:2] == [
        ("GET", "/ping", None, ""),
        ("POST", "/ping/fail", "text/plain; charset=utf-8", "Disque rempli à 90 %"),
    ]


def test_fetch_json_reads_the_answer_or_gives_none():
    system = fildeau.System()
    with local_service(SignalHandler) as base:
        assert system.fetch_json(base + "/api") == {"workflow_runs": []}
        assert system.fetch_json(base + "/api/casse") is None
        assert system.fetch_json(base + "/inconnu") is None
    assert system.fetch_json(base + "/api") is None


def test_disk_usage_is_the_used_share_of_the_file_system(tmp_path):
    device, percent = fildeau.System().disk_usage(str(tmp_path))
    assert device == tmp_path.stat().st_dev
    assert 0 <= percent <= 100
    assert fildeau.System().disk_usage(str(tmp_path / "absent")) is None


def test_epoch_is_the_real_time():
    assert abs(fildeau.System().epoch() - time.time()) < 5


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl absent")
def test_certificate_expiry_reads_the_certificate_of_the_site(tmp_path):
    """Certificat de test de 30 jours pour localhost, servi en TLS sur un port local."""
    key, certificate = tmp_path / "cle.pem", tmp_path / "certificat.pem"
    command = [
        shutil.which("openssl"), "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
        "-keyout", str(key), "-out", str(certificate),
    ]  # fmt: skip
    subprocess.run(command, check=True, capture_output=True)  # noqa: S603 (arguments fixes)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def serve():
        for _ in range(2):
            connection, _ = listener.accept()
            with contextlib.suppress(OSError), context.wrap_socket(connection, server_side=True):
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    system = fildeau.System()
    try:
        expiry = system.certificate_expiry("localhost", port, cafile=str(certificate))
        # Certificat inconnu des autorités : refusé, comme par un navigateur.
        assert system.certificate_expiry("localhost", port) is None
    finally:
        thread.join(timeout=10)
        listener.close()
    assert expiry is not None
    assert abs(expiry - (time.time() + 30 * 86400)) < 2 * 86400
    assert system.certificate_expiry("localhost", port) is None  # plus rien n'écoute
