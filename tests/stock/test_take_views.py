"""Écran « J'ai pris au dépôt » (spec 017, US1, T015) : recherche, préchoix, envoi, messages de
refus près de leur champ, « C'est noté » et « Mes prises du jour ». Données fictives."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions import fieldwork
from apps.interventions.models import MaterialLine
from apps.stock import forms, queries, services
from apps.stock.models import Article, Kind, Movement
from tests import factories

pytestmark = pytest.mark.django_db

URL = reverse("stock:take")


def page(response) -> str:
    assert response.status_code == 200
    return response.content.decode()


def post(client, article, *, pour, quantity="2", token=None, unit=None, **extra):
    data = {
        "token": str(token or uuid.uuid4()),
        "article": article.pk,
        "unit": article.unit if unit is None else unit,
        "quantity": quantity,
        "pour": pour,
    }
    return client.post(URL, data, **extra)


# Recherche --------------------------------------------------------------------------------


def test_the_page_offers_the_families_and_no_take_yet(field, item):
    html = page(field.get(URL))
    assert "J'ai pris au dépôt" in html and "Chercher un article" in html
    assert escape(item.family.name) in html
    assert "Aucune prise aujourd'hui." in html


def test_a_search_finds_by_name_family_or_place_ignoring_accents(field, bureau):
    family = factories.family(bureau, name="Raccords d'essai")
    factories.article(bureau, family, name="Coude 90°", location="Étagère B")
    for typed in ("coude", "RACCORDS", "etagere b"):
        html = page(field.get(URL, {"q": typed}))
        assert "Coude 90°" in html and "1 article" in html, typed


def test_one_letter_searches_nothing(field, item):
    html = page(field.get(URL, {"q": "j"}))
    assert escape(item.name) not in html
    assert "Tapez le nom d'un article." in html


def test_search_sent_empty_says_what_to_type(field, item):
    """R-91 : « Chercher » sans rien taper ne revient plus sans un mot ; la page ouverte, rien."""
    assert "Tapez le nom d'un article." in page(field.get(URL, {"q": ""}))
    assert "Tapez le nom d'un article." not in page(field.get(URL))
    assert "Tapez le nom d'un article." not in page(field.get(URL, {"q": "joint"}))


def test_nothing_found_says_what_to_do(field, job, item):
    """R60-3 : venu d'une intervention, un lien pour noter la pièce à la main."""
    said = "Une pièce qui ne vient pas du dépôt se note dans « Matériel »"
    assert said in page(field.get(URL, {"q": "introuvable"}))
    assert said not in page(field.get(URL, {"q": "joint"}))
    html = page(field.get(URL, {"q": "introuvable", "intervention": job.number}))
    assert f'href="{reverse("field:material", args=[job.number])}">Noter une pièce' in html


def test_archived_articles_are_never_offered(field, bureau, item):
    Article.objects.filter(pk=item.pk).update(archived_at=timezone.now(), archived_by=bureau)
    html = page(field.get(URL, {"q": "joint"}))
    assert escape(item.name) not in html and "aucun article trouvé" in html


def test_more_than_twenty_results_ask_to_narrow(field, bureau):
    family = factories.family(bureau, name="Joints")
    for number in range(queries.FIELD_RESULTS + 1):
        factories.article(bureau, family, name=f"Joint d'essai {number:02d}")
    html = page(field.get(URL, {"q": "joint"}))
    assert html.count('class="take-item"') == queries.FIELD_RESULTS
    assert "Dans tout le dépôt&nbsp;: plus de 20 articles" in html
    # Sous la liste, là où elle s'arrête (R56-4).
    assert html.index("Précisez votre recherche") > html.rindex('class="take-item"')


def test_the_live_search_returns_only_its_fragment(field, item):
    response = field.get(URL, {"q": "joint"}, HTTP_HX_REQUEST="true", HTTP_HX_TARGET="take-results")
    html = page(response)
    assert "<html" not in html and escape(item.name) in html
    assert 'id="take-count" hx-swap-oob="innerHTML"' in html and "1 article" in html


def test_a_family_shows_all_its_articles(field, bureau, job):
    """R56-4, D-695 : vingt articles sur vingt-sept, sans un mot : l'ouvrier croyait que le sien
    n'existait pas. Son nom est le titre, « ‹ » revient aux familles, sans perdre le travail."""
    family = factories.family(bureau, name="Robinetterie d'essai")
    for number in range(27):
        factories.article(bureau, family, name=f"Robinet {number:02d}", location="Armoire A")
    html = page(field.get(URL, {"famille": family.pk, "intervention": job.number}))
    assert html.count('class="take-item"') == 27 and "Robinet 26" in html
    assert "27 articles" in html and "Précisez votre recherche" not in html
    assert f'<h1 class="i-box stock-title">{escape(family.name)}</h1>' in html
    assert f'<a class="back" href="{URL}?intervention={job.number}">' in html
    assert "Retour aux familles" in html and 'class="pagination' not in html


