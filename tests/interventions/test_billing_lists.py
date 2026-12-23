"""« À facturer », « À reprogrammer », accueil et navigation du bureau (T147).

US5-1, US5-5 ; FR-042, CA-7 et SC-003 (exactement les terminées, ni facturées ni non
facturables) ; FR-030 (urgentes d'abord) ; D-034, D-049.
"""

import re
from datetime import date, time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.interventions import views_billing
from apps.interventions.models import Status, TimeEntry
from tests import factories, pages

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
# Le numéro de chaque ligne, après l'icône ronde des listes en rangées (M5, D-132, D-140).
ROW_NUMBER = re.compile(
    r'<td class="number"><div class="row-lead">'
    r'<span class="row-icon [^"]+" aria-hidden="true"></span>'
    r'<span class="row-name"><a href="[^"]+">(\d{4}-\d{4,})</a>'
)


# Écran vide en carte, comme partout (B-F13, D-535 ; liste t1 n° 18).
EMPTY_CARD = '<div class="card empty-state"><span class="row-icon i-wrench" aria-hidden="true">'


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _numbers(response) -> list[str]:
    assert response.status_code == 200
    return ROW_NUMBER.findall(response.content.decode())


def _at(bureau, worker, status, day=MONDAY, **extra):
    intervention = factories.planned(bureau, [worker], day, **extra)
    factories.force_status(intervention, status)
    intervention.refresh_from_db()
    return intervention


def _hours(intervention, worker, **values):
    return TimeEntry.objects.create(
        intervention=intervention, worker=worker, entered_by=worker, day=MONDAY, **values
    )


# « À facturer » -----------------------------------------------------------------------------


def test_to_invoice_titles_its_interventions_like_the_worksites(office, bureau, technicien):
    """Relecture de l'iPhone (R-136) : « Interventions terminées (n) » au-dessus des cartes ; la
    carte dit la durée à facturer comme la colonne du bureau (D-443), et « Facture à » seulement
    pour un autre destinataire que le demandeur ; « aucune heure » en orange."""
    own = _at(bureau, technicien, Status.TERMINEE)
    other = _at(
        bureau, technicien, Status.TERMINEE, invoice_recipient=factories.requester("Tiers payeur")
    )
    _hours(own, technicien, duration_minutes=90)
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Interventions terminées (2)</h2>" in page
    assert page.count("Facture à Tiers payeur") == 1
    assert '<span>Durée à facturer : <span class="iv-value">1 h 30</span></span>' in page
    assert (
        '<span>Durée à facturer : <span class="ts-overrun iv-value">aucune heure</span></span>'
        in page
    )
    assert other.number in page


def test_to_reschedule_card_says_last_appointment_and_reason(office, bureau, technicien):
    """R-131 : dans « À reprogrammer », la date est celle du dernier rendez-vous, et elle le dit."""
    item = _at(bureau, technicien, Status.A_POURSUIVRE)
    page = office.get(reverse("billing:to_reschedule")).content.decode()
    start = page.index('<td class="iv-cell">')
    card = page[start : page.index("</td>", start)]
    assert f"Dernier rendez-vous : {item.appointment.short()}" in card
    assert "Motif : " in card


def test_to_invoice_lists_exactly_the_completed_ones(office, bureau, technicien):
    completed = []
    for status in Status.values:
        for _ in range(2):
            intervention = _at(bureau, technicien, status)
            if status == Status.TERMINEE:
                completed.append(intervention.number)
    found = _numbers(office.get(reverse("billing:to_invoice")))
    assert sorted(found) == sorted(completed)


def test_to_invoice_urgent_first_then_oldest(office, bureau, technicien):
    recent = _at(bureau, technicien, "terminee", date(2026, 12, 14))
    urgent = _at(bureau, technicien, "terminee", date(2026, 12, 16), priority="urgent")
    oldest = _at(bureau, technicien, "terminee", date(2026, 12, 7))
    assert _numbers(office.get(reverse("billing:to_invoice"))) == [
        urgent.number,
        oldest.number,
        recent.number,
    ]


def test_to_invoice_shows_bill_to_and_hours_total(office, bureau, technicien, technicien_b):
    agency = factories.requester("Régie Facture SA")
    intervention = _at(bureau, technicien, "terminee", invoice_recipient=agency)
    _hours(intervention, technicien, start_time=time(8), end_time=time(10))
    _hours(intervention, technicien_b, duration_minutes=30)
    removed = _hours(intervention, technicien, duration_minutes=600)
    TimeEntry.objects.filter(pk=removed.pk).update(removed_at=removed.created_at, removed_by=bureau)
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Régie Facture SA" in page
    assert "2 h 30" in page
    assert "12 h 30" not in page
    assert f'href="{reverse("billing:tracking")}?etat=terminee"' in page


def test_to_invoice_empty(office):
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Aucune intervention à facturer." in page
    # La carte de l'écran vide, avec l'action suivante (B-F13, D-535 ; liste t1 n° 18).
    assert EMPTY_CARD in page
    assert f'href="{reverse("billing:tracking")}">Voir le suivi</a></div>' in page


def test_to_invoice_has_pages(office, bureau, technicien, monkeypatch):
    monkeypatch.setattr(views_billing, "PAGE_SIZE", 2)
    for _ in range(3):
        _at(bureau, technicien, "terminee")
    assert len(_numbers(office.get(reverse("billing:to_invoice")))) == 2
    assert len(_numbers(office.get(reverse("billing:to_invoice"), {"page": 2}))) == 1


