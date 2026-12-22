"""Contrat avec bexio (contracts/bexio-api.md ; T010) : ce que Fildeau a le droit d'envoyer.

Chaque demande reçue par le faux (méthode, hôte, chemin, paramètres, en-têtes, champs) est
comparée à ce tableau, dans l'essai de contrat et après chaque essai du dossier (conftest.py).
"""

import re

from tests.bexio_fake import Seen

AUTH, API = "auth.bexio.com", "api.bexio.com"
OIDC = "/realms/bexio/protocol/openid-connect"
TOKEN_FORMS = (
    {"grant_type", "code", "redirect_uri", "client_id", "client_secret", "code_verifier"},
    {"grant_type", "refresh_token", "client_id", "client_secret"},
)
CONTACT_FIELDS = {
    "contact_type_id",
    "name_1",
    "user_id",
    "owner_id",
    "street_name",
    "house_number",
    "postcode",
    "city",
    "mail",
    "phone_fixed",
}
INVOICE_FIELDS = {"contact_id", "user_id", "title", "api_reference", "positions"}
TEXT_LINE = {"type", "text", "show_pos_nr"}
ARTICLE_LINE = {"type", "article_id", "amount", "unit_id", "unit_price", "tax_id"}


class Row:
    """Une ligne du contrat : ``body`` vaut ``None``, ``form``, ``json`` ou ``search``."""

    def __init__(self, method, host, path, body=None, fields=(), criteria=(), limit=False):
        self.method, self.host, self.path = method, host, re.compile(path)
        self.body, self.fields, self.criteria, self.limit = body, fields, set(criteria), limit

    def matches(self, seen: Seen) -> bool:
        return (seen.method, seen.host) == (self.method, self.host) and bool(
            self.path.fullmatch(seen.path)
        )


CONTRACT = {
    "jeton": Row("POST", AUTH, f"{OIDC}/token", "form", TOKEN_FORMS),
    "révocation": Row(
        "POST",
        AUTH,
        f"{OIDC}/revoke",
        "form",
        ({"token", "token_type_hint", "client_id", "client_secret"},),
    ),
    "utilisateur": Row("GET", API, r"/3\.0/users/me"),
    "entreprise": Row("GET", API, r"/2\.0/company_profile"),
    "articles": Row(
        "POST",
        API,
        r"/2\.0/article/search",
        "search",
        {"intern_name", "intern_code"},
        ["like"],
        True,
    ),
    "article": Row("GET", API, r"/2\.0/article/[0-9]+"),
    "contacts": Row("POST", API, r"/2\.0/contact/search", "search", {"name_1"}, ["like"], True),
    "contact": Row("GET", API, r"/2\.0/contact/[0-9]+"),
    "nouveau contact": Row("POST", API, r"/2\.0/contact", "json", CONTACT_FIELDS),
    "factures": Row(
        "POST", API, r"/2\.0/kb_invoice/search", "search", {"api_reference", "document_nr"}, ["="]
    ),
    "nouvelle facture": Row("POST", API, r"/2\.0/kb_invoice", "json", INVOICE_FIELDS),
    "facture": Row("GET", API, r"/2\.0/kb_invoice/[0-9]+"),
    "paiements": Row("GET", API, r"/2\.0/kb_invoice/[0-9]+/payment"),
    "devis": Row(
        "POST", API, r"/2\.0/kb_offer/search", "search", {"kb_item_status_id"}, ["="], True
    ),
}


def _positions(lines) -> list[str]:
    if not isinstance(lines, list) or not 0 < len(lines) <= 150:
        return ["150 lignes au plus, une au moins"]
    wrong = []
    for line in lines:
        kind = line.get("type") if isinstance(line, dict) else None
        if kind == "KbPositionText":
            if set(line) != TEXT_LINE or len(line["text"]) > 1000 or line["show_pos_nr"]:
                wrong.append(f"ligne de texte : {sorted(line)}")
        elif kind != "KbPositionArticle" or set(line) != ARTICLE_LINE:
            wrong.append(f"ligne inconnue : {line!r}")
    return wrong


def _body(row: Row, seen: Seen) -> list[str]:
    if row.body is None:
        return [] if seen.json is None and not seen.form else ["corps inattendu"]
    if row.body == "form":
        return [] if set(seen.form) in row.fields else [f"champs : {sorted(seen.form)}"]
    if row.body == "json":
        if not isinstance(seen.json, dict) or set(seen.json) != row.fields:
            return [f"champs : {sorted(seen.json or {})}"]
        return _positions(seen.json["positions"]) if "positions" in row.fields else []
    rules = seen.json if isinstance(seen.json, list) and seen.json else [None]
    return [
        f"recherche : {rule!r}"
        for rule in rules
        if not isinstance(rule, dict)
        or set(rule) != {"field", "value", "criteria"}
        or rule["field"] not in row.fields
        or rule["criteria"] not in row.criteria
    ]


def _headers(row: Row, seen: Seen) -> list[str]:
    headers = {key.lower(): value for key, value in seen.headers.items()}
    wrong = []
    if headers.get("accept") != "application/json" or headers.get("user-agent") != "Fildeau":
        wrong.append("Accept ou User-Agent")
    bearer = headers.get("authorization", "").startswith("Bearer ")
    if bearer != (row.host == API):
        wrong.append("Authorization")
    kind = {"form": "application/x-www-form-urlencoded", "json": "application/json"}.get(
        row.body, "application/json"
    )
    if row.body and headers.get("content-type") != kind:
        wrong.append("Content-Type")
    return wrong


def breaches(seen: Seen) -> list[str]:
    """Écarts d'une demande au contrat ; une liste vide si elle s'y tient."""
    rows = [row for row in CONTRACT.values() if row.matches(seen)]
    if len(rows) != 1:
        return [f"hors contrat : {seen.method} {seen.host}{seen.path}"]
    row = rows[0]
    wrong = _headers(row, seen) + _body(row, seen)
    allowed = {"limit"} if row.limit else set()
    if not set(seen.query) <= allowed or (
        "limit" in seen.query and not seen.query["limit"].isdigit()
    ):
        wrong.append(f"paramètres : {sorted(seen.query)}")
    return [f"{seen.method} {seen.path} : {text}" for text in wrong]


def rows_used(requests) -> set[str]:
    return {name for name, row in CONTRACT.items() for seen in requests if row.matches(seen)}
