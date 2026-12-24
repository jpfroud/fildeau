"""Inscriptions du dépôt (spec 017, US1, T016) : « J'ai pris au dépôt » sur la fiche du terrain
d'une intervention ouverte, encadré « Matériel pris au dépôt » de la fiche d'un chantier (onglet
« Étapes »), lectures fixes. Données fictives, aucun prix."""

import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.interventions import extensions
from apps.stock import hooks, services
from apps.worksites import services as worksite_services
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

PRICE_WORDS = ("prix", "montant", "chf", "factur")


def _field_detail(client, job):
    response = client.get(reverse("field:detail", args=[job.number]))
    assert response.status_code == 200
    return response.content.decode()


def _sheet(client, site, tab="etapes"):
    response = client.get(reverse("worksites:detail", args=[site.number]), {"onglet": tab})
    assert response.status_code == 200
    return response.content.decode()


def _take(actor, article, site, quantity="2"):
    return services.take(
        actor=actor,
        article=article,
        quantity=quantity,
        unit=article.unit,
        token=uuid.uuid4(),
        worksite=site,
    )


# Fiche du terrain ---------------------------------------------------------------------------


def test_an_open_intervention_offers_the_take_with_it_chosen(field, job):
    html = _field_detail(field, job)
    url = f"{reverse('stock:take')}?intervention={job.number}"
    assert f'href="{url}"' in html and "J&#x27;ai pris au dépôt" in html


def test_a_closed_intervention_offers_no_take(field, job):
    factories.force_status(job, "terminee")
    assert "pris au dépôt" not in _field_detail(field, job)


def test_the_action_costs_no_query(field, job):
    with extensions.use():
        _field_detail(field, job)  # session et réglages déjà lus
        with CaptureQueriesContext(connection) as without:
            _field_detail(field, job)
    with extensions.use(actions=[hooks.take_action]), CaptureQueriesContext(connection) as with_:
        html = _field_detail(field, job)
    assert "pris au dépôt" in html
    assert len(with_) == len(without)


def test_the_action_is_only_for_whoever_goes_to_the_field(rf, bureau, job):
    request = rf.get("/")
    request.user = bureau
    assert hooks.take_action(request, job) == []


# Fiche d'un chantier ------------------------------------------------------------------------


def test_an_empty_box_offers_the_take_to_the_team(field, site):
    html = _sheet(field, site)
    assert "Matériel pris au dépôt (0)" in html and "Aucune prise pour ce chantier." in html
    take = f'href="{reverse("stock:take")}?chantier={site.number}"'
    assert take in html
    # Relecture du 22.12.2026 : l'information d'abord, puis le bouton.
    assert html.index("Aucune prise pour ce chantier.") < html.index(take)


def test_the_button_follows_the_takes(field, technicien, item, site):
    _take(technicien, item, site, "2")
    html = _sheet(field, site)
    box = html[html.index('<section class="stock-box"') :]
    box = box[: box.index("</section>")]
    assert box.index("Joint d&#x27;essai 40 mm") < box.index("J'ai pris au dépôt</a>")
    assert '<div class="actions stock-box-actions"><a class="button secondary i-plus"' in box


def test_the_box_lists_the_takes_of_the_worksite(field, technicien, item, site):
    _take(technicien, item, site, "2")
    html = _sheet(field, site)
    assert "Matériel pris au dépôt (1)" in html
    assert escape("2 pce Joint d'essai 40 mm") in html and "Tom T." in html
    pages.assert_absent(html, PRICE_WORDS[:2], "encadré", ignore_case=True)


def test_the_box_shows_the_ten_latest_and_the_total(field, technicien, item, site):
    for number in range(1, 13):
        _take(technicien, item, site, str(number))
    html = _sheet(field, site)
    assert "Matériel pris au dépôt (12)" in html
    assert "Les 10 dernières prises sur 12." in html
    assert '">12 pce Joint' in html and '">3 pce Joint' in html
    assert '">2 pce Joint' not in html and '">1 pce Joint' not in html


def test_the_office_sees_the_box_without_the_button(office, technicien, item, site):
    _take(technicien, item, site)
    html = _sheet(office, site)
    assert "Matériel pris au dépôt (1)" in html
    assert f"{reverse('stock:take')}?chantier=" not in html
    movements = f"{reverse('stock:movements')}?type=prises&amp;chantier={site.number}"
    assert f'href="{movements}"' in html and "Voir les prises" in html


def test_only_the_office_sees_the_movements_link(field, technicien, item, site):
    _take(technicien, item, site)
    assert "Voir les prises" not in _sheet(field, site)


def test_a_finished_worksite_offers_no_take(field, bureau, technicien):
    worksite = make.worksite(bureau, team=[technicien])
    make.finish(make.step(worksite, bureau), bureau)
    html = _sheet(field, worksite)
    assert "Matériel pris au dépôt (0)" in html and "?chantier=" not in html


def test_a_cancelled_worksite_offers_no_take_to_the_office_field_worker(
    login_client, office_field, bureau, site
):
    worksite_services.cancel(site, actor=bureau)
    html = _sheet(login_client(office_field), site)
    assert "Matériel pris au dépôt" in html and "?chantier=" not in html


def test_the_box_is_only_under_the_steps(field, site):
    assert "Matériel pris au dépôt" not in _sheet(field, site, "plans")


def test_the_box_reads_the_same_with_0_or_30_takes(field, technicien, bureau, site):
    _sheet(field, site)  # session et réglages déjà lus
    with CaptureQueriesContext(connection) as empty:
        _sheet(field, site)
    articles = [factories.article(bureau, name=f"Article d'essai {n}") for n in range(3)]
    for number in range(30):
        _take(technicien, articles[number % 3], site, "1")
    with CaptureQueriesContext(connection) as full:
        html = _sheet(field, site)
    assert "Matériel pris au dépôt (30)" in html
    assert len(full) == len(empty)
