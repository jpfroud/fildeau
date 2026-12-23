"""Tableau de bord du bureau avec les chantiers (lot F5, s1-13, D-220, FR-050 à FR-053) et
pastille « à reprogrammer » du menu (D-220). Un lundi fixe ; données fictives."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.interventions import library, meetings, sites
from apps.interventions.context_processors import shell
from apps.interventions.models import MeetingKind, Status
from apps.worksites import services
from apps.worksites.provider import PROVIDER
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _tiles(page):
    pattern = r'<span class="count">([^<]+)</span> <span class="label">([^<]+)</span>'
    return {label: count for count, label in re.findall(pattern, page.replace("&shy;", ""))}


def _running(actor, name, *, last=0, late=False):
    site = make.worksite(actor, name=name)
    end = MONDAY + timedelta(days=last)
    if late:
        make.step(site, actor, label="En retard", start=MONDAY - timedelta(days=5), end=end)
    else:
        make.step(site, actor, label="Étape", start=MONDAY - timedelta(days=1), end=end)
    return site


def test_counters_follow_d220(office, bureau, technicien):
    _running(bureau, "Villa Une", last=3)
    _running(bureau, "Villa Deux", late=True, last=-1)
    make.worksite(bureau, name="En préparation")
    finished = make.worksite(bureau, name="Terminé")
    make.finish(make.step(finished, bureau, start=MONDAY - timedelta(days=3)), bureau)
    factories.planned(bureau, [technicien], MONDAY, "matin")
    factories.intervention(bureau)  # à planifier
    tiles = _tiles(office.get(reverse("home")).content.decode())
    # Lot F8 (D-282) : « Documents récents » en troisième tuile ; « À planifier » reste sur
    # l'accueil du bureau au téléphone (FR-024).
    assert tiles == {
        "Interventions du jour": "1",
        "Chantiers en cours": "2",
        "Documents récents": "0",
        "À planifier": "1",
        "À facturer": "1",
    }


def test_deadlines_show_three_steps_late_first(office, bureau):
    # Trois, comme s1-13 : sous les urgentes, à côté du planning sur 1280 × 720 (D-207) ; deux de
    # plus marquées pour un écran assez haut (décision 30, look-c n° 11).
    site = make.worksite(bureau, name="Villa Échéances")
    for n in range(6):
        make.step(site, bureau, label=f"Étape {n}", start=MONDAY, end=MONDAY + timedelta(days=n))
    make.step(
        site,
        bureau,
        label="Retard",
        start=MONDAY - timedelta(days=4),
        end=MONDAY - timedelta(days=2),
    )
    done = make.step(site, bureau, label="Finie", start=MONDAY - timedelta(days=9))
    make.finish(done, bureau)
    cancelled = make.worksite(bureau, name="Annulé")
    make.step(cancelled, bureau, label="Annulée", start=MONDAY - timedelta(days=9))
    services.cancel(cancelled, actor=bureau)
    page = office.get(reverse("home")).content.decode()
    block = page[page.index('id="echeances"') :]
    block = block[: block.index("</section>")]
    # R23-1 (D-829) : le nom du chantier se lit toujours ; « Chantier » seulement lu.
    labels = re.findall(
        r'<span class="visually-hidden">Chantier </span><span class="ws-deadline-site">'
        r'Villa Échéances&nbsp;–</span> <span class="ws-deadline-step">([^<]+)</span>',
        block,
    )
    assert labels[:5] == ["Retard", "Étape 0", "Étape 1", "Étape 2", "Étape 3"]
    marks = re.findall(r'<li( class="[^"]+")?>\s*<a class="dash-row ws-deadline', block)
    more, rest = ' class="dash-more"', ' class="dash-rest"'
    assert marks == ["", "", "", more, more, *[rest] * (len(labels) - 5)]
    assert 'title="Chantier Villa Échéances – Retard"' in block
    assert block.count("ws-deadline--late") == 1 and "En retard" in block
    assert "Finie" not in block and "Annulée" not in block
    # « Voir tout » vers toutes les échéances (R26-3, D-829).
    see_all = f'<a class="see-all ws-see-all" href="{reverse("worksites:deadlines")}">'
    assert see_all + '<span class="visually-hidden">Voir tout : les échéances' in block


def test_all_the_deadlines_are_on_the_dashboard_and_on_their_page(
    office, bureau, technicien, login_client
):
    """R26-3, R23-7 (D-829) : une offre lointaine se trouve sur la page des échéances ; au tableau
    de bord, les lignes au-delà de cinq attendent la place, avec leur nombre."""
    site = make.worksite(bureau, name="Villa des Lignes")
    for n in range(6):
        make.step(site, bureau, label=f"Étape {n}", start=MONDAY, end=MONDAY + timedelta(days=n))
    meetings.create_meeting(
        actor=bureau,
        people=[],
        kind=MeetingKind.OFFRE,
        title="Chauffage fictif",
        start_date=MONDAY + timedelta(days=40),
        end_date=None,
        slot="",
        start_time=None,
        end_time=None,
        place="",
        note="",
    )
    page = office.get(reverse("home")).content.decode()
    block = page[page.index('id="echeances"') :]
    block = block[: block.index("</section>")]
    assert 'data-fill="7"' in block and block.count('<li class="dash-rest">') == 2
    found = office.get(reverse("worksites:deadlines")).content.decode()
    assert found.count('class="dash-row ws-deadline') == 7
    assert "Offre à rendre – Chauffage fictif" in found
    assert login_client(technicien).get(reverse("worksites:deadlines")).status_code == 403


def test_the_phone_home_says_what_is_urgent_or_late(office, bureau):
    """R23-4 (D-829) : en rouge au-dessus de l'accès rapide, seulement s'il y en a."""
    assert "home-alerts" not in office.get(reverse("home")).content.decode()
    _running(bureau, "Villa en retard", late=True, last=-2)
    factories.intervention(bureau, priority="urgent")
    page = office.get(reverse("home")).content.decode()
    alerts = page[page.index('class="home-alerts"') : page.index('id="acces-rapide"')]
    assert ">1 urgente</a>" in alerts and ">1 chantier en retard</a>" in alerts
    assert reverse("worksites:deadlines") in alerts


def test_running_block_shows_three_closest_ends(office, bureau):
    for n, name in enumerate(("Fin lointaine", "Fin proche", "Fin moyenne", "Fin tardive")):
        _running(bureau, name, last=(9, 1, 4, 12)[n])
    page = office.get(reverse("home")).content.decode()
    block = page[page.index('id="chantiers-en-cours"') :]
    block = block[: block.index("</section>")]
    assert "Chantiers en cours&nbsp;(4)</span></h2>" in block
    names = re.findall(r'<span class="ws-running-title">([^<]+)', block)
    # Le quatrième, pour un écran assez haut seulement (décision 30, look-c n° 11).
    assert [name.strip() for name in names] == [
        "Fin proche",
        "Fin moyenne",
        "Fin lointaine",
        "Fin tardive",
    ]
    assert block.count('<li class="dash-more">') == 1
    assert block.index('<li class="dash-more">') < block.index("Fin tardive")
    # Illustration sans photo, barre et pourcentage écrit, « Voir tout » vers « En cours ».
    assert block.count('class="ws-photo ws-photo--drawn"') == 4
    assert block.count("<progress") == 4 and block.count("ws-percent") == 4
    running = f"{reverse('worksites:list')}?etat=en-cours"
    assert f'<a class="see-all" href="{running}">Voir tout' in block
    assert "Documents récents" in page  # le cadre « Bientôt » du lot F8 reste


def test_to_invoice_adds_interventions_and_worksites(office, bureau, technicien):
    finished = make.worksite(bureau, name="Terminé")
    make.finish(make.step(finished, bureau, start=MONDAY - timedelta(days=3)), bureau)
    intervention = factories.planned(bureau, [technicien], MONDAY - timedelta(days=3))
    factories.force_status(intervention, Status.TERMINEE)
    assert _tiles(office.get(reverse("home")).content.decode())["À facturer"] == "2"


def test_reschedule_badge_is_office_only_and_absent_at_zero(
    office, login_client, bureau, technicien
):
    page = office.get(reverse("home")).content.decode()
    assert "à reprogrammer)" not in page
    for _ in range(2):
        intervention = factories.planned(bureau, [technicien], MONDAY - timedelta(days=3))
        factories.force_status(intervention, Status.A_POURSUIVRE)
    page = office.get(reverse("home")).content.decode()
    assert '<span class="visually-hidden"> (2 à reprogrammer)</span>' in page
    tabs = office.get(reverse("billing:to_reschedule")).content.decode()
    tab = '<span class="visually-hidden"> (2)</span><span class="nav-badge" aria-hidden="true">2<'
    assert tab in tabs
    field_page = login_client(technicien).get(reverse("home")).content.decode()
    assert "reprogrammer" not in field_page


def test_badges_come_from_one_lazy_count(bureau, technicien):
    request = RequestFactory().get("/")
    request.user = bureau
    with CaptureQueriesContext(connection) as queries:
        context = shell(request)
    assert len(queries) == 0  # rien n'est compté tant qu'un gabarit ne le lit pas
    with CaptureQueriesContext(connection) as queries:
        assert str(context["nav_to_plan"]) == "0"
        assert str(context["nav_to_reschedule"]) == "0"
    assert len(queries) == 1
    # « À facturer » (G9, D-443) : la même agrégation, plus les chantiers lus à ce moment-là.
    with CaptureQueriesContext(connection) as queries:
        assert str(context["nav_to_invoice"]) == "0"
    assert len(queries) == 1
    request.user = technicien
    assert shell(request) == {}


def test_the_invoice_tab_says_the_number_of_the_home_tile(office, bureau):
    """L'onglet « À facturer » dit le nombre de la tuile de l'accueil : interventions
    « Terminée » et chantiers terminés sans facture (G9, D-443)."""
    site = make.worksite(bureau, name="Villa Finie")
    make.finish(make.step(site, bureau, start=make.today()), bureau)
    done = factories.intervention(bureau)
    factories.force_status(done, "terminee")
    page = office.get(reverse("billing:to_invoice")).content.decode()
    tabs = page.split('<nav class="tabs')[1].split("</nav>")[0]
    assert ">À facturer (2)<" in tabs
    home = office.get(reverse("home")).content.decode()
    assert '<span class="count">2</span> <span class="label">À facturer</span>' in home


def test_without_worksites_app_the_blocks_stay_soon(office):
    with sites.use(), library.use():  # ni chantiers ni documents : la page d'avant les lots
        page = office.get(reverse("home")).content.decode()
    assert "Chantiers en cours" not in _tiles(page)
    assert page.count("Bientôt") >= 3


def _count_queries(client) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(reverse("home")).status_code == 200
    return len(queries)


def _busy_site(bureau, technicien, n):
    site = _running(bureau, f"Villa {n}", last=n)
    site.team.add(technicien)
    make.step(
        site,
        bureau,
        label="Suite",
        start=MONDAY,
        end=MONDAY + timedelta(days=2),
        team=[technicien],
    )


def test_dashboard_queries_do_not_grow_with_worksites(office, bureau, technicien):
    _busy_site(bureau, technicien, 0)
    factories.planned(bureau, [technicien], MONDAY, "matin")
    _count_queries(office)  # couleurs des intervenants attribuées une fois
    one = _count_queries(office)
    for n in range(1, 5):
        _busy_site(bureau, technicien, n)
        factories.planned(bureau, [technicien], MONDAY + timedelta(days=n % 3), "matin")
    assert _count_queries(office) == one
    assert sites.provider() is PROVIDER
