"""Appels réels de la commande fildeau (classe System) : sous-processus sans shell."""

import http.server
import sys
import threading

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
