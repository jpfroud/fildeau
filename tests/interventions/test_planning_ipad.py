"""Planning et accueil du bureau, vrai iPad à 820 px (lot L4b ; R-111, R-112, R-118).

D-527 (décision 13 de la passe tablette, TAB-B1 et TAB-G6). Données fictives. La mise en page de
768 à 1023 px (barres de 44 px, deux colonnes de l'accueil, boutons sur la rangée de la date, 16 px
sous le mois) est vérifiée par `tests/e2e/test_planning_l4b.py`, dans les polices de la CI.
"""

from datetime import UTC, date, datetime, time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning
from apps.interventions.models import Priority
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


# R-111 : la deuxième ligne d'une barre de la semaine, son heure --------------------------------


def test_a_bar_splits_its_hours_so_a_narrow_one_writes_the_start(office, bureau, technicien):
    hours = factories.planned(
        bureau, [technicien], MONDAY, "heure", start_time=time(8), end_time=time(10)
    )
    assert planning._entry(hours).time_parts == ("08:00", "–10:00")
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    time_line = (
        '<span class="bar-time" aria-hidden="true">08:00<span class="bar-time-end">–10:00</span>'
        "</span>"
    )
    assert time_line in page
    # L'heure entière reste lue dans la barre par les lecteurs d'écran.
    assert "lundi 14.12, 08:00–10:00</span>" in page


def test_a_half_day_bar_writes_its_moment_whole(office, bureau, technicien):
    morning = factories.planned(bureau, [technicien], MONDAY, "matin")
    assert planning._entry(morning).time_parts == ("matin", "")
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    assert '<span class="bar-time" aria-hidden="true">matin</span>' in page


def test_the_dashboard_week_has_no_second_new_button(office):
    # Le planning des équipes du tableau de bord n'a ni barre des vues ni « Nouvelle intervention ».
    page = office.get("/").content.decode()
    assert "head-add" not in page and "bar-add" not in page


# R-112 : l'accueil du bureau sur tablette -----------------------------------------------------


def test_the_office_home_has_urgent_and_today_cards_for_the_tablet(office, bureau, technicien):
    for _ in range(planning.URGENT_ROWS + 1):
        factories.intervention(bureau, priority=Priority.URGENT)
    factories.planned(bureau, [technicien], MONDAY, "matin")
    page = office.get("/").content.decode()
    phone = page[page.index('<div class="home-phone">') :]
    columns = phone[phone.index('<div class="home-columns">') :]
    urgent = columns[: columns.index("</section>")]
    assert '<section class="card home-urgent" aria-labelledby="urgentes-tablette">' in urgent
    assert "Interventions urgentes&nbsp;(3)</h2>" in urgent
    # La troisième, lue pour un écran de bureau assez haut, reste cachée ici (décision 30).
    assert urgent.count('class="dash-row dash-row--urgent') == planning.URGENT_ROWS + 1
    assert urgent.count('<li class="dash-more">') == 1
    assert ">Voir tout<span" in urgent  # le mot écrit, pas le seul chevron du tableau de bord
    assert f'href="{reverse("billing:tracking")}?priorite=urgent"' in urgent  # décision 27
    today = columns[columns.index('<section class="card home-today"') :]
    today = today[: today.index("</section>")]
    assert 'aria-labelledby="du-jour-tablette"' in today
    assert today.count('<a class="dash-row i-pin"') == 1
    # Sous les chiffres, avant « Accès rapide » ; les identifiants ne doublent pas ceux du bureau.
    assert phone.index('class="mini-tiles"') < phone.index('<div class="home-columns">')
    assert phone.index('<div class="home-columns">') < phone.index('id="acces-rapide"')
    assert page.count('id="urgentes"') == 1 and page.count('id="urgentes-tablette"') == 1


def test_the_field_home_has_no_office_cards(login_client, technicien):
    page = login_client(technicien).get("/").content.decode()
    assert "home-columns" not in page and "urgentes-tablette" not in page


# R-118 : « Nouvelle intervention » sur la rangée de la date ------------------------------------


@pytest.mark.parametrize("view", ["planning:week", "planning:month", "planning:day"])
def test_each_view_puts_a_second_new_button_on_its_date_row(office, view):
    page = office.get(reverse(view)).content.decode()
    head = page[page.index('<div class="week-head">') :]
    head = head[: head.index("</div>")]
    assert '<a class="button i-plus head-add" href="' in head
    assert head.index('class="week-nav"') < head.index("head-add")


def test_a_persons_planning_keeps_them_in_both_new_buttons(office, technicien):
    page = office.get(reverse("planning:month"), {"personne": str(technicien.pk)}).content.decode()
    link = f'{reverse("interventions:create")}?personne={technicien.pk}">Nouvelle intervention</a>'
    assert page.count(link) == 2
