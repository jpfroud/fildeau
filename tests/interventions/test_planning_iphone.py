"""Planning : relecture du vrai Safari d'iPhone (lot L4b ; R-12, R-13, R-32, R-33, R-36 ; R-118).

Spécification 002 (FR-003, FR-007, FR-015, FR-030), D-521 et D-522. Données fictives. La mise en
page au téléphone (chiffres du mois, état et intervenants sur une rangée, titre de la semaine) est
vérifiée par `tests/e2e/test_planning_l4b.py`, dans les polices de la CI.
"""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import agenda, planning
from apps.interventions.absences import add_absence
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

FIRST = date(2026, 12, 1)
MONDAY = date(2026, 12, 14)
WEDNESDAY = MONDAY + timedelta(days=2)
THURSDAY = MONDAY + timedelta(days=3)
NEXT_MONDAY = MONDAY + timedelta(days=7)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi : la date du jour du planning et celle des étapes de chantier.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _away(worker, actor, day):
    return add_absence(
        worker=worker,
        start_date=day,
        end_date=day,
        period="journee",
        reason="conge",
        actor=actor,
    ).absence


def _cell(month, day):
    return next(cell for week in month.weeks for cell in week if cell.day == day)


def _site_bar(week, worker):
    row = next(row for row in week.rows if row.worker == worker)
    [bar] = [bar for bar in row.bars if bar.site]
    return bar


# R-12 : les jours d'une étape de chantier dans la semaine ------------------------------------


def test_a_step_bar_says_its_days_in_the_week(bureau, technicien):
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    make.step(site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien])
    bar = _site_bar(planning.office_week(MONDAY, today=MONDAY), technicien)
    assert bar.days == "du lundi 14.12 au mercredi 16.12"


def test_a_step_over_the_weekend_says_the_days_of_each_week(bureau, technicien):
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    make.step(site, bureau, start=THURSDAY, end=NEXT_MONDAY, team=[technicien])
    # Les jours montrés de la semaine seulement : le week-end n'a pas de colonne.
    assert _site_bar(planning.office_week(MONDAY, today=MONDAY), technicien).days == (
        "du jeudi 17.12 au vendredi 18.12"
    )
    assert _site_bar(planning.office_week(NEXT_MONDAY, today=MONDAY), technicien).days == (
        "lundi 21.12"
    )


def test_the_week_page_writes_the_days_of_a_step(office, bureau, technicien):
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien])
    make.step(site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien])
    page = pages.as_read(office.get(reverse("planning:week")).content.decode())
    # Écrits dans la barre (lus partout, montrés au téléphone) et dans son infobulle.
    assert f"{site.number}</span> · du lundi 14.12 au mercredi 16.12 · Étape 1 sur 1" in page
    assert f"· {site.number} · du lundi 14.12 au mercredi 16.12 · Étape 1 sur 1" in page


# R-13 : au téléphone, le nombre de personnes prises et d'absents ; le casque du chantier ------


def test_a_day_counts_people_taken_and_away(bureau, technicien, technicien_b, make_user):
    third = make_user("tech3", "technicien", first_name="Prénom3", last_name="Nom03")
    fourth = make_user("tech4", "technicien", first_name="Prénom4", last_name="Nom04")
    site = make.worksite(bureau, name="Villa des Essais", team=[fourth])
    make.step(site, bureau, start=MONDAY, team=[fourth])
    factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin")
    # En intervention le matin et absent l'après-midi : un seul repère, plein (FR-002), compté
    # une fois, parmi les personnes prises.
    factories.planned(bureau, [third], MONDAY, "matin")
    add_absence(
        worker=third,
        start_date=MONDAY,
        end_date=MONDAY,
        period="apres_midi",
        reason="formation",
        actor=bureau,
    )
    _away(technicien, bureau, MONDAY + timedelta(days=1))
    month = agenda.month(FIRST, today=MONDAY)
    monday = _cell(month, MONDAY)
    assert (monday.taken, monday.away) == (4, 0)  # trois en intervention, un sur chantier
    tuesday = _cell(month, MONDAY + timedelta(days=1))
    assert (tuesday.taken, tuesday.away) == (0, 1)


