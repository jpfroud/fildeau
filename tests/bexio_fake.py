"""Faux bexio (research.md R11, contracts/bexio-api.md) : essais et kit local, sans réseau.

Dans les essais, la fixture ``bexio_fake`` le met à la place de ``apps.bexio.client.transport`` ;
chaque demande reçue est gardée (``requests``) pour les essais de contrat. Au kit, le même faux
est servi en HTTP (``python tests/bexio_fake.py 8080 [hôte]``), avec la page d'autorisation
du navigateur et quelques adresses de pilotage (``/_kit/…``) ; le kit et les parcours E2E
l'emploient ainsi. Données fictives seulement.
Aucun import de Django : le kit le lance seul.
"""

import base64
import hashlib
import itertools
import json
import secrets
import sys
import threading
from dataclasses import dataclass, field
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

AUTH = "/realms/bexio/protocol/openid-connect/auth"
TOKEN = "/realms/bexio/protocol/openid-connect/token"
REVOKE = "/realms/bexio/protocol/openid-connect/revoke"
OPEN_OFFER = 3


@dataclass(frozen=True)
class Reply:
    """Même forme que ``apps.bexio.client.Reply``."""

    status: int
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    truncated: bool = False


@dataclass(frozen=True)
class Seen:
    """Une demande reçue, telle que Fildeau l'a envoyée."""

    method: str
    path: str
    query: dict
    headers: dict
    json: object
    form: dict
    host: str = ""


def _json(status, data, **headers):
    return Reply(status, {"content-type": "application/json", **headers}, json.dumps(data).encode())


