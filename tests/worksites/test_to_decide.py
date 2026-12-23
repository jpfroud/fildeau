"""Travaux supplémentaires pas encore classés (recette R35-1, D-805 ; spec 020, FR-028).

Le bureau ne reçoit aucune alerte quand l'équipe note un travail en plus (D-330) : la liste des
chantiers et la tête d'« À facturer » disent combien attendent sa décision, sans ouvrir chaque
chantier. Bureau et Direction seulement ; rien n'en paraît au terrain. Données fictives.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.worksites import extras, services
from apps.worksites.models import ExtraWorkState
from tests import factories
from tests.pages import as_read
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

LIST = "2 travaux supplémentaires à décider"


def _site(bureau, technicien, name, *works):
    site = make.worksite(bureau, name=name, team=[technicien])
    make.step(site, bureau, label="Pose", team=[technicien])
    return site, [extras.add(site, actor=technicien, text=text) for text in works]


def _page(client, route, **query) -> str:
    return as_read(client.get(reverse(route), query).content.decode())


def _block(page: str) -> str:
    start = page.index('id="travaux-a-decider"')
    return page[start : page.index("</section>", start)]


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_list_says_how_many_wait_for_the_office(
    login_client, bureau, direction, technicien, role
):
    _site(bureau, technicien, "Villa Fictive", "Percer", "Reboucher")
    _site(bureau, technicien, "Studio Fictif")
    client = login_client({"bureau": bureau, "direction": direction}[role])
    page = _page(client, "worksites:list")
    assert page.count("à décider") == 1 and LIST in page
    row = page[page.index("Villa Fictive") :]
    assert LIST in row[: row.index("</a>")]


def test_the_field_reads_nothing_of_it(login_client, bureau, technicien):
    site, _works = _site(bureau, technicien, "Villa Fictive", "Percer", "Reboucher")
    person = factories.subcontractor(factories.company(bureau))
    activate_two_factor(person)
    make.step(site, bureau, label="Carrelage", team=[person])
    for someone in (technicien, person):
        client = login_client(someone)
        page = _page(client, "worksites:list")
        assert "Villa Fictive" in page
        assert "décider" not in page and "travaux supplémentaires" not in page.lower()
        assert client.get(reverse("billing:to_invoice")).status_code == 403


def test_a_decided_or_removed_work_no_longer_counts(office, bureau, technicien):
    site, works = _site(bureau, technicien, "Villa Fictive", "Percer", "Reboucher", "Poncer")
    extras.classify(works[0], ExtraWorkState.BILLABLE, actor=bureau)
    assert LIST in _page(office, "worksites:list")
    extras.remove(works[1], actor=technicien)
    assert "1 travail supplémentaire à décider" in _page(office, "worksites:list")
    extras.classify(works[2], ExtraWorkState.NOT_BILLABLE, actor=bureau)
    assert "à décider" not in _page(office, "worksites:list")
    assert "travaux-a-decider" not in _page(office, "billing:to_invoice")


def test_a_cancelled_worksite_waits_for_nothing(office, bureau, technicien):
    site, _works = _site(bureau, technicien, "Villa Fictive", "Percer", "Reboucher")
    services.cancel(site, actor=bureau)
    page = _page(office, "worksites:list", etat="tous")
    assert "à décider" not in page
    assert "travaux-a-decider" not in _page(office, "billing:to_invoice")


def test_a_facturer_opens_on_the_running_worksites_to_decide(office, bureau, technicien):
    first, _works = _site(bureau, technicien, "Villa Fictive", "Percer", "Reboucher")
    second, _works = _site(bureau, technicien, "Studio Fictif", "Poncer")
    page = _page(office, "billing:to_invoice")
    block = _block(page)
    assert "Travaux supplémentaires à décider (3)" in block
    assert block.index("Villa Fictive") < block.index("Studio Fictif")
    for site in (first, second):
        assert f'href="{reverse("worksites:detail", args=[site.number])}#ws-extras-title"' in block
    assert f"{first.number} · 2 travaux" in block and f"{second.number} · 1 travail" in block
    # En tête : avant les chantiers terminés.
    assert page.index('id="travaux-a-decider"') < page.index('id="chantiers-a-facturer"')
    # Le lien mène à la liste des travaux, où le bureau les classe.
    sheet = office.get(reverse("worksites:detail", args=[first.number])).content.decode()
    assert 'id="ws-extras-title"' in sheet


def test_a_finished_worksite_says_it_on_its_own_line_only(office, bureau, technicien):
    """Déjà écrit sous le chantier terminé ou facturé (D-331, D-673) : jamais deux fois."""
    done, _works = _site(bureau, technicien, "Villa Finie", "Percer")
    billed, _works = _site(bureau, technicien, "Villa Facturée", "Reboucher")
    for site in (done, billed):
        make.finish(site.steps.get(), technicien)
    services.set_invoice(billed, "FA-1", actor=bureau)
    page = _page(office, "billing:to_invoice")
    assert "travaux-a-decider" not in page
    assert "1 travail supplémentaire à décider" in page
    assert "Travaux pas compris dans la facture (1)" in page


def test_the_list_costs_one_query_whatever_the_number(office, bureau, technicien):
    def queries() -> int:
        with CaptureQueriesContext(
            connection,
        ) as found:
            _page(office, "worksites:list")
        return len(found)

    _site(bureau, technicien, "Villa Fictive", "Percer")
    queries()
    one = queries()
    for rank in range(3):
        _site(bureau, technicien, f"Studio Fictif {rank}", "Poncer", "Percer")
    assert queries() == one