def test_a_long_family_turns_its_pages(field, bureau, job):
    family = factories.family(bureau, name="Raccords d'essai")
    for number in range(queries.LIST_SIZE + 2):
        factories.article(bureau, family, name=f"Raccord {number:02d}")
    first = page(field.get(URL, {"famille": family.pk, "intervention": job.number}))
    query = f"famille={family.pk}&amp;intervention={job.number}"
    assert first.count('class="take-item"') == queries.LIST_SIZE
    assert f'<a href="?{query}&amp;page=2">Suivante →</a>' in first
    response = field.get(URL, {"famille": family.pk, "intervention": job.number, "page": "2"})
    second = page(response)
    assert second.count('class="take-item"') == 2 and "Raccord 51" in second
    # L'article touché garde sa place : « Changer d'article » y revient.
    article, url = response.context["results"][0]
    back = f"{URL}?famille={family.pk}&amp;page=2&amp;intervention={job.number}"
    assert f'<a class="take-change" href="{back}">' in page(field.get(url))


def test_a_search_from_a_family_covers_the_whole_depot(field, bureau, item):
    """Le champ et la liste le disent ; vidé, le champ rend la famille."""
    family = factories.family(bureau, name="Robinetterie d'essai")
    tap = factories.article(bureau, family, name="Robinet d'essai")
    opened = page(field.get(URL, {"famille": family.pk}))
    assert "Chercher dans tout le dépôt" in opened and escape(tap.name) in opened
    assert f'<input type="hidden" name="famille" value="{family.pk}">' in opened
    live = {"HTTP_HX_REQUEST": "true", "HTTP_HX_TARGET": "take-results"}
    found = page(field.get(URL, {"famille": family.pk, "q": "joint"}, **live))
    assert escape(item.name) in found and escape(tap.name) not in found
    assert "Dans tout le dépôt&nbsp;: 1 article" in found
    emptied = page(field.get(URL, {"famille": family.pk, "q": ""}, **live))
    assert escape(tap.name) in emptied and "Tapez le nom" not in emptied
    # Avec le bouton « Chercher » : une page de résultats, « ‹ » revient à la famille.
    sent = page(field.get(URL, {"famille": family.pk, "q": "joint"}))
    assert "J'ai pris au dépôt</h1>" in sent
    assert f'<a class="back" href="{URL}?famille={family.pk}">' in sent


def test_an_unknown_family_shows_the_families(field, item):
    html = page(field.get(URL, {"famille": "999999"}))
    assert escape(item.family.name) in html and 'class="take-family"' in html


# Formulaire de la prise -------------------------------------------------------------------


def test_choosing_an_article_opens_its_form_with_its_unit(field, item, job, site):
    html = page(field.get(URL, {"article": item.pk}))
    assert "Enregistrer la prise" in html and "Reste 10 pce" in html
    assert 'name="unit" value="pce"' in html and 'name="token"' in html
    assert f'value="intervention-{job.number}"' in html
    assert f'value="chantier-{site.number}"' in html and "Rien de précis" in html


def test_the_intervention_given_by_the_address_is_preselected(field, item, job):
    html = page(field.get(URL, {"article": item.pk, "intervention": job.number}))
    assert f'value="intervention-{job.number}" checked' in html


def test_a_target_outside_his_lists_is_ignored_silently(field, item, technicien_b, bureau):
    other = factories.planned(bureau, [technicien_b], timezone.localdate())
    html = page(field.get(URL, {"article": item.pk, "intervention": other.number}))
    assert " checked" not in html and other.number not in html


def _context_line(html) -> str:
    start = html.index('<p class="head-context">')
    return html[start : html.index("</p>", start)]


def test_the_page_says_what_the_take_is_for_under_its_title(field, job, site):
    """T-A2 : venu d'une fiche, l'objet et la rue de l'intervention sous le titre ; venu d'un
    chantier, son nom et sa rue ; sans cible, aucune ligne."""
    line = _context_line(page(field.get(URL, {"intervention": job.number})))
    assert escape(job.subject or job.kind_label) in line
    assert escape(job.location.building.street_line) in line
    line = _context_line(page(field.get(URL, {"chantier": site.number})))
    assert escape(site.name) in line and escape(site.building.street_line) in line
    assert 'class="head-context"' not in page(field.get(URL))


def test_an_archived_article_in_the_address_is_ignored(field, bureau, item):
    Article.objects.filter(pk=item.pk).update(archived_at=timezone.now(), archived_by=bureau)
    html = page(field.get(URL, {"article": item.pk}))
    assert "Enregistrer la prise" not in html


# Envoi ------------------------------------------------------------------------------------


def test_a_take_is_noted_and_listed_today(field, item, job):
    response = post(field, item, pour=f"intervention-{job.number}")
    assert response.status_code == 302
    assert response["Location"] == f"{URL}?intervention={job.number}"
    html = page(field.get(response["Location"]))
    assert (
        escape(f"C'est noté : 2 pce Joint d'essai 40 mm, pour l'intervention {job.number}.") in html
    )
    assert "Mes prises du jour" in html and f"Intervention {job.number}" in html
    assert Article.objects.get(pk=item.pk).quantity == Decimal("8")


