"""Liens entre le répertoire et les contacts de bexio (US3, FR-010 à FR-014).

Aucun choix automatique : un lien n'existe qu'après un choix explicite du bureau, et le contact
choisi est relu dans bexio par son identifiant avant d'être gardé. Les homonymes sont signalés.
Chaque geste est au journal (ancien et nouveau numéro), sans autre donnée du contact.
"""

import re
import unicodedata
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.directory.services import complete_requester

from .client import bexio_id, creating
from .connection import Api
from .models import ContactLink

SEARCH_MAX = 20
COMPANY, PERSON = 1, 2


@dataclass(frozen=True)
class Contact:
    id: int
    nr: str
    name: str
    address: str
    mail: str
    person: bool
    homonym: bool = False


def _key(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _text(row: dict, key: str, limit: int = 200) -> str:
    """Un champ d'un contact lu dans bexio : toujours du texte, borné (revue de sécurité, C6)."""
    value = row.get(key)
    return str(value)[:limit] if value else ""


def _contact(row: dict, homonym: bool = False) -> Contact:
    name = " ".join(part for part in (_text(row, "name_1"), _text(row, "name_2")) if part)
    street = " ".join(
        part for part in (_text(row, "street_name"), _text(row, "house_number")) if part
    )
    town = " ".join(part for part in (_text(row, "postcode"), _text(row, "city")) if part)
    return Contact(
        id=bexio_id(row),
        nr=_text(row, "nr", 50),
        name=name.strip(),
        address=", ".join(part for part in (street, town) if part),
        mail=_text(row, "mail", 254),
        person=row.get("contact_type_id") == PERSON,
        homonym=homonym,
    )


def search(connection, text: str) -> list[Contact]:
    """Contacts dont le nom contient ``text`` (20 au plus) ; les homonymes sont marqués."""
    rows = Api(connection).post(
        f"/2.0/contact/search?limit={SEARCH_MAX}",
        [{"field": "name_1", "value": text, "criteria": "like"}],
        expect=list,
    )
    rows = [row for row in rows if isinstance(row, dict) and row.get("id")][:SEARCH_MAX]
    keys = [_key(str(row.get("name_1", ""))) for row in rows]
    return [_contact(row, keys.count(key) > 1) for row, key in zip(rows, keys, strict=True)]


def read(connection, contact_id: int, api: Api | None = None) -> Contact:
    """``api`` : celle d'un geste qui en lit plusieurs, son temps compté en une fois."""
    return _contact((api or Api(connection)).get(f"/2.0/contact/{int(contact_id)}", expect=dict))


def current_link(requester, connection) -> tuple[ContactLink | None, bool]:
    """Le lien du demandeur, et vrai s'il concerne une autre entreprise bexio (alors ignoré).

    Sans connexion du tout (déconnecté), le lien noté reste visible, sans action (analyse I1).
    """
    link = ContactLink.objects.filter(requester=requester).first()
    if link is None:
        return None, False
    if connection is not None and link.company_id != connection.company_id:
        return None, True
    return link, False


@transaction.atomic
def link(requester, contact: Contact, *, connection, actor) -> ContactLink:
    old = ContactLink.objects.select_for_update().filter(requester=requester).first()
    old_nr = old.contact_nr if old else ""
    ContactLink.objects.filter(requester=requester).delete()
    created = ContactLink.objects.create(
        requester=requester,
        company_id=connection.company_id,
        contact_id=contact.id,
        contact_nr=contact.nr[:50],
        contact_name=contact.name[:255],
        linked_by=actor,
        linked_at=timezone.now(),
    )
    record(
        "bexio.contact_link",
        actor=actor,
        object_type="requester",
        object_id=requester.pk,
        old_value=old_nr,
        new_value=contact.nr,
    )
    return created


@transaction.atomic
def unlink(requester, *, actor) -> bool:
    old = ContactLink.objects.select_for_update().filter(requester=requester).first()
    if old is None:
        return False
    old.delete()
    record(
        "bexio.contact_unlink",
        actor=actor,
        object_type="requester",
        object_id=requester.pk,
        old_value=old.contact_nr,
    )
    return True


def create(requester, data: dict, *, connection, actor) -> ContactLink:
    """Crée le contact dans bexio à partir de la fiche relue par le bureau, puis le relie."""
    body = {
        "contact_type_id": PERSON if data["person"] else COMPANY,
        "name_1": data["name"],
        "user_id": connection.bexio_user_id,
        "owner_id": connection.bexio_user_id,
        "street_name": data.get("street", ""),
        "house_number": data.get("number", ""),
        "postcode": data.get("postcode", ""),
        "city": data.get("city", ""),
        "mail": data.get("mail", ""),
        "phone_fixed": data.get("phone", ""),
    }
    with creating():
        answer = Api(connection).post("/2.0/contact", body, expect=dict)
        contact_id = bexio_id(answer)
    contact = Contact(
        id=contact_id,
        nr=str(answer.get("nr") or ""),
        name=data["name"],
        address="",
        mail=data.get("mail", ""),
        person=data["person"],
    )
    record(
        "bexio.contact_create",
        actor=actor,
        object_type="requester",
        object_id=requester.pk,
        new_value=contact.nr,
    )
    # Ce que la fiche n'avait pas encore y reste aussi (R21-10) ; rien n'y est remplacé (D-023).
    street = " ".join(part for part in (body["street_name"], body["house_number"]) if part)
    town = " ".join(part for part in (body["postcode"], body["city"]) if part)
    complete_requester(
        requester,
        actor=actor,
        address=", ".join(part for part in (street, town) if part),
        email=body["mail"],
        phone=body["phone_fixed"],
    )
    return link(requester, contact, connection=connection, actor=actor)


ADDRESS_MAX = 300
ADDRESS = re.compile(
    r"^\s*(?P<street>[^,\n]*?)\s+(?P<number>\d+[a-zA-Z]?)\s*[,\n]\s*(?P<postcode>\d{4})\s+(?P<city>.+?)\s*$"
)


def prefill(requester) -> dict:
    """Valeurs de départ du formulaire de création, relues par le bureau (FR-012)."""
    values = {
        "person": requester.kind == "particulier",
        "name": requester.name,
        "mail": requester.email,
        "phone": requester.phone,
    }
    address = (requester.address or "").strip()
    # Au-delà de 300 caractères, rien n'est découpé : le temps de l'expression reste borné
    # (revue de sécurité du lot F13, C8).
    found = ADDRESS.match(address) if len(address) <= ADDRESS_MAX else None
    if found:
        values.update(found.groupdict())
    else:
        values["street"] = (
            (requester.address or "").splitlines()[0][:100] if requester.address else ""
        )
    return values
