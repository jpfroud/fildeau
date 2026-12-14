"""Site simulé pour la sonde de mise en ligne (scripts/deploy_probe.py, D-078).

Serveur HTTP local, sans aucune donnée : /healthz donne la version courante, la page de
connexion répond 200 et toute autre adresse renvoie vers la connexion, comme une page protégée
demandée sans session. Une réponse peut être imposée pour une adresse.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION_OLD = "1" * 40
VERSION_NEW = "2" * 40


class FakeSite:
    def __init__(self) -> None:
        self.version = VERSION_OLD
        self.health_status = 200
        # Adresse -> (statut, Location) imposés.
        self.pages: dict[str, tuple[int, str]] = {}
        self.absolute_location = False
        self.requests: list[str] = []
        self.lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                with site.lock:
                    site.requests.append(self.path)
                    status, location, body = site.answer(self.path)
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args) -> None:
                """Aucun journal : la sortie des tests reste lisible."""

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def answer(self, path: str) -> tuple[int, str, bytes]:
        if path in self.pages:
            status, location = self.pages[path]
            return status, location, b""
        if path == "/healthz":
            if self.health_status != 200:
                return self.health_status, "", b'{"status": "unavailable"}'
            return 200, "", json.dumps({"status": "ok", "version": self.version}).encode()
        if path == "/connexion/":
            return 200, "", b"<!doctype html><title>Connexion</title>"
        location = f"/connexion/?next={path}"
        return 302, (self.url + location if self.absolute_location else location), b""

    def __enter__(self) -> FakeSite:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()
