"""Nature de chaque demande à l'écran (US5, D-256, D-259, revue technique R8).

Une demande créée par un entretien porte la pastille « Entretien » (violette, flèches de la
répétition, mot toujours écrit) au planning, au tableau de bord, à l'accueil du téléphone, dans
« À planifier », dans la liste et sur la fiche du bureau ; une demande saisie au bureau reste un
« Dépannage », comme avant. Le technicien n'y voit jamais ni prix ni facturation.
"""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from tests import factories, pages

pytestmark = pytest.mark.django_db

PILL = '<span class="job-kind job-kind--maintenance"><span>Entretien</span></span>'


@pytest.fixture
def day():
    return timezone.localdate()


def _place(street, number):
    return factories.location(factories.building(street=street, number=number))


@pytest.fixture
def rule(bureau):
    return factories.maintenance_rule(bureau, location_=_place("Rue Courte", "7"))


@pytest.fixture
def maintenance(bureau, technicien, rule, day):
    """Demande d'entretien planifiée aujourd'hui pour le technicien."""
    occurrence = factories.occurrence(rule, day + datetime.timedelta(days=20))
    factories.planned(bureau, [technicien], day, intervention_=occurrence.intervention)
    occurrence.intervention.refresh_from_db()
    return occurrence.intervention


@pytest.fixture
def repair(bureau, technicien, day):
    return factories.planned(bureau, [technicien], day, location_=_place("Rue Longue", "3"))


def test_the_week_and_the_dashboard_read_the_kind_of_each_request(
    login_client, bureau, maintenance, repair, day
):
    office = login_client(bureau)
    monday = day - datetime.timedelta(days=day.weekday())
    for page in (
        office.get(reverse("planning:week"), {"semaine": monday.isoformat()}).content.decode(),
        office.get(reverse("home")).content.decode(),
    ):
        assert "bar--maintenance" in page and 'class="bar-link i-refresh"' in page
        assert 'Entretien – </span><span class="bar-street">Rue Courte 7</span>' in page
        assert 'Dépannage – </span><span class="bar-street">Rue Longue 3</span>' in page
        # Barre étroite : la rue sans son type de voie, montrée à la place de la rue entière, qui
        # reste lue par les lecteurs d'écran (G7, D-362).
        assert '<span class="bar-short" aria-hidden="true">Courte 7</span>' in page
        assert page.count("bar--maintenance") == 1


def test_a_long_street_is_marked_to_shorten_early(login_client, bureau, technicien, day):
    # Plus de 20 caractères (D-452) : la feuille l'abrège dès 14 rem, son numéro reste lisible.
    place = _place("Chemin des Deux-Fontaines", "14")
    factories.planned(bureau, [technicien], day, location_=place)
    page = login_client(bureau).get(reverse("home")).content.decode()
    assert '<span class="bar-street bar-street--long">Chemin des Deux-Fontaines 14</span>' in page
    assert '<span class="bar-short" aria-hidden="true">Deux-Fontaines 14</span>' in page


def test_the_day_view_writes_entretien(login_client, bureau, maintenance, repair, day):
    page = login_client(bureau).get(reverse("planning:day"), {"jour": day.isoformat()})
    content = page.content.decode()
    assert '<span class="bar visit-bar bar--maintenance"><a class="bar-link i-refresh"' in content
    # I-21 (D-520) : la nature, puis la rue entière, chacune dans son morceau de la barre.
    kind = r'<span class="bar-kind">{}<span class="bar-dash"> – </span></span>'
    street = r'<span class="bar-street">{}\s{}</span>'
    assert re.search(kind.format("Entretien") + street.format("Rue Courte", 7), content)
    assert re.search(kind.format("Dépannage") + street.format("Rue Longue", 3), content)


def test_the_phone_home_shows_the_pill_and_no_price(login_client, technicien, maintenance, repair):
    technician = login_client(technicien)
    home = technician.get(reverse("home")).content.decode()
    assert PILL in home
    assert '<span class="job-kind"><span>Dépannage</span></span>' in home
    # Liseré violet de la carte, comme le vert de « Chantier » ; le dépannage garde le sien.
    assert home.count('<li class="job is-maintenance') == 1
    detail = technician.get(reverse("field:detail", args=[maintenance.number])).content.decode()
    assert '<h1><span aria-hidden="true">Entretien</span>' in detail
    assert 'class="icon-box icon-box--maintenance i-refresh"' in detail
    other = technician.get(reverse("field:detail", args=[repair.number])).content.decode()
    assert 'class="icon-box i-wrench"' in other and "icon-box--maintenance" not in other
    for page in (home, detail):
        content = page[page.index("<main") :]
        pages.assert_absent(content, ("chf", "factur", "prix"), ignore_case=True)


def test_to_plan_shows_the_pill_and_the_due_date(login_client, bureau, rule):
    occurrence = factories.occurrence(rule, datetime.date(2027, 8, 31))
    repair = factories.intervention(bureau)
    page = login_client(bureau).get(reverse("interventions:list")).content.decode()
    # La pastille et la date passent sur deux lignes quand la place manque (1024 px) : la date
    # reste d'un seul tenant.
    assert f'{PILL} <span class="due-date">Échéance le 31.08.2027</span>' in page
    assert '<span class="hint due-hint">' in page
    assert occurrence.intervention.number in page and repair.number in page
    # La carte (téléphone, tablette) et la rangée du bureau (R-131) : l'entretien seulement.
    assert page.count("job-kind--maintenance") == 2


def test_the_office_list_and_detail_show_the_pill(login_client, bureau, rule):
    occurrence = factories.occurrence(rule, datetime.date(2027, 8, 31))
    repair = factories.intervention(bureau)
    office = login_client(bureau)
    listing = office.get(reverse("interventions:list")).content.decode()
    assert listing.count("job-kind--maintenance") == 2  # la carte et la rangée (R-131)
    detail = office.get(
        reverse("interventions:detail", args=[occurrence.intervention.number])
    ).content.decode()
    assert PILL in detail
    assert "Entretien périodique" in detail and "Échéance le 31.08.2027." in detail
    assert reverse("maintenance:detail", args=[rule.pk]) in detail
    other = office.get(reverse("interventions:detail", args=[repair.number])).content.decode()
    assert "job-kind--maintenance" not in other and "Entretien périodique" not in other
