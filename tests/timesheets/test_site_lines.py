"""Recette R17-1 (D-789) : la semaine d'une personne montre ses jours de chantier, avec leur part
de la journée, lue dans le calcul de la fiche du chantier (``sites.worker_days``, D-683) ; le
total du jour ne change pas. Données fictives seulement.
"""

import html
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.timesheets import pages, sites
from tests.worksites import make

from .conftest import AFTER_WEEK, WEEK, fictitious_week

pytestmark = pytest.mark.django_db

MONDAY, TUESDAY, WEDNESDAY = WEEK, WEEK + timedelta(days=1), WEEK + timedelta(days=2)


@pytest.fixture
def site(bureau, worker):
    """Chantier dont l'étape du lundi au mercredi de la semaine du critère compte Tom."""
    site = make.worksite(bureau, name="Villa des Heures")
    make.step(site, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    return site


def _week(person, viewer):
    return pages.person_week(person, WEEK, viewer=viewer, now=AFTER_WEEK)


def _page(response) -> str:
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def test_each_site_day_shows_its_part_and_the_day_total_does_not_change(
    clock, site, bureau, worker
):
    """Lundi 8 h ; mardi 6 h 30 (l'urgence de 10:00 à 11:30 est retirée) ; mercredi 8 h (l'urgence
    du soir n'en fait pas partie) : 22 h 30, le total de la fiche du chantier."""
    fictitious_week(worker, bureau)
    found = _week(worker, bureau)
    url = reverse("worksites:detail", args=[site.number])
    assert [day.sites for day in found.days[:4]] == [
        (pages.SiteLine("Villa des Heures", "8 h", url),),
        (pages.SiteLine("Villa des Heures", "6 h 30", url),),
        (pages.SiteLine("Villa des Heures", "8 h", url),),
        (),
    ]
    assert [day.count.total for day in found.days[:3]] == [480, 480, 660]
    assert sites.PROVIDER.of(site, AFTER_WEEK).total == "22 h 30"


def test_a_day_on_two_sites_is_shared_like_on_their_sheets(clock, site, bureau, worker):
    workshop = make.worksite(bureau, name="Atelier du Pont")
    make.step(workshop, bureau, start=MONDAY, end=MONDAY, team=[worker])
    monday = _week(worker, bureau).days[0]
    assert [(line.name, line.hours) for line in monday.sites] == [
        ("Atelier du Pont", "4 h"),
        ("Villa des Heures", "4 h"),
    ]
    assert monday.count.total == 480


def test_the_office_page_and_my_hours_show_the_site_line(clock, login_client, site, bureau, worker):
    fictitious_week(worker, bureau)
    url = reverse("worksites:detail", args=[site.number])
    line = (
        f'<li class="ts-item-site"><a href="{url}"><span class="visually-hidden">Chantier '
        '</span>Villa des Heures</a><span class="dot"> </span><span class="ts-item-text">6 h 30'
        "</span></li>"
    )
    office = _page(login_client(bureau).get(f"/heures/{worker.pk}/"))
    assert line in office
    mine = _page(login_client(worker).get(f"/profil/heures/?semaine={WEEK:%Y-%m-%d}"))
    assert line in mine
    assert login_client(worker).get(url).status_code == 200


def test_a_shared_day_says_where_its_parts_come_from(clock, login_client, site, bureau, worker):
    """Constat R60-2 : un ouvrier lisait « 31 min » sur un chantier où il n'était pas allé. Sous les
    chantiers d'une journée partagée, « Mes heures » dit d'où vient la part, une fois ; rien pour un
    seul chantier, rien sur la page du bureau (ce n'est pas son planning)."""
    said = "Réparti d'après votre planning."
    own, office = f"/profil/heures/?semaine={WEEK:%Y-%m-%d}", f"/heures/{worker.pk}/"
    assert said not in _page(login_client(worker).get(own))
    workshop = make.worksite(bureau, name="Atelier du Pont")
    make.step(workshop, bureau, start=MONDAY, end=MONDAY, team=[worker])
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(own))
    assert page.count(said) == 1
    monday = page[: page.index("Mardi")]
    assert monday.index("Atelier du Pont") < monday.index("Villa des Heures") < monday.index(said)
    assert said not in _page(login_client(bureau).get(office))


def test_no_site_line_before_the_tracking_start_nor_on_a_day_off(clock, site, bureau, worker):
    """Une journée qui ne compte pas (congé, avant le suivi des heures) ne donne aucune ligne."""
    from apps.core.models import SiteSettings

    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "", "hours_since": TUESDAY}
    )
    found = _week(worker, bureau)
    assert [len(day.sites) for day in found.days[:3]] == [0, 1, 1]
    assert found.days[0].count.total == 0


def test_the_week_reads_the_same_number_of_queries_whatever_the_sites(clock, site, bureau, worker):
    def count() -> int:
        with CaptureQueriesContext(connection) as queries:
            _week(worker, bureau)
        return len(queries)

    few = count()
    for name in ("Atelier du Pont", "Chalet des Essais", "Maison du Lac"):
        more = make.worksite(bureau, name=name)
        make.step(more, bureau, start=MONDAY, end=WEEK + timedelta(days=4), team=[worker])
    fictitious_week(worker, bureau)
    assert count() == few
