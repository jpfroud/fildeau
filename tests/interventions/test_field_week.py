"""« Ma semaine » et « Mon planning » du technicien (lot L3, D-401 ; T-A7, T-A8, T-A20).

La barre de « Mes heures » (flèches rondes, « Semaine du … »), le sélecteur « Jour / Semaine » en
haut des deux pages, puis chaque jour ouvré : un jour sans travail dit pourquoi (jour fermé, ses
absences par leur seul motif neutre, son horaire, sinon « Rien de prévu ») et « aujourd'hui » est
marqué. Jamais l'absence d'un autre. Données fictives.
"""

import re
from datetime import date, timedelta

import pytest
from django.urls import reverse

from apps.interventions import closures, planning, schedules
from apps.interventions.absences import add_absence
from tests import factories, pages

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY = (MONDAY + timedelta(days=n) for n in range(1, 6))
DAY = re.compile(
    r'<li class="week-day[^"]*">\s*<h3 class="day"[^>]*>([^<]+)(<span class="hint"> · '
    r"aujourd'hui</span>)?</h3>\s*(?:<p class=\"day-note\">([^<]+)</p>)?\s*(<ul)?"
)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture(autouse=True)
def wednesday(monkeypatch):
    monkeypatch.setattr(planning, "_current_day", lambda: WEDNESDAY)


def _week(field):
    page = field.get(reverse("field:week"), {"semaine": MONDAY.isoformat()})
    return pages.as_read(page.content.decode())


def _days(page):
    """(jour, aujourd'hui, raison, cartes) de chaque jour montré, dans l'ordre."""
    # Un jour passé replié (recette R30-6, D-832) se lit comme les autres.
    page = re.sub(
        r'<details class="week-fold"><summary class="day"><h3>([^<]+)</h3>.*?</summary>',
        r'<h3 class="day">\1</h3>',
        page,
        flags=re.S,
    )
    found = DAY.findall(page)
    return [(name, bool(today), note, bool(cards)) for name, today, note, cards in found]


def _absent(worker, actor, day, reason, period="journee"):
    add_absence(
        worker=worker, start_date=day, end_date=day, period=period, reason=reason, actor=actor
    )


def test_each_working_day_says_why_it_has_no_work(field, bureau, technicien):
    factories.planned(bureau, [technicien], TUESDAY, "matin")
    _absent(technicien, bureau, TUESDAY, "formation", period="apres_midi")
    factories.planned(bureau, [technicien], WEDNESDAY, "apres_midi")
    _absent(technicien, bureau, THURSDAY, "conge")
    factories.planned(bureau, [technicien], SATURDAY, "matin")
    closed = closures.ClosedDays({FRIDAY: "Fermeture d'hiver"})
    with closures.use(lambda start, end: closed):
        page = _week(field)
    assert _days(page) == [
        ("Lundi 14.12.2026", False, "Rien de prévu", False),
        ("Mardi 15.12.2026", False, "Formation l&#x27;après-midi", True),
        ("Mercredi 16.12.2026", True, "", True),
        ("Jeudi 17.12.2026", False, "Congé", False),
        ("Vendredi 18.12.2026", False, "Fermé · Fermeture d&#x27;hiver", False),
        # Le samedi n'est pas ouvré : montré parce qu'il a une carte ; le dimanche, non.
        ("Samedi 19.12.2026", False, "", True),
    ]
    assert 'aria-current="date">Mercredi 16.12' in page


def test_a_day_he_does_not_work_says_so(field, technicien):
    class Schedule:
        def of(self, worker_id, day):
            off = worker_id == technicien.pk and day == MONDAY
            return schedules.HalfDays(not off, not off)

    with schedules.use(lambda ids, start, end: Schedule()):
        days = _days(_week(field))
    assert days[0] == ("Lundi 14.12.2026", False, "Non travaillé", False)
    assert days[1] == ("Mardi 15.12.2026", False, "Rien de prévu", False)


def test_never_the_absence_of_another_worker(field, bureau, technicien_b):
    _absent(technicien_b, bureau, MONDAY, "conge")
    _absent(technicien_b, bureau, TUESDAY, "autre")
    page = _week(field)
    assert _days(page)[:2] == [
        ("Lundi 14.12.2026", False, "Rien de prévu", False),
        ("Mardi 15.12.2026", False, "Rien de prévu", False),
    ]
    assert "Congé" not in page and "Absence" not in page


def test_week_bar_of_my_hours_and_day_or_week_switch(field):
    page = _week(field)
    week = reverse("field:week")
    assert (
        f'<a class="week-step i-chevron-left" href="{week}?semaine=2026-12-07">'
        '<span class="visually-hidden">Semaine précédente</span></a>'
    ) in page
    assert (
        '<h2 class="week-title"><span class="week-title-lead">Semaine du </span>'
        "14 au 20 décembre 2026</h2>"
    ) in page
    following = f'href="{week}?semaine=2026-12-21"><span class="visually-hidden">Semaine suivante'
    assert following in page
    current = f'<a class="switch-link i-calendar" href="{week}" aria-current="page">Semaine</a>'
    assert current in page
    planning_page = field.get(reverse("field:planning")).content.decode()
    assert (
        f'<a class="switch-link i-calendar" href="{reverse("field:planning")}" '
        'aria-current="page">Jour</a>'
    ) in planning_page
    assert f'<a class="switch-link i-calendar" href="{week}">Semaine</a>' in planning_page
    # Le seul accès à la semaine était un bouton en bas de page (T-A8).
    assert "Voir ma semaine" not in planning_page
    # Deux onglets d'une page : le même titre, sans flèche de retour (R-103) ; une icône par sens
    # (T-A23, look-c n° 14) : le calendrier de l'onglet « Planning » (s1-07) pour la page, la
    # semaine, l'entrée du menu et la tuile « Mon planning ».
    heading = '<h1 class="i-calendar">Mon planning</h1>'
    assert heading in page and heading in planning_page
    assert 'class="back"' not in page and "Ma semaine" not in page
    for found in (planning_page, page):
        assert "i-calendar-check" not in found


def test_planning_columns_keep_the_phone_order(field, bureau, technicien):
    """TAB-G5 : aujourd'hui dans une colonne ; « Pas encore terminées » et « À venir » dans
    l'autre ; dans la page, l'ordre du téléphone."""
    page = field.get(reverse("field:planning")).content.decode()
    marks = [
        '<div class="field-columns">',
        '<nav class="switch"',
        '<div class="field-lists field-main">',
        'id="aujourdhui"',
        '<div class="field-lists field-side">',
        'id="a-venir"',
    ]
    places = [page.index(mark) for mark in marks]
    assert places == sorted(places)
