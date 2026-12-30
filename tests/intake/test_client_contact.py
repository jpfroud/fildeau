"""« Contact avec le client » sur un bon reçu (spec 009, FR-032, D-870) : deux dates et une note,
pour le bureau seul, montrées dans la liste et sur la fiche de l'intervention. Données inventées."""

import re
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.core.seen import LATEST
from apps.intake import services
from apps.intake.models import OrderStatus, ReceivedOrder
from tests import factories
from tests.seen import opened

from . import samples
from .test_emails import receive
from .test_offers import TWO
from .test_services import _request_data

pytestmark = pytest.mark.django_db

NOTE = "Rappeler après 17 h, clé chez la voisine, devis 480.–"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _url(order) -> str:
    return reverse("intake:contact", args=[order.pk])


def _sheet(order) -> str:
    return reverse("intake:detail", args=[order.pk])


def _read(client, url, **params) -> str:
    response = client.get(url, params)
    assert response.status_code == 200, url
    return samples.as_read(response)


def _today() -> date:
    return timezone.localdate()


def _noted(order, actor, **changes) -> ReceivedOrder:
    values = {"no_answer_on": _today(), "message_left_on": None, "contact_note": NOTE} | changes
    services.note_contact(order, values, actor=actor)
    return order


def test_only_the_office_reads_and_writes(login_client, technicien, bureau, client, deposit):
    order = _noted(deposit(), bureau)
    outside = factories.subcontractor(factories.company(bureau))
    for user in (technicien, outside):
        visitor = login_client(user)
        assert visitor.get(_url(order)).status_code == 403
        assert visitor.post(_url(order), {"contact_note": "x"}).status_code == 403
        assert visitor.get(_sheet(order)).status_code == 403
    assert "/connexion/" in client.post(_url(order), {})["Location"]
    order.refresh_from_db()
    assert order.contact_note == NOTE


def test_ticking_takes_the_day_and_unticking_clears_it(office, deposit):
    order = deposit()
    page = office.get(_sheet(order)).content.decode()
    today = _today().isoformat()
    # Proposée sans script : la date du jour est dans le champ, montrée quand la case est cochée.
    for name in ("no_answer_on", "message_left_on"):
        field = re.search(rf'<input type="date" name="{name}"[^>]*>', page).group()
        assert f'value="{today}"' in field and f'max="{today}"' in field
    day = _today() - timedelta(days=1)
    data = opened(office, _sheet(order), "contact_form")
    sent = data | {"no_answer": "on", "no_answer_on": day.isoformat(), "message_left_on": today}
    response = office.post(_url(order), sent | {"contact_note": "Ligne 1\r\nLigne 2"})
    assert response.status_code == 302 and response["Location"] == _sheet(order)
    order.refresh_from_db()
    assert (order.no_answer_on, order.message_left_on) == (day, None)  # case non cochée : rien
    assert "Ligne 2" in order.contact_note
    data = opened(office, _sheet(order), "contact_form")
    del data["no_answer"]
    assert office.post(_url(order), data).status_code == 302
    order.refresh_from_db()
    assert order.no_answer_on is None and "Ligne 1" in order.contact_note


@pytest.mark.parametrize(
    ("day", "said"),
    [
        ("", "Indiquez la date, ou décochez la case."),
        ("demain", "Indiquez une date valide."),
        ("0026-12-29", "Indiquez une date valide."),
        (None, "La date ne peut pas être à venir."),
    ],
)
def test_a_wrong_day_is_refused_and_the_note_stays_on_the_page(office, deposit, day, said):
    order = deposit()
    day = (_today() + timedelta(days=1)).isoformat() if day is None else day
    data = opened(office, _sheet(order), "contact_form")
    response = office.post(
        _url(order), data | {"message_left": "on", "message_left_on": day, "contact_note": NOTE}
    )
    page = samples.as_read(response)
    assert response.status_code == 200 and said in page and NOTE in page
    order.refresh_from_db()
    assert not order.has_contact


def test_a_wrong_day_under_an_unticked_box_blocks_nothing(office, deposit):
    order = deposit()
    data = opened(office, _sheet(order), "contact_form")
    sent = data | {"no_answer_on": "2999-01-01", "message_left_on": "x", "contact_note": "Vu"}
    assert office.post(_url(order), sent).status_code == 302
    order.refresh_from_db()
    assert order.contact_note == "Vu" and order.no_answer_on is None


def test_two_people_do_not_erase_each_other(office, login_client, direction, deposit):
    order, other = deposit(), login_client(direction)
    today, before = _today().isoformat(), (_today() - timedelta(days=2)).isoformat()
    first = opened(office, _sheet(order), "contact_form")
    second = opened(other, _sheet(order), "contact_form")
    ticked = {"no_answer": "on", "no_answer_on": before}
    assert office.post(_url(order), first | ticked).status_code == 302
    # Une autre date, une case restée vide, ou décochée : refusé, la saisie reste.
    for sent in ({"no_answer": "on", "no_answer_on": today}, {"contact_note": NOTE}):
        response = other.post(_url(order), second | sent)
        page = response.content.decode()
        assert response.status_code == 200 and f'<a href="{_sheet(order)}">{LATEST}</a>' in page
        assert "Contact sans réponse" in page
    order.refresh_from_db()
    assert order.no_answer_on.isoformat() == before and order.contact_note == ""
    # La même chose, ou ce que l'autre n'a pas touché : rien à perdre.
    assert other.post(_url(order), second | ticked | {"contact_note": NOTE}).status_code == 302
    order.refresh_from_db()
    assert order.no_answer_on.isoformat() == before and order.contact_note == NOTE


