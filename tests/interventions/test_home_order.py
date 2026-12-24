"""Accueil, « Mon planning » et « Ma semaine » du terrain dans l'ordre de s1-07 (D-359, lot L3).

En tête du jour, l'intervention en cours ou la prochaine à démarrer (T-E2) ; puis les étapes de
chantier ; puis le reste par heure. « Ajouter des photos » dans la carte de chaque intervention
en cours, rien au-dessus de « Aujourd'hui / À venir » (T-E1). Tuiles qui mènent à ce qu'elles
comptent (T-A13). Segments allumés jusqu'à l'étape de la carte (T-A9). Heures « 08:00 – 09:30 »
et calendrier simple pour « À venir » (T-E13). Un lundi fixe.
"""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning, sites
from apps.interventions.models import Status
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
WEDNESDAY = MONDAY + timedelta(days=2)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa des Essais", team=[technicien])


def _at(bureau, technicien, start, end, day=MONDAY):
    return factories.planned(
        bureau, [technicien], day, "heure", start_time=time(*start), end_time=time(*end)
    )


def _page(client, name="home", **query) -> str:
    return client.get(reverse(name), query).content.decode()


def _between(page: str, start: str, end: str) -> str:
    begin = page.index(start)
    return page[begin : page.index(end, begin)]


def _order(block: str, *jobs_or_labels) -> list[int]:
    """Place de chaque carte dans ``block`` : une intervention par son lien, une étape par
    son nom."""
    found = []
    for item in jobs_or_labels:
        mark = item if isinstance(item, str) else reverse("field:detail", args=[item.number])
        found.append(block.index(mark))
    return found


def _cards(block: str) -> list[str]:
    return re.findall(r'<li class="job.*?</li>', block, flags=re.S)


def test_the_job_to_start_leads_then_steps_then_the_rest_by_hour(field, site, bureau, technicien):
    done = _at(bureau, technicien, (7, 0), (8, 0))
    factories.force_status(done, Status.TERMINEE)
    ready = _at(bureau, technicien, (10, 0), (11, 0))
    later = _at(bureau, technicien, (14, 0), (15, 0))
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    home = _between(_page(field), 'id="mes-interventions"', "</ul>")
    places = _order(home, ready, "Dépose", done, later)
    assert places == sorted(places)
    # Le bouton vert est dans la première carte, comme s1-07.
    first = _cards(home)[0]
    assert ready.number in first and "Démarrer l'intervention" in first
    # « Mon planning » : même ordre.
    mine = _between(_page(field, "field:planning"), 'id="aujourdhui"', 'id="a-venir"')
    places = _order(mine, ready, "Dépose", done, later)
    assert places == sorted(places)
    # « Ma semaine » : la rangée d'aujourd'hui aussi.
    week = planning.worker_week(technicien, MONDAY, today=MONDAY)
    items = week.days[0].items
    assert [getattr(item, "intervention", None) for item in items] == [ready, None, done, later]
    assert items[1].span.step == "Dépose"


def test_another_day_of_the_week_keeps_steps_then_jobs_by_hour(site, bureau, technicien):
    late_morning = _at(bureau, technicien, (11, 0), (12, 0), day=WEDNESDAY)
    early = _at(bureau, technicien, (8, 0), (9, 0), day=WEDNESDAY)
    make.step(site, bureau, label="Finitions", start=WEDNESDAY, team=[technicien])
    week = planning.worker_week(technicien, MONDAY, today=MONDAY)
    (wednesday,) = [day for day in week.days if day.day == WEDNESDAY]
    assert not wednesday.today
    items = wednesday.items
    assert items[0].span.step == "Finitions"
    assert [item.intervention for item in items[1:]] == [early, late_morning]


def test_the_job_in_progress_leads_and_carries_add_photos(field, site, bureau, technicien):
    started = _at(bureau, technicien, (8, 0), (9, 0))
    factories.force_status(started, Status.EN_COURS)
    ready = _at(bureau, technicien, (10, 0), (11, 0))
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    page = _page(field)
    home = _between(page, 'id="mes-interventions"', "</ul>")
    places = _order(home, started, "Dépose", ready)
    assert places == sorted(places)
    photos = reverse("field:photos", args=[started.number])
    first = _cards(home)[0]
    assert started.number in first and f'href="{photos}"' in first
    assert page.count("Ajouter des photos") == 1
    # Une intervention est en cours : pas de « Démarrer » à l'accueil.
    assert "Démarrer l'intervention" not in page
    # Plus rien en cours : plus de bouton de photos, et la suivante prend la tête.
    factories.force_status(started, Status.TERMINEE)
    page = _page(field)
    assert "Ajouter des photos" not in page
    first = _cards(_between(page, 'id="mes-interventions"', "</ul>"))[0]
    assert ready.number in first and "Démarrer l'intervention" in first


def test_a_past_appointment_carries_end_on_home_and_planning(field, bureau, technicien):
    """Relecture du Safari d'iPhone (R-26) : « Rendez-vous passés : terminez-les… » ; leur carte
    porte « Terminer », la même à l'accueil et dans « Mon planning »."""
    past = _at(bureau, technicien, (8, 0), (9, 0), day=MONDAY - timedelta(days=3))
    factories.force_status(past, Status.EN_COURS)
    end = reverse("field:visit", args=[past.number])
    for page in (_page(field), _page(field, "field:planning")):
        block = _between(page, 'id="pas-terminees"', "</ul>")
        card = next(card for card in _cards(block) if past.number in card)
        assert f'href="{end}">Terminer<span class="visually-hidden">' in card
        assert "Ajouter des photos" not in card and "has-action" in card


