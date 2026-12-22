"""Devis acceptés de bexio proposés à la création d'un chantier (US6 ; FR-040, FR-041 ; R10).

Lecture seule : une recherche des devis à l'état 3 (accepté), rien n'est écrit ni dans bexio ni
dans Fildeau. Un devis « déjà lié » est un devis dont le numéro est la référence du devis d'un
chantier (casse et espaces ignorés) : aucune table de plus. « Utiliser ce devis » rouvre
« Nouveau chantier » avec des valeurs de départ que le formulaire des chantiers contrôle.
"""

from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlencode

from django.db.models.functions import Lower
from django.urls import reverse

from apps.worksites.finance import chf
from apps.worksites.models import MAX_NAME, MAX_REFERENCE, Worksite

from .client import read_amount, read_id
from .connection import Api
from .models import ContactLink

ACCEPTED = 3  # kb_item_status_id d'un devis accepté (contracts/bexio-api.md)
SHOWN = 20  # FR-040


@dataclass(frozen=True)
class Quote:
    number: str
    title: str
    amount_text: str
    client: object | None  # demandeur relié au contact du devis, s'il est le seul
    url: str


def _reference(value) -> str:
    return " ".join(str(value or "").split())


def _amount(value) -> Decimal | None:
    """Total d'un devis : au centime, positif, dans la colonne du montant (sécurité, C6)."""
    amount = read_amount(value)
    return amount if amount is not None and amount >= 0 else None


def _int(value) -> int | None:
    """Identifiant lu dans bexio (devis, contact) : entier positif borné, jamais une erreur."""
    return read_id({"id": value})


def _clients(connection, contact_ids) -> dict:
    """Le demandeur relié à chaque contact, quand il n'y en a qu'un (sinon rien d'imposé)."""
    found: dict[int, list] = {}
    links = ContactLink.objects.filter(
        company_id=connection.company_id, contact_id__in=contact_ids
    ).select_related("requester")
    for link in links:
        found.setdefault(link.contact_id, []).append(link.requester)
    return {contact: rows[0] for contact, rows in found.items() if len(rows) == 1}


def accepted(connection) -> list[Quote]:
    """Au plus 20 devis acceptés non encore liés, les plus récents d'abord (R10)."""
    rows = Api(connection).post(
        "/2.0/kb_offer/search?limit=50",
        [{"field": "kb_item_status_id", "value": ACCEPTED, "criteria": "="}],
        expect=list,
    )
    rows = [
        row
        for row in rows
        if isinstance(row, dict)
        and _int(row.get("id")) is not None
        and _reference(row.get("document_nr"))
    ]
    numbers = {_reference(row["document_nr"]).lower() for row in rows}
    used = set(
        Worksite.objects.annotate(reference=Lower("quote_reference"))
        .filter(reference__in=numbers)
        .values_list("reference", flat=True)
    )
    rows = [row for row in rows if _reference(row["document_nr"]).lower() not in used]
    rows.sort(key=lambda row: (str(row.get("is_valid_from") or ""), _int(row["id"])), reverse=True)
    rows = rows[:SHOWN]
    contacts = {_int(row.get("contact_id")) for row in rows} - {None}
    clients = _clients(connection, contacts)
    create = reverse("worksites:create")
    quotes = []
    for row in rows:
        number = _reference(row["document_nr"])
        title = _reference(row.get("title"))
        amount = _amount(row.get("total"))
        client = clients.get(_int(row.get("contact_id")))
        values = {"nom": title[:MAX_NAME], "devis": number[:MAX_REFERENCE]}
        if amount is not None:
            values["montant"] = format(amount, "f")
        if client is not None:
            values["client"] = client.pk
        quotes.append(
            Quote(
                number=number,
                title=title,
                amount_text=chf(amount) if amount is not None else "",
                client=client,
                url=f"{create}?{urlencode(values)}",
            )
        )
    return quotes