def test_the_list_says_it_in_a_few_words(office, bureau, deposit):
    order, silent = deposit(), deposit(samples.bon_pdf() + b"\n%2", name="autre.pdf")
    day = _today()
    _noted(order, bureau, message_left_on=day.replace(year=day.year - 1, day=1))
    page = _read(office, reverse("intake:inbox"))
    assert f"Sans réponse le {day:%d.%m}" in page
    assert f"Message laissé le 01.{day:%m}.{day.year - 1}" in page
    assert NOTE not in page and page.count("Message laissé") == 1
    assert order.contact_marks[-1] == "Note" and silent.contact_marks == []


def test_the_sheet_of_the_intervention_shows_every_bon(
    office, login_client, bureau, technicien, deposit
):
    intervention = factories.planned(bureau, [technicien], _today())
    first, second = deposit(), deposit(samples.bon_pdf() + b"\n%2", name="autre.pdf")
    _noted(first, bureau)
    for order in (first, second):
        services.attach(order, intervention, actor=bureau)
    sheet = reverse("interventions:detail", args=[intervention.number])
    page = office.get(sheet).content.decode()
    assert page.count("#contact-client") == 1 and f"{_sheet(first)}#contact-client" in page
    # Encore modifiable sur le bon traité, et lu tout de suite sur la fiche.
    data = opened(office, _sheet(second), "contact_form")
    sent = data | {"message_left": "on", "message_left_on": "2026-01-05"}
    assert office.post(_url(second), sent).status_code == 302
    page = _read(office, sheet)
    assert NOTE in page and "Message laissé le 05.01.2026" in page
    assert f"Contact sans réponse le {_today():%d.%m.%Y}" in page
    # Le fichier retiré à la main : le contact noté reste.
    first.refresh_from_db()
    services.attachments.remove_attachment(first.attachment, actor=bureau)
    assert NOTE in _read(office, sheet)


def test_the_technician_never_reads_it(login_client, bureau, technicien, deposit):
    intervention = factories.planned(bureau, [technicien], _today())
    order = _noted(deposit(), bureau, message_left_on=_today())
    services.attach(order, intervention, actor=bureau)
    client, seen = login_client(technicien), 0
    urls = [
        reverse("field:planning"),
        reverse("field:detail", args=[intervention.number]),
        reverse("field:week"),
        reverse("notifications:list"),
    ]
    for url in urls:
        response = client.get(url, follow=True)
        page = response.content.decode()
        seen += response.status_code == 200
        for word in ("voisine", "clé chez", "Contact avec le client", "Message laissé"):
            assert word not in page, (url, word)
    assert seen == len(urls)
    # Le bureau, la recherche et la liste exportée lui sont fermés.
    for url in (
        reverse("interventions:detail", args=[intervention.number]),
        reverse("search") + "?q=voisine",
        reverse("exports:list_csv"),
        reverse("intake:inbox"),
    ):
        assert client.get(url).status_code == 403, url
    # Le bon joint, qui peut porter des prix, ne s'ouvre pas non plus.
    order.refresh_from_db()
    assert client.get(reverse("attachments:serve", args=[order.attachment_id])).status_code != 200


def test_it_follows_the_bon_through_every_state(office, bureau, deposit):
    order = _noted(deposit(), bureau)
    services.dismiss(order, "Doublon", actor=bureau)
    assert NOTE in _read(office, _sheet(order))
    services.restore(order, actor=bureau)
    intervention = factories.intervention(bureau)
    services.attach(order, intervention, actor=bureau)
    services.purge()  # une donnée que la fiche montre reste
    services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER
    assert (order.no_answer_on, order.contact_note) == (_today(), NOTE)
    sheet = _read(office, reverse("interventions:detail", args=[intervention.number]))
    assert NOTE not in sheet
    created, _ = services.create_request(order, _request_data(), actor=bureau)
    assert NOTE in _read(office, reverse("interventions:detail", args=[created.number]))


def test_the_note_goes_with_a_dismissed_bon(bureau, deposit):
    order = _noted(deposit(), bureau)
    services.dismiss(order, "Doublon", actor=bureau)
    services.purge(timezone.now() + timedelta(days=91))
    assert not ReceivedOrder.objects.filter(pk=order.pk).exists()


def test_the_journal_keeps_the_days_not_the_note(bureau, deposit):
    order = _noted(deposit(), bureau)
    entry = AuditEntry.objects.get(action="bon.contact")
    assert entry.new_value == f"sans réponse le {_today():%d.%m.%Y} (note changée)"
    _noted(order, bureau)  # rien de changé : rien au journal
    assert AuditEntry.objects.filter(action="bon.contact").count() == 1


def test_each_request_of_an_email_keeps_what_was_noted(bureau):
    [order] = receive(body=TWO)
    _noted(order, bureau)
    first, _ = services.create_request(order, _request_data(), actor=bureau, rank=1, keep=True)
    part = ReceivedOrder.objects.get(intervention=first)
    order.refresh_from_db()
    assert part.pk != order.pk and order.is_open
    assert part.contact_note == order.contact_note == NOTE