def test_a_job_started_before_its_day_carries_add_photos_in_coming(field, bureau, technicien):
    """Démarrée avant son jour (rien ne l'interdit) : sa carte est dans « À venir », avec le
    bouton ; « Aujourd'hui » ne la montre pas (choix de D-359)."""
    early = _at(bureau, technicien, (8, 0), (9, 0), day=WEDNESDAY)
    factories.force_status(early, Status.EN_COURS)
    photos = reverse("field:photos", args=[early.number])
    assert photos not in _page(field)
    card = next(card for card in _cards(_page(field, vue="a-venir")) if early.number in card)
    assert f'href="{photos}"' in card


def test_home_tiles_lead_to_what_they_count(field, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    page = _page(field)
    tiles = _between(page, 'aria-label="Mes chiffres du jour"', "</ul>")
    pattern = r'href="([^"]+)"><span class="count">[^<]*</span> <span class="label">([^<]+)'
    links = dict(re.findall(pattern, tiles))
    assert links[reverse("home") + "#mes-interventions"].replace("&shy;", "") == "Intervention"
    assert links[reverse("worksites:list")] == "Chantier"
    # Rien de pas terminé : la tuile ne mène nulle part.
    assert "#pas-terminees" not in tiles
    assert '<li class="mini-tile i-check-circle"><span class="count">0</span>' in tiles
    past = _at(bureau, technicien, (8, 0), (9, 0), day=MONDAY - timedelta(days=3))
    tiles = _between(_page(field), 'aria-label="Mes chiffres du jour"', "</ul>")
    assert f'href="{reverse("home")}#pas-terminees"><span class="count">1</span>' in tiles
    assert past.number not in tiles


def _span(segments, position):
    return sites.SiteSpan(
        key=1,
        worker_id=1,
        start=MONDAY,
        end=MONDAY,
        worksite="Villa des Essais",
        step="Étape",
        number="CH-2026-001",
        place="Rue de l'Essai 1, Exempleville",
        url="/chantiers/CH-2026-001/",
        position=position,
        total=len(segments),
        segments=segments,
    )


@pytest.mark.parametrize(
    ("segments", "position", "drawn"),
    [
        # Deux étapes en cours en même temps : « Étape 2 sur 4 » n'allume que deux segments.
        (("done", "current", "current", "todo"), 2, ("done", "current", "todo", "todo")),
        (("done", "current", "current", "todo"), 3, ("done", "current", "current", "todo")),
        # Son étape n'a pas commencé : en contour.
        (("done", "todo", "todo"), 2, ("done", "next", "todo")),
        # Une étape en retard reste rouge, avant comme après.
        (("late", "current", "todo"), 2, ("late", "current", "todo")),
        (("done", "current", "late"), 2, ("done", "current", "late")),
    ],
)
def test_segments_are_lit_up_to_the_step_of_the_card(segments, position, drawn):
    assert planning.SiteCard(_span(segments, position)).drawn == drawn


def test_a_coming_step_draws_its_own_segment_as_an_outline(field, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    make.step(site, bureau, label="Finitions", start=WEDNESDAY, team=[technicien])
    coming = _page(field, vue="a-venir")
    card = next(card for card in _cards(coming) if "Finitions" in card)
    assert re.findall(r"ws-segment--(\w+)", card) == ["current", "next"]
    # Les vrais états restent lus (FR-072).
    assert "(1 en cours, 1 à venir)" in card


def test_cards_space_the_hours_and_coming_uses_a_plain_calendar(field, bureau, technicien):
    _at(bureau, technicien, (8, 0), (9, 30))
    page = _page(field)
    assert '<span class="job-time">08:00 – 09:30</span>' in page
    assert '<a class="switch-link i-calendar" href="/?vue=a-venir"' in page
    assert "i-calendar-plus" not in _between(page, '<nav class="switch"', "</nav>")


def test_home_blocks_for_the_tablet_columns_keep_the_phone_order(field, bureau, technicien):
    """TAB-G2 (D-400) : le jour, « Pas encore terminées » et les urgences sont des blocs à part,
    que la tablette pose en deux colonnes ; dans la page, l'ordre du téléphone ne change pas :
    « Aujourd'hui / À venir », le jour, « Pas encore terminées », puis « Accès rapide »."""
    today = _at(bureau, technicien, (8, 0), (9, 0))
    past = _at(bureau, technicien, (8, 0), (9, 0), day=MONDAY - timedelta(days=3))
    page = _page(field)
    marks = [
        'class="field-columns"',
        '<nav class="switch"',
        '<div class="field-lists field-main">',
        'id="mes-interventions"',
        f"/mes-interventions/{today.number}/",
        '<div class="field-lists field-side">',
        'id="pas-terminees"',
        f"/mes-interventions/{past.number}/",
        'id="acces-rapide"',
    ]
    places = [page.index(mark) for mark in marks]
    assert places == sorted(places)
    # « À venir » : sa liste seule à gauche, rien de « Pas encore terminées ».
    coming = _page(field, vue="a-venir")
    assert '<div class="field-lists field-main">' in coming
    assert "field-side" not in coming
