"""Droits du dépôt (spec 017 ; FR-008, FR-026, FR-027, SC-006, TM-065), contrôlés par le serveur.

Terrain (US1, US5) : « J'ai pris au dépôt » et « Annuler » pour qui va sur le terrain
(technicien, personne du bureau qui va sur le terrain) ; 403 pour un compte du bureau seul et
pour la Direction ; la connexion pour un visiteur, à chaque adresse et chaque méthode, fragment
compris ; rien de changé. Aucune page du terrain ne montre de prix, de montant ni de
facturation (sans tenir compte des majuscules).
"""

import uuid

import pytest
from django.conf import settings
from django.urls import reverse

from apps.stock import forms, services
from apps.stock.models import Article, Family, Movement
from tests import pages

pytestmark = pytest.mark.django_db

PRICE_WORDS = ("prix", "montant", "chf", "factur")
TAKE = reverse("stock:take")
HTMX = {"HTTP_HX_REQUEST": "true", "HTTP_HX_TARGET": "take-results"}


def _data(item) -> dict:
    return {
        "token": str(uuid.uuid4()),
        "article": item.pk,
        "unit": item.unit,
        "quantity": "1",
        "pour": forms.NOTHING,
    }


# (méthode, paramètres, en-têtes) de chaque appel du terrain
def _calls(item):
    return [
        ("get", {}, {}),
        ("get", {"q": "joint"}, HTMX),
        ("get", {"article": item.pk}, {}),
        ("post", _data(item), {}),
    ]


@pytest.mark.parametrize("who", ["bureau", "direction"])
def test_an_account_that_never_goes_to_the_field_gets_403(request, login_client, item, who):
    client = login_client(request.getfixturevalue(who))
    for method, data, headers in _calls(item):
        assert getattr(client, method)(TAKE, data, **headers).status_code == 403, (method, data)
    assert not Movement.objects.filter(kind="take").exists()


def test_a_visitor_is_sent_to_the_login_page(client, item):
    """HTMX compris : à la place d'un morceau de page, l'adresse où aller, et rien d'autre."""
    for method, data, headers in _calls(item):
        response = getattr(client, method)(TAKE, data, **headers)
        where, status = ("HX-Redirect", 200) if headers else ("Location", 302)
        assert response.status_code == status and not response.content, (method, data)
        assert response[where].startswith(reverse(settings.LOGIN_URL))
    assert not Movement.objects.filter(kind="take").exists()


@pytest.mark.parametrize("who", ["technicien", "office_field"])
def test_whoever_goes_to_the_field_takes(request, login_client, item, who):
    client = login_client(request.getfixturevalue(who))
    for method, data, headers in _calls(item):
        expected = 302 if method == "post" else 200
        assert getattr(client, method)(TAKE, data, **headers).status_code == expected


def test_the_take_page_answers_only_get_and_post(field):
    assert field.put(TAKE).status_code == 405
    assert field.delete(TAKE).status_code == 405


@pytest.mark.parametrize("who", ["technicien", "office_field"])
def test_no_field_page_shows_a_price(request, login_client, item, job, site, who):
    actor = request.getfixturevalue(who)
    client = login_client(actor)
    services.take(actor=actor, article=item, quantity="1", unit="pce", token=uuid.uuid4())
    for data, headers in [
        ({}, {}),
        ({"q": "joint"}, {}),
        ({"q": "joint"}, HTMX),
        ({"article": item.pk, "intervention": job.number}, {}),
    ]:
        html = client.get(TAKE, data, **headers).content.decode()
        pages.assert_absent(html, PRICE_WORDS, (data, headers), ignore_case=True)
    refused = client.post(TAKE, _data(item) | {"quantity": "0"}).content.decode()
    pages.assert_absent(refused, PRICE_WORDS, "refus", ignore_case=True)


# Annulation (US5) ---------------------------------------------------------------------------


def _cancel_url(actor, item):
    movement = services.take(
        actor=actor, article=item, quantity="1", unit="pce", token=uuid.uuid4()
    ).movement
    return reverse("stock:take_cancel", args=[movement.pk]), movement


