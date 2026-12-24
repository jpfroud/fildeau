"""US1 : la Direction relie le compte bexio (FR-001 à FR-008, research.md R3, revue RV1)."""

from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.bexio.models import Connection
from apps.core.models import AuditEntry
from tests.bexio_fake import TOKEN
from tests.core.test_security_headers import LITERAL_POLICY

pytestmark = pytest.mark.django_db
SETTINGS = "/reglages/bexio/"


def start(client):
    """« Relier bexio » : rend les paramètres envoyés à la page d'autorisation."""
    response = client.post("/reglages/bexio/relier/")
    assert response.status_code == 302
    location = urlsplit(response["Location"])
    assert f"{location.scheme}://{location.netloc}" == "https://auth.bexio.com"
    return {key: values[-1] for key, values in parse_qs(location.query).items()}


def finish(client, fake, params, **override):
    code = fake.authorize(params)
    query = {"code": code, "state": params["state"]} | override
    return client.get("/reglages/bexio/retour/", query)


def test_the_tab_lists_the_rights_in_french_and_widens_only_form_action(
    bexio_on, login_client, direction
):
    response = login_client(direction).get(SETTINGS)
    page = response.content.decode()
    assert "Relier bexio" in page
    assert "Créer des brouillons de factures et lire leur état" in page
    assert response["Content-Security-Policy"] == LITERAL_POLICY.replace(
        "form-action 'self'", "form-action 'self' https://auth.bexio.com"
    )
    other = login_client(direction).get("/reglages/")
    assert other["Content-Security-Policy"] == LITERAL_POLICY


def test_the_kit_widens_form_action_to_the_fake_browser_origin(bexio_on, login_client, direction):
    bexio_on.BEXIO_KIT_BROWSER_ORIGIN = "http://localhost:8817"
    response = login_client(direction).get(SETTINGS)
    assert "form-action 'self' http://localhost:8817;" in response["Content-Security-Policy"]


def test_connect_then_callback_links_the_account(bexio_on, bexio_fake, login_client, direction):
    client = login_client(direction)
    params = start(client)
    assert params["code_challenge_method"] == "S256"
    assert params["redirect_uri"].endswith("/reglages/bexio/retour/")
    assert set(params["scope"].split()) >= {"kb_invoice_edit", "contact_edit"}
    response = finish(client, bexio_fake, params)
    assert response.status_code == 302
    connection = Connection.objects.get()
    assert (connection.connected_by, connection.company_name) == (direction, "Exemple Sanitaire SA")
    page = client.get(SETTINGS).content.decode()
    assert "Relié à Exemple Sanitaire SA" in page
    assert "Déconnecter" in page


@pytest.mark.parametrize(
    "forged",
    [{"state": "etat-forge"}, {"state": ""}, {"state": "é"}, {"state": "\u00e9" * 40}],
)
def test_forged_state_links_nothing(bexio_on, bexio_fake, login_client, direction, forged):
    client = login_client(direction)
    params = start(client)
    response = finish(client, bexio_fake, params, **forged)
    assert response.status_code == 302
    assert not Connection.objects.exists()
    assert "pas valable" in client.get(SETTINGS).content.decode()


def test_a_callback_works_once_only(bexio_on, bexio_fake, login_client, direction):
    client = login_client(direction)
    params = start(client)
    code = bexio_fake.authorize(params)
    client.get("/reglages/bexio/retour/", {"code": code, "state": params["state"]})
    Connection.objects.all().delete()
    client.get("/reglages/bexio/retour/", {"code": code, "state": params["state"]})
    assert not Connection.objects.exists()


def test_another_direction_account_cannot_finish(
    bexio_on, bexio_fake, login_client, direction, make_user
):
    params = start(login_client(direction))
    other = make_user("direction.autre", role="direction")
    finish(login_client(other), bexio_fake, params)
    assert not Connection.objects.exists()


def test_expired_start_links_nothing(bexio_on, bexio_fake, login_client, direction, monkeypatch):
    client = login_client(direction)
    params = start(client)
    monkeypatch.setattr("apps.bexio.views.OAUTH_SECONDS", -1)
    session = client.session
    session["bexio_oauth"]["until"] = 0
    session.save()
    finish(client, bexio_fake, params)
    assert not Connection.objects.exists()


def test_refusal_in_bexio_is_said(bexio_on, bexio_fake, login_client, direction):
    client = login_client(direction)
    params = start(client)
    client.get("/reglages/bexio/retour/", {"error": "access_denied", "state": params["state"]})
    assert not Connection.objects.exists()
    assert "refusée dans bexio" in client.get(SETTINGS).content.decode()


def test_connected_account_must_be_disconnected_first(
    bexio_on, bexio_fake, login_client, direction
):
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    response = client.post("/reglages/bexio/relier/")
    assert response["Location"] == SETTINGS


def test_disconnect_erases_and_journals(bexio_on, bexio_fake, login_client, direction):
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    client.post("/reglages/bexio/deconnecter/")
    assert not Connection.objects.exists()
    assert AuditEntry.objects.filter(action="bexio.disconnect").exists()
    assert "Relier bexio" in client.get(SETTINGS).content.decode()