def _queries(client, url) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(url).status_code == 200
    return len(queries)


@pytest.mark.parametrize("name", ["billing:to_invoice", "billing:to_reschedule"])
def test_lists_read_a_bounded_number_of_queries(office, bureau, technicien, technicien_b, name):
    status = "terminee" if name == "billing:to_invoice" else "a_poursuivre"
    first = _at(bureau, technicien, status)
    _hours(first, technicien, duration_minutes=60)
    few = _queries(office, reverse(name))
    for _ in range(4):
        other = _at(bureau, technicien_b, status, invoice_recipient=factories.requester("Tiers"))
        _hours(other, technicien_b, duration_minutes=30)
    assert _queries(office, reverse(name)) == few


# « À reprogrammer » -------------------------------------------------------------------------


def test_to_reschedule_lists_exactly_the_ones_to_continue(office, bureau, technicien):
    expected = []
    for status in Status.values:
        intervention = _at(bureau, technicien, status)
        if status == Status.A_POURSUIVRE:
            expected.append(intervention.number)
    assert _numbers(office.get(reverse("billing:to_reschedule"))) == expected


def test_to_reschedule_shows_reason_appointment_workers_and_action(
    office, bureau, technicien, technicien_b
):
    late = _at(bureau, technicien, "a_poursuivre", date(2026, 12, 7))
    urgent = factories.planned(bureau, [technicien_b], MONDAY, priority="urgent")
    factories.force_status(
        urgent, "a_poursuivre", continue_reason_kind="piece_manquante", continue_reason="Vanne"
    )
    response = office.get(reverse("billing:to_reschedule"))
    assert _numbers(response) == [urgent.number, late.number]
    page = response.content.decode()
    assert "Pièce manquante : Vanne" in page and "Motif fictif" in page
    # Le motif entier, jamais coupé à la deuxième ligne (R12-3, D-812).
    assert '<td class="row-reason"><span>Pièce manquante : Vanne</span>' in page
    assert "lundi 07.12.2026" in page or "07.12.2026" in page
    assert "Lou Lavabo" in page and "Tom Terrain" in page
    assert reverse("interventions:plan", args=[urgent.number]) in page
    assert "Reprogrammer" in page
    # Le travail à faire, au bureau aussi (liste t1 n° 8).
    headers = re.findall(r'<th scope="col">([^<]+)</th>', page)
    assert headers == ["Numéro", "Travail", "Lieu", "Motif", "Dernier rendez-vous"]
    assert f'<td class="row-work"><span class="clamp-2">{escape(late.title)}</span></td>' in page


def test_to_reschedule_empty(office):
    page = office.get(reverse("billing:to_reschedule")).content.decode()
    assert "Aucune intervention à reprogrammer." in page
    assert EMPTY_CARD in page
    assert f'href="{reverse("planning:month")}">Ouvrir le planning</a></div>' in page


# Accueil et navigation ----------------------------------------------------------------------


def test_home_counters_link_to_the_lists(office, bureau, technicien):
    _at(bureau, technicien, "terminee")
    _at(bureau, technicien, "terminee")
    _at(bureau, technicien, "a_poursuivre")
    _at(bureau, technicien, "facturee")
    page = office.get(reverse("home")).content.decode()
    to_invoice = re.search(
        rf'<a class="tile" href="{reverse("billing:to_invoice")}"><span class="count">(\d+)</span>',
        page,
    )
    assert to_invoice and to_invoice.group(1) == "2"
    # « À reprogrammer » : nombre rouge sur l'entrée « Interventions » du menu (lot F5, D-220).
    nav = page[page.index('<nav id="site-nav"') : page.index("</nav>")]
    # Lu « Interventions (1 à reprogrammer) » : une seule phrase, la pastille cachée des lecteurs.
    badge = (
        '<span class="nav-text">Interventions</span><span class="visually-hidden"> (1 à '
        'reprogrammer)</span><span class="nav-badge" aria-hidden="true">1</span>'
    )
    assert badge in nav


def test_office_navigation_has_the_new_screens(office):
    # D-144 : « Interventions » ouvre le suivi ; À reprogrammer et À facturer sont ses onglets.
    page = office.get(reverse("home")).content.decode()
    nav = page[page.index('<nav id="site-nav"') : page.index("</nav>")]
    tracking_url = re.escape(reverse("billing:tracking"))
    link = (
        rf'<a class="nav-link [^"]+" href="{tracking_url}"[^>]*>'
        r'<span class="nav-text">Interventions</span></a>'
    )
    assert re.search(link, nav)
    tracking = office.get(reverse("billing:tracking")).content.decode()
    tabs = tracking[tracking.index('<nav class="tabs section-tabs"') :]
    tabs = tabs[: tabs.index("</nav>")]
    for name, label in (
        ("billing:tracking", "Suivi"),
        ("billing:to_reschedule", "À reprogrammer"),
        ("billing:to_invoice", "À facturer"),
    ):
        assert f'href="{reverse(name)}"' in tabs and f">{label}</a>" in tabs, label
    assert f'href="{reverse("billing:tracking")}" aria-current="page">Suivi</a>' in tabs


def test_technician_navigation_has_none_of_them(login_client, technicien):
    page = login_client(technicien).get(reverse("home")).content.decode()
    for name in ("billing:to_invoice", "billing:to_reschedule", "billing:tracking"):
        assert reverse(name) not in page
    pages.assert_absent(page, ("À facturer", "Suivi"))