@pytest.mark.parametrize("who", ["bureau", "direction"])
def test_an_office_only_account_cannot_cancel(request, login_client, technicien, item, who):
    url, movement = _cancel_url(technicien, item)
    assert login_client(request.getfixturevalue(who)).post(url).status_code == 403
    assert not Movement.objects.filter(cancels=movement).exists()


def test_a_visitor_cannot_cancel(client, technicien, item):
    url, movement = _cancel_url(technicien, item)
    response = client.post(url)
    assert response.status_code == 302
    assert response["Location"].startswith(reverse(settings.LOGIN_URL))
    assert not Movement.objects.filter(cancels=movement).exists()


def test_cancel_answers_post_only(field, technicien, item):
    url, movement = _cancel_url(technicien, item)
    assert field.get(url).status_code == 405
    assert not Movement.objects.filter(cancels=movement).exists()


def test_the_take_of_someone_else_is_not_found(login_client, technicien, office_field, item):
    url, movement = _cancel_url(technicien, item)
    assert login_client(office_field).post(url).status_code == 404
    assert not Movement.objects.filter(cancels=movement).exists()


# Bureau (US2) -------------------------------------------------------------------------------

# (route, identifiant : « article », « famille » ou aucun, méthodes acceptées)
OFFICE_ROUTES = [
    ("stock:index", None, ("get",)),
    ("stock:article_new", None, ("get", "post")),
    ("stock:article", "article", ("get",)),
    ("stock:article_edit", "article", ("get", "post")),
    ("stock:entry", "article", ("get", "post")),
    ("stock:count", "article", ("get", "post")),
    ("stock:archive", "article", ("post",)),
    ("stock:reactivate", "article", ("post",)),
    ("stock:families", None, ("get", "post")),
    ("stock:family_rename", "famille", ("get", "post")),
    ("stock:family_remove", "famille", ("post",)),
    ("stock:movements", None, ("get",)),
]
OFFICE_CASES = [(name, kind, method) for name, kind, methods in OFFICE_ROUTES for method in methods]


def _office_url(name, kind, item):
    if kind == "article":
        return reverse(name, args=[item.pk])
    if kind == "famille":
        return reverse(name, args=[item.family_id])
    return reverse(name)


def _snapshot():
    return (
        list(Article.objects.order_by("pk").values()),
        list(Family.objects.order_by("pk").values()),
        list(Movement.objects.order_by("pk").values()),
    )


def _office_data(item) -> dict:
    return {
        "name": "Changé",
        "family": item.family_id,
        "unit": "pce",
        "quantity": "1",
        "version": item.version,
        "last_movement": 0,
    }


def _main(html: str) -> str:
    """Le contenu de la page, sans le menu du bureau (qui mène à la facturation)."""
    return html[html.index('<main id="contenu"') : html.index("</main>")]


@pytest.mark.parametrize(("name", "kind", "method"), OFFICE_CASES)
def test_a_technician_gets_403_on_every_office_page(field, item, name, kind, method):
    before = _snapshot()
    response = getattr(field, method)(_office_url(name, kind, item), _office_data(item))
    assert response.status_code == 403
    assert _snapshot() == before


@pytest.mark.parametrize(("name", "kind", "method"), OFFICE_CASES)
def test_a_visitor_goes_to_the_login_from_every_office_page(client, item, name, kind, method):
    before = _snapshot()
    response = getattr(client, method)(_office_url(name, kind, item), _office_data(item))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse(settings.LOGIN_URL))
    assert _snapshot() == before


@pytest.mark.parametrize("who", ["bureau", "direction", "office_field"])
@pytest.mark.parametrize(("name", "kind"), [(n, k) for n, k, m in OFFICE_ROUTES if "get" in m])
def test_the_office_opens_every_page_without_a_price(request, login_client, item, who, name, kind):
    response = login_client(request.getfixturevalue(who)).get(_office_url(name, kind, item))
    assert response.status_code == 200
    pages.assert_absent(_main(response.content.decode()), PRICE_WORDS, name, ignore_case=True)


@pytest.mark.parametrize(("name", "kind"), [(n, k) for n, k, m in OFFICE_ROUTES if "get" not in m])
def test_a_get_on_an_office_action_is_405(office, item, name, kind):
    before = _snapshot()
    assert office.get(_office_url(name, kind, item)).status_code == 405
    assert _snapshot() == before