def test_article_is_searched_then_read_again_before_being_kept(
    bexio_on, bexio_fake, login_client, direction
):
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    page = client.get("/reglages/bexio/articles/", {"q": "installateur"}).content.decode()
    assert "MO-01" in page and "MO-02" not in page
    # La recherche rouvre le même onglet : il reste marqué comme ouvert.
    assert f'href="{SETTINGS}" aria-current="page">bexio</a>' in page
    client.post("/reglages/bexio/article/", {"article": "501"})
    connection = Connection.objects.get()
    assert (connection.labour_article_id, connection.labour_article_code) == (501, "MO-01")
    assert bexio_fake.seen("/2.0/article/501")
    assert AuditEntry.objects.filter(action="bexio.article", new_value="MO-01").exists()


def test_the_article_search_says_what_happened(bexio_on, bexio_fake, login_client, direction):
    """Constat R57-12 : la recherche suit la frappe et garde « Chercher » ; sans résultat elle le
    dit, une seule lettre ne demande rien à bexio, et une panne n'est jamais « aucun article »."""
    client = login_client(direction)
    finish(client, bexio_fake, start(client))

    def found(text: str) -> str:
        answer = client.get("/reglages/bexio/articles/", {"q": text})
        page = unescape(answer.content.decode()).replace("\xa0", " ")
        assert '<button type="submit" class="secondary">Chercher</button>' in page
        return page[page.index('id="bx-found"') : page.index("</main>")]

    assert "Aucun article bexio ne correspond à « introuvable »." in found("introuvable")
    sent = len(bexio_fake.requests)
    assert "Aucun article" not in found("m") and "Aucun article" not in found("")
    assert len(bexio_fake.requests) == sent
    bexio_fake.mode = "down"
    failed = found("main")
    assert "bexio ne répond pas pour l'instant." in failed and "Aucun article" not in failed


def test_typing_after_a_lost_access_opens_the_tab_again(
    bexio_on, bexio_fake, login_client, direction
):
    """L'accès retiré dans bexio se découvre pendant la frappe : la page se rouvre et le dit, au
    lieu d'une liste qui se vide sans un mot."""
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    bexio_fake.mode = "unauthorized"
    answer = client.get("/reglages/bexio/articles/", {"q": "main"}, headers={"HX-Request": "true"})
    assert answer.headers["HX-Redirect"] == SETTINGS
    assert "Connexion à renouveler" in client.get(SETTINGS).content.decode()


@pytest.mark.parametrize("posted", ["²", "١", "1" * 5000, "-3", "0", ""])
def test_an_odd_article_choice_is_refused_without_error(
    bexio_on, bexio_fake, login_client, direction, posted
):
    """Revue GStack du lot F13 : un chiffre exotique ne mène jamais à une erreur 500."""
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    page = client.post("/reglages/bexio/article/", {"article": posted}, follow=True)
    assert "Choisissez un article dans la liste." in page.content.decode()
    assert Connection.objects.get().labour_article_id is None
    reads = [seen for seen in bexio_fake.requests if seen.path.startswith("/2.0/article/")]
    assert not [seen for seen in reads if seen.method == "GET"]


def test_tokens_never_appear_in_the_tab(bexio_on, bexio_fake, login_client, direction):
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    page = client.get(SETTINGS).content.decode()
    for token in bexio_fake.access | bexio_fake.refresh:
        assert token not in page


def test_a_second_callback_while_linked_exchanges_nothing(
    bexio_on, bexio_fake, login_client, direction, make_user
):
    """Deux comptes de la Direction lancent « Relier bexio » avant tout retour : le second
    retour ne remplace pas la connexion et n'échange pas son code, donc aucun jeton n'est
    abandonné chez bexio (revue de sécurité, C7)."""
    first = login_client(direction)
    first_params = start(first)
    other = login_client(make_user("direction.autre", role="direction"))
    other_params = start(other)
    finish(first, bexio_fake, first_params)
    exchanges = len(bexio_fake.seen(TOKEN))
    finish(other, bexio_fake, other_params)
    assert len(bexio_fake.seen(TOKEN)) == exchanges
    assert Connection.objects.get().connected_by == direction
    assert "déjà relié" in other.get(SETTINGS).content.decode()


def test_missing_rights_revoke_the_tokens_just_received(
    bexio_on, bexio_fake, login_client, direction
):
    """Droits incomplets : rien n'est relié et les jetons reçus sont révoqués (C7)."""
    bexio_fake.scope = bexio_fake.scope.replace(" kb_offer_show", "")
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    assert not Connection.objects.exists()
    assert len(bexio_fake.revoked) == 1
    assert bexio_fake.refresh == set()


def test_a_failure_after_the_exchange_revokes_the_tokens(
    bexio_on, bexio_fake, login_client, direction
):
    """Utilisateur bexio illisible après l'échange du code : rien de relié, jetons révoqués."""
    bexio_fake.user_id = "pas-un-identifiant"
    client = login_client(direction)
    finish(client, bexio_fake, start(client))
    assert not Connection.objects.exists()
    assert len(bexio_fake.revoked) == 1
    assert bexio_fake.refresh == set()