def test_a_take_for_nothing_returns_to_the_plain_page(field, item):
    response = post(field, item, pour=forms.NOTHING)
    assert (response.status_code, response["Location"]) == (302, URL)


def test_an_htmx_take_redirects_the_whole_page(field, item):
    response = post(field, item, pour=forms.NOTHING, HTTP_HX_REQUEST="true")
    assert response["HX-Redirect"] == URL


def test_the_same_form_sent_again_says_noted_once(field, item):
    token = uuid.uuid4()
    for _ in range(2):
        assert post(field, item, pour=forms.NOTHING, token=token).status_code == 302
    assert Movement.objects.filter(kind=Kind.TAKE).count() == 1


@pytest.mark.parametrize(
    ("data", "field_name", "message"),
    [
        ({"pour": ""}, "pour", forms.CHOOSE_TARGET),
        ({"pour": "intervention-"}, "pour", forms.CHOOSE_TARGET),
        ({"pour": "facture-12"}, "pour", forms.CHOOSE_TARGET),
        ({"quantity": "0"}, "quantity", "La quantité doit être plus grande que 0."),
        ({"quantity": ""}, "quantity", "Les pièces se comptent en nombres entiers, par exemple 2."),
    ],
)
def test_a_refused_field_says_why_next_to_it(field, item, data, field_name, message):
    values = {"pour": forms.NOTHING} | data
    html = page(post(field, item, **values))
    assert escape(message) in html
    assert not Movement.objects.filter(kind=Kind.TAKE).exists()


def test_a_missing_article_asks_to_choose_one(field):
    data = {"token": str(uuid.uuid4()), "unit": "pce", "quantity": "1", "pour": forms.NOTHING}
    html = page(field.post(URL, data))
    assert escape(forms.CHOOSE_ARTICLE) in html


def test_an_unknown_article_asks_to_choose_one(field, item):
    data = {
        "token": str(uuid.uuid4()),
        "article": item.pk + 999,
        "unit": "pce",
        "quantity": "1",
        "pour": forms.NOTHING,
    }
    html = page(field.post(URL, data))
    assert escape(forms.CHOOSE_ARTICLE) in html


def test_a_forged_intervention_is_refused_without_saying_if_it_exists(field, item):
    html = page(post(field, item, pour="intervention-1999-9999"))
    assert escape(services.GONE_INTERVENTION) in html
    assert not MaterialLine.objects.exists()


@pytest.mark.parametrize("status", ["a_poursuivre", "facturee"])
def test_a_closed_intervention_gives_the_v1_message(field, item, job, status):
    factories.force_status(job, status)
    job.refresh_from_db()
    html = page(post(field, item, pour=f"intervention-{job.number}"))
    said = fieldwork.CLOSED_BY_OFFICE  # sans un mot de la facture (D-809)
    if status == "a_poursuivre":
        said = fieldwork.locked_message(job)
    assert escape(said) in html
    assert not MaterialLine.objects.exists()


def test_a_unit_changed_meanwhile_is_refused_next_to_the_quantity(field, item):
    Article.objects.filter(pk=item.pk).update(unit="m")
    html = page(post(field, item, pour=forms.NOTHING, unit="pce"))
    assert escape(services.UNIT_CHANGED) in html and 'aria-invalid="true"' in html


def test_a_form_used_for_another_take_asks_to_reload(field, bureau, item):
    other = factories.article(bureau, name="Coude d'essai 90°")
    token = uuid.uuid4()
    post(field, item, pour=forms.NOTHING, token=token)
    html = page(post(field, other, pour=forms.NOTHING, token=token))
    assert str(services.FORM_USED) in html  # avec son lien vers la dernière version


# « Mes prises du jour » ---------------------------------------------------------------------


def test_a_take_whose_line_was_removed_shows_why_it_cannot_be_cancelled(
    field, technicien, bureau, item, job
):
    services.take(
        actor=technicien,
        article=item,
        quantity="1",
        unit="pce",
        token=uuid.uuid4(),
        intervention=job,
    )
    MaterialLine.objects.update(removed_at=timezone.now(), removed_by=bureau)
    assert escape(queries.LINE_GONE) in page(field.get(URL))


def test_a_take_whose_unit_changed_shows_why_it_cannot_be_cancelled(field, technicien, item):
    services.take(actor=technicien, article=item, quantity="1", unit="pce", token=uuid.uuid4())
    Article.objects.filter(pk=item.pk).update(unit="m")
    assert escape(queries.UNIT_CHANGED_SINCE) in page(field.get(URL))


def test_only_his_takes_of_today_are_listed(field, technicien, technicien_b, item):
    services.take(actor=technicien_b, article=item, quantity="4", unit="pce", token=uuid.uuid4())
    mine = services.take(
        actor=technicien, article=item, quantity="1", unit="pce", token=uuid.uuid4()
    ).movement
    Movement.objects.filter(pk=mine.pk).update(created_at=timezone.now() - timedelta(days=1))
    html = page(field.get(URL))
    assert "Aucune prise aujourd'hui." in html