def test_the_month_page_writes_the_counts_and_the_helmet(office, bureau, technicien, technicien_b):
    site = make.worksite(bureau, name="Villa des Essais", team=[technicien_b])
    make.step(site, bureau, start=MONDAY, team=[technicien_b])
    factories.planned(bureau, [technicien], MONDAY, "matin")
    _away(technicien, bureau, MONDAY + timedelta(days=1))
    page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    count = '<span class="day-count" aria-hidden="true">{}</span>'
    assert count.format('<span class="count-taken">2</span>') in page
    assert count.format('<span class="count-away">1</span>') in page
    assert 'class="chips chips--counted"' in page
    # Le repère « sur chantier » se reconnaît à sa forme, jamais à sa seule couleur (D-073).
    assert "ws-chip i-helmet" in page
    assert "Repère avec un casque : sur chantier." in page
    assert "Repère vert" not in page
    assert "Chiffre sur fond clair : les personnes prises ce jour-là" in page


def test_the_planning_of_one_person_keeps_its_markers(office, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    page = office.get(
        reverse("planning:month"), {"mois": "2026-12", "personne": technicien.pk}
    ).content.decode()
    assert "day-count" not in page and "chips--counted" not in page
    assert "legend-counts" not in page


# R-36 : les jours de la semaine du mois ne ressemblent plus à des liens -----------------------


def test_month_weekday_headers_are_not_abbreviations(office):
    page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    assert '<th scope="col"><span aria-hidden="true">lun</span>' in page
    assert '<span class="visually-hidden">lundi</span></th>' in page
    assert '<abbr title="lundi">' not in page


# R-32 : les heures précises du matin avant « journée » -------------------------------------


def test_the_day_puts_morning_hours_before_the_whole_day(
    bureau, technicien, technicien_b, make_user
):
    third = make_user("tech3", "technicien", first_name="Prénom3", last_name="Nom03")
    whole = factories.planned(bureau, [technicien], MONDAY, "journee")
    late = factories.planned(
        bureau, [technicien_b], MONDAY, "heure", start_time=time(14), end_time=time(15)
    )
    afternoon = factories.planned(bureau, [third], MONDAY, "apres_midi")
    hours = factories.planned(
        bureau, [technicien_b], MONDAY, "heure", start_time=time(8), end_time=time(10)
    )
    morning = factories.planned(bureau, [third], MONDAY, "matin")
    view = agenda.day(MONDAY, today=MONDAY)
    assert [visit.intervention for visit in view.visits] == [
        morning,
        hours,
        whole,
        afternoon,
        late,
    ]


# R-33 : la liste des absences d'abord ; la saisie s'ouvre par son bouton, à droite des onglets
# (R-118 de la relecture sur le vrai iPad, D-527) --------------------------------------------

ADD_ABSENCE = (
    '<a class="button i-plus" href="/planning/absences/?ajouter#ajouter">Ajouter une absence</a>'
)
ADD_FORM = '<section class="add-absence" aria-labelledby="ajouter">'


def test_the_absence_form_opens_from_its_button_next_to_the_tabs(office, bureau, technicien):
    _away(technicien, bureau, MONDAY)
    page = office.get(reverse("planning:absences")).content.decode()
    bar = page[page.index('<div class="planning-bar">') :]
    bar = bar[: bar.index("</div>")]
    assert bar.index('<nav class="tabs"') < bar.index(ADD_ABSENCE)
    assert ADD_FORM not in page and 'name="start_date"' not in page
    assert "{#" not in page and "R-33" not in page  # aucun commentaire du gabarit à l'écran
    page = office.get(reverse("planning:absences"), {"ajouter": ""}).content.decode()
    assert page.index(ADD_FORM) < page.index('name="start_date"') < page.index('id="liste"')
    # Une absence est listée : « Annuler » referme la saisie.
    assert '<a class="button secondary" href="/planning/absences/">Annuler</a>' in page


def test_the_absence_form_is_open_from_a_day(office, bureau, technicien):
    _away(technicien, bureau, MONDAY)
    page = office.get(reverse("planning:absences"), {"jour": "2026-12-15"}).content.decode()
    assert ADD_FORM in page


def test_the_absence_form_is_open_after_an_error(office, bureau, technicien):
    _away(technicien, bureau, MONDAY)
    page = office.post(reverse("planning:absences"), {}).content.decode()
    assert ADD_FORM in page
    assert "L'absence n'est pas enregistrée" in page


def test_the_absence_form_is_open_when_nothing_is_listed(office, technicien):
    page = office.get(reverse("planning:absences")).content.decode()
    assert ADD_FORM in page
    assert "Aucune absence en cours ni à venir." in page
    # Rien à refermer : sans absence listée, la saisie reste ouverte.
    assert ">Annuler</a>" not in page
