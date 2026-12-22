"""Contrat avec bexio (T010) : chaque demande reçue par le faux est comparée au contrat écrit,
contracts/bexio-api.md : méthode, hôte, chemin, paramètres, en-têtes et champs envoyés."""

from datetime import date, time
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bexio import connection as bexio_connection
from apps.bexio import contacts, quotes, sync
from apps.bexio.models import Connection
from apps.interventions.models import Intervention, MaterialLine, Status, TimeEntry
from apps.worksites.models import Deposit
from tests import factories
from tests.bexio.contract import API, CONTRACT, breaches, rows_used
from tests.bexio.helpers import connect, expire
from tests.bexio_fake import Seen
from tests.worksites import make

pytestmark = pytest.mark.django_db
MONDAY = date(2026, 12, 14)  # date fixe : l'essai ne dépend pas du jour où il tourne


@pytest.fixture
def done(bureau, technicien):
    item = factories.planned(bureau, [technicien], MONDAY)
    TimeEntry.objects.create(
        intervention=item,
        worker=technicien,
        entered_by=technicien,
        day=MONDAY,
        start_time=time(8),
        end_time=time(10, 30),
    )
    MaterialLine.objects.create(
        intervention=item, quantity=Decimal("2"), unit="pce", label="Joint", added_by=technicien
    )
    factories.force_status(item, Status.TERMINEE)
    return Intervention.objects.get(pk=item.pk)


def test_every_gesture_keeps_to_the_contract(
    bexio_on, bexio_fake, login_client, direction, bureau, done
):
    connect(bexio_fake, direction)
    boss = login_client(direction)
    boss.get(reverse("bexio:articles") + "?q=Main")
    boss.post(reverse("bexio:article"), {"article": "501"})
    connection = Connection.objects.get()
    known = bexio_fake.add_contact("Sacha Exemple", kind=2)
    assert [contact.id for contact in contacts.search(connection, "Sacha")] == [known["id"]]
    contacts.read(connection, known["id"])
    data = contacts.prefill(done.bill_to) | {"name": "Noé Rivière", "person": True}
    contacts.create(done.bill_to, data, connection=connection, actor=bureau)
    login_client(bureau).post(reverse("bexio:intervention_draft", args=[done.number]))
    site = make.worksite(bureau)
    Deposit.objects.create(
        worksite=site,
        amount=Decimal("500.00"),
        date=MONDAY,
        reference=bexio_fake.add_invoice(status=9, total="500.00")["document_nr"],
        created_by=bureau,
        created_at=timezone.now(),
    )
    sync.run(sync.NIGHT)
    quotes.accepted(Connection.objects.get())
    expire(Connection.objects.get())
    contacts.search(Connection.objects.get(), "Rivière")
    bexio_connection.disconnect(direction)
    assert [text for seen in bexio_fake.requests for text in breaches(seen)] == []
    assert rows_used(bexio_fake.requests) == set(CONTRACT)


def _seen(method="GET", path="/3.0/users/me", host=API, **changes) -> Seen:
    values = {"query": {}, "json": None, "form": {}} | changes
    headers = {"Accept": "application/json", "User-Agent": "Fildeau"}
    if host == API:
        headers["Authorization"] = "Bearer jeton-factice"
    if values["json"] is not None:
        headers["Content-Type"] = "application/json"
    headers = values.get("headers", headers)
    return Seen(method, path, values["query"], headers, values["json"], values["form"], host)


@pytest.mark.parametrize(
    ("seen", "expected"),
    [
        (_seen(), []),
        (_seen(method="PUT"), ["hors contrat"]),
        (_seen(host="example.com"), ["hors contrat"]),
        (_seen(path="/2.0/kb_invoice/12/delete"), ["hors contrat"]),
        (_seen(headers={"Accept": "application/json", "User-Agent": "Fildeau"}), ["Authorization"]),
        (_seen(query={"limit": "5"}), ["paramètres"]),
        (
            _seen(
                "POST",
                "/2.0/contact/search",
                json=[{"field": "mail", "value": "x", "criteria": "like"}],
            ),
            ["recherche"],
        ),
        (_seen("POST", "/2.0/kb_invoice", json={"contact_id": 1}), ["champs"]),
    ],
)
def test_the_checker_catches_what_the_contract_refuses(seen, expected):
    found = breaches(seen)
    assert len(found) == len(expected)
    for text, word in zip(found, expected, strict=True):
        assert word in text