class FakeBexio:
    def __init__(self):
        self.requests: list[Seen] = []
        # down, slow, maintenance, rate_limited, unauthorized, forbidden, garbage, huge, wrong_shape
        self.mode = ""
        self.retry_after = "120"
        self.lose_next_create = False
        self.give_refresh = True
        self.bad_access = None  # jeton d'accès malformé rendu à la place du vrai (sécurité, C5)
        self.expires_in = 3600
        self.scope = (
            "openid offline_access company_profile contact_edit kb_invoice_edit kb_offer_show "
            "article_show"
        )
        self.company = {"id": 7, "name": "Exemple Sanitaire SA"}
        self.user_id = 3
        self.codes: dict[str, dict] = {}
        self.access: set[str] = set()
        self.refresh: set[str] = set()
        self.revoked: list[str] = []
        self._ids = itertools.count(100)
        self.articles = {
            501: {
                "id": 501,
                "intern_code": "MO-01",
                "intern_name": "Main-d'œuvre installateur",
                "sale_price": "105.00",
                "tax_id": 16,
                "unit_id": 2,
            },
            502: {
                "id": 502,
                "intern_code": "MO-02",
                "intern_name": "Main-d'œuvre aide",
                "sale_price": "80.00",
                "tax_id": 16,
                "unit_id": 2,
            },
        }
        self.contacts: dict[int, dict] = {}
        self.invoices: dict[int, dict] = {}
        self.offers: dict[int, dict] = {}
        self.payments: dict[int, list] = {}
        self.add_contact("Exemple Gérance SA", street="Rue des Essais", number="12")
        self.add_contact("Exemple Gérance SA", street="Avenue Fictive", number="3")
        self.add_contact("Camille Exemple", kind=2, street="Chemin du Test", number="5")

    # --- Données ---------------------------------------------------------------------------

    def add_contact(
        self, name, *, kind=1, street="", number="", postcode="1200", city="Genève", mail=""
    ):
        number_id = next(self._ids)
        self.contacts[number_id] = {
            "id": number_id,
            "nr": str(1000 + number_id),
            "contact_type_id": kind,
            "name_1": name,
            "name_2": "",
            "street_name": street,
            "house_number": number,
            "postcode": postcode,
            "city": city,
            "mail": mail,
        }
        return self.contacts[number_id]

    def add_offer(self, title, *, contact_id, total="12500.00", status=OPEN_OFFER):
        number_id = next(self._ids)
        self.offers[number_id] = {
            "id": number_id,
            "document_nr": f"AN-{number_id:05d}",
            "title": title,
            "contact_id": contact_id,
            "total": total,
            "kb_item_status_id": status,
            "is_valid_from": "2026-12-01",
        }
        return self.offers[number_id]

    def add_invoice(
        self,
        *,
        api_reference="",
        document_nr=None,
        status=7,
        total="0.00",
        contact_id=None,
        positions=(),
    ):
        number_id = next(self._ids)
        self.invoices[number_id] = {
            "id": number_id,
            "document_nr": document_nr or f"RE-{number_id:05d}",
            "kb_item_status_id": status,
            "total": total,
            "api_reference": api_reference,
            "contact_id": contact_id,
            "positions": list(positions),
        }
        return self.invoices[number_id]

    def invoice_by_reference(self, reference):
        found = [item for item in self.invoices.values() if item["api_reference"] == reference]
        return found[0] if len(found) == 1 else None

    def set_status(self, invoice_id, status):
        self.invoices[invoice_id]["kb_item_status_id"] = status

    def delete_invoice(self, invoice_id):
        del self.invoices[invoice_id]

    def add_payment(self, invoice_id, day):
        self.payments.setdefault(invoice_id, []).append({"date": day})

    def seen(self, path=None, method=None):
        return [
            item
            for item in self.requests
            if (path is None or item.path == path) and (method is None or item.method == method)
        ]

    # --- Autorisation (page du navigateur) --------------------------------------------------

    def authorize(self, params: dict) -> str:
        """Page d'autorisation : la Direction accepte, un code à usage unique revient."""
        assert params["response_type"] == "code"
        assert params["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(16)
        self.codes[code] = {
            "challenge": params["code_challenge"],
            "redirect_uri": params["redirect_uri"],
            "client_id": params["client_id"],
        }
        return code

    # --- Transport ---------------------------------------------------------------------------

    def __call__(self, method, url, *, headers, body, timeout):
        parts = urlsplit(url)
        query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
        kind = headers.get("Content-Type", "")
        payload = json.loads(body) if body and kind == "application/json" else None
        form = (
            {key: values[-1] for key, values in parse_qs(body.decode()).items()}
            if body and kind == "application/x-www-form-urlencoded"
            else {}
        )
        self.requests.append(
            Seen(method, parts.path, query, dict(headers), payload, form, parts.netloc)
        )
        if self.mode == "down":
            raise ConnectionRefusedError("faux bexio en panne")
        if self.mode == "slow":
            raise TimeoutError("faux bexio trop lent")
        if self.mode == "maintenance":
            return _json(503, {"error": "maintenance"})
        if self.mode == "rate_limited":
            return _json(429, {"error": "too many"}, **{"retry-after": self.retry_after})
        if self.mode == "garbage":
            return Reply(200, {"content-type": "text/html"}, b"<html>pas du JSON</html>")
        if self.mode == "huge":
            return Reply(200, {"content-type": "application/json"}, b"[" * 10, truncated=True)
        if self.mode == "wrong_shape" and parts.path.startswith(("/2.0/", "/3.0/")):
            # JSON valable de la mauvaise forme : une liste pour une lecture, un objet pour une
            # recherche ou une création (revue GStack du lot F13).
            return _json(200, [] if method == "GET" else {})
        if parts.path == TOKEN:
            return self._token(form)
        if parts.path == REVOKE:
            self.revoked.append(form.get("token", ""))
            self.refresh.discard(form.get("token", ""))
            return Reply(200)
        token = headers.get("Authorization", "").removeprefix("Bearer ")
        if self.mode == "unauthorized" or token not in self.access:
            return _json(401, {"error": "unauthorized"})
        if self.mode == "forbidden":
            return _json(403, {"error": "forbidden"})
        return self._api(method, parts.path, payload)

    def _token(self, form):
        if not form.get("client_id") or not form.get("client_secret"):
            return _json(401, {"error": "invalid_client"})
        grant = form.get("grant_type")
        if grant == "authorization_code":
            code = self.codes.pop(form.get("code", ""), None)
            verifier = form.get("code_verifier", "")
            digest = hashlib.sha256(verifier.encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            if (
                code is None
                or code["redirect_uri"] != form.get("redirect_uri")
                or code["challenge"] != challenge
            ):
                return _json(400, {"error": "invalid_grant"})
        elif grant == "refresh_token":
            if form.get("refresh_token") not in self.refresh:
                return _json(400, {"error": "invalid_grant"})
            if self.give_refresh:
                self.refresh.discard(form["refresh_token"])
        else:
            return _json(400, {"error": "unsupported_grant_type"})
        access = "faux-acces-" + secrets.token_urlsafe(12)
        self.access.add(access)
        answer = {
            "access_token": access,
            "expires_in": self.expires_in,
            "token_type": "Bearer",
            "scope": self.scope,
        }
        if self.bad_access is not None:
            answer["access_token"] = self.bad_access
        if grant == "authorization_code" or self.give_refresh:
            refresh = "faux-renouvellement-" + secrets.token_urlsafe(12)
            self.refresh.add(refresh)
            answer["refresh_token"] = refresh
        return _json(200, answer)

    def _api(self, method, path, payload):
        parts = path.strip("/").split("/")
        if path == "/3.0/users/me":
            return _json(200, {"id": self.user_id, "firstname": "Sacha", "lastname": "Exemple"})
        if path == "/2.0/company_profile":
            return _json(200, [self.company])
        if path == "/2.0/article/search" and method == "POST":
            return _json(200, _search(self.articles.values(), payload))
        if len(parts) == 3 and parts[1] == "article" and method == "GET":
            return self._one(self.articles, parts[2])
        if path == "/2.0/contact/search" and method == "POST":
            return _json(200, _search(self.contacts.values(), payload))
        if path == "/2.0/contact" and method == "POST":
            created = self.add_contact(
                payload["name_1"],
                kind=payload["contact_type_id"],
                street=payload.get("street_name", ""),
                number=payload.get("house_number", ""),
                postcode=payload.get("postcode", ""),
                city=payload.get("city", ""),
                mail=payload.get("mail", ""),
            )
            return _json(201, {"id": created["id"], "nr": created["nr"]})
        if len(parts) == 3 and parts[1] == "contact" and method == "GET":
            return self._one(self.contacts, parts[2])
        if path == "/2.0/kb_invoice/search" and method == "POST":
            return _json(200, _search(self.invoices.values(), payload))
        if path == "/2.0/kb_invoice" and method == "POST":
            created = self.add_invoice(
                api_reference=payload.get("api_reference", ""),
                contact_id=payload.get("contact_id"),
                positions=payload.get("positions", ()),
            )
            if self.lose_next_create:
                self.lose_next_create = False
                raise TimeoutError("réponse perdue après la création")
            return _json(201, created)
        if len(parts) == 4 and parts[1] == "kb_invoice" and parts[3] == "payment":
            return _json(200, self.payments.get(int(parts[2]), []))
        if len(parts) == 3 and parts[1] == "kb_invoice" and method == "GET":
            return self._one(self.invoices, parts[2])
        if path == "/2.0/kb_offer/search" and method == "POST":
            return _json(200, _search(self.offers.values(), payload))
        return _json(404, {"error": "not found"})

    @staticmethod
    def _one(table, key):
        item = table.get(int(key)) if key.isdigit() else None
        return _json(200, item) if item else _json(404, {"error": "not found"})


def _search(rows, criteria):
    found = []
    for row in rows:
        ok = True
        for rule in criteria or []:
            value = str(row.get(rule["field"], ""))
            wanted = str(rule["value"])
            if rule.get("criteria") == "like":
                ok = ok and wanted.lower() in value.lower()
            else:
                ok = ok and value == wanted
        if ok:
            found.append(row)
    return found


# --- Kit local : le même faux servi en HTTP ----------------------------------------------------


def _page(title, body):
    return (
        "<!doctype html><html lang='fr'><meta charset='utf-8'><title>Faux bexio</title>"
        f"<body style='font-family:sans-serif;margin:3rem'><h1>{escape(title)}</h1>{body}"
        "</body></html>"
    ).encode()


def serve(port: int, host: str = "127.0.0.1") -> None:
    """Sert le faux ; un verrou : le faux n'est pas fait pour deux demandes à la fois."""
    fake = FakeBexio()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, reply):
            self.send_response(reply.status)
            for key, value in reply.headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(reply.body)))
            self.end_headers()
            self.wfile.write(reply.body)

        def _forward(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = dict(self.headers.items())
            url = f"http://kit{self.path}"
            try:
                with lock:
                    reply = fake(self.command, url, headers=headers, body=body, timeout=10)
                self._send(reply)
            except OSError:
                self.close_connection = True

        def do_GET(self):
            parts = urlsplit(self.path)
            query = {key: values[-1] for key, values in parse_qs(parts.query).items()}
            if parts.path == AUTH:
                with lock:
                    code = fake.authorize(query)
                back, state = query["redirect_uri"], query.get("state", "")
                accept = f"{back}?{urlencode({'code': code, 'state': state})}"
                refuse = f"{back}?{urlencode({'error': 'access_denied', 'state': state})}"
                body = (
                    "<p>Fildeau demande l'accès au compte « Exemple Sanitaire SA ».</p>"
                    f"<p><a href='{escape(accept)}'>Autoriser</a> · "
                    f"<a href='{escape(refuse)}'>Refuser</a></p>"
                )
                return self._send(
                    Reply(200, {"content-type": "text/html"}, _page("Faux bexio", body))
                )
            # Les adresses de contrôle prennent le verrou des appels transmis : le kit et l'E2E ne
            # lisent jamais un état à moitié changé (convergence, T056).
            if parts.path == "/_kit/mode":
                with lock:
                    fake.mode = query.get("value", "")
                    reply = _json(200, {"mode": fake.mode})
                return self._send(reply)
            if parts.path == "/_kit/status":
                with lock:
                    fake.set_status(int(query["id"]), int(query["value"]))
                    reply = _json(200, fake.invoices[int(query["id"])])
                return self._send(reply)
            if parts.path == "/_kit/contact":
                with lock:
                    added = fake.add_contact(query["name"], kind=int(query.get("kind", "1")))
                return self._send(_json(200, added))
            if parts.path == "/_kit/invoices":
                with lock:
                    reply = _json(200, list(fake.invoices.values()))
                return self._send(reply)
            return self._forward()

        def do_POST(self):
            return self._forward()

        def log_message(self, *args):
            return

    fake.add_offer("Rénovation salle de bains", contact_id=next(iter(fake.contacts)))
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    # « python tests/bexio_fake.py PORT [HÔTE] » : 127.0.0.1 par défaut ; le kit, dans son
    # conteneur, écoute sur toutes ses interfaces (« 0.0.0.0 », jamais sur le poste lui-même).
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8080, *sys.argv[2:3])
