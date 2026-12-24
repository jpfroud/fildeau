"""US3 : relier le répertoire aux contacts bexio (FR-010 à FR-014), sans choix automatique."""

import time
from html import unescape

import pytest

from apps.bexio import contacts
from apps.bexio.models import Connection, ContactLink
from apps.core.models import AuditEntry
from tests import factories
from tests.bexio.helpers import connect

pytestmark = pytest.mark.django_db


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    return connect(bexio_fake, direction)


@pytest.fixture
def requester():
    return factories.requester(name="Exemple Gérance SA", kind="regie", email="contact@example.com")


def block(client, requester):
    """L'encadré « Contact bexio » de la fiche, seul (les messages et le menu sont à part)."""
    page = client.get(f"/repertoire/demandeurs/{requester.pk}/").content.decode()
    start = page.find('class="bx-requester"')
    return page[start : page.find("</section>", start)] if start >= 0 else ""


def search_page(client, requester, text):
    response = client.get(f"/bexio/demandeurs/{requester.pk}/contact/", {"q": text})
    assert response.status_code == 200
    return response.content.decode()


def test_search_shows_homonyms_and_links_nothing_by_itself(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    page = search_page(client, requester, "Gérance")
    assert page.count('name="contact"') == 2
    assert "Homonyme" in page
    assert "Plusieurs contacts portent le même nom" in page
    assert not ContactLink.objects.exists()
    assert "Aucun contact bexio" in search_page(client, requester, "Inconnu Fictif")


def test_the_contact_search_says_what_happened(linked, bexio_fake, login_client, bureau, requester):
    """Constat R21-6 : la recherche suit la frappe et garde « Chercher » ; une panne n'est jamais
    « aucun contact », et une seule lettre ne demande rien à bexio."""
    client = login_client(bureau)

    def found(text: str) -> str:
        page = unescape(search_page(client, requester, text))
        assert '<button type="submit" class="secondary">Chercher</button>' in page
        return page[page.index('id="bx-found"') : page.index("</main>")]

    assert found("Gérance").count('name="contact"') == 2
    sent = len(bexio_fake.requests)
    assert "Aucun contact" not in found("G")
    assert len(bexio_fake.requests) == sent
    bexio_fake.mode = "down"
    failed = found("Gérance")
    assert "bexio ne répond pas pour l'instant." in failed and "Aucun contact" not in failed


def test_typing_after_a_lost_access_goes_back_to_the_requester(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    url = f"/bexio/demandeurs/{requester.pk}/contact/"
    bexio_fake.mode = "unauthorized"
    typing = {"HX-Request": "true"}
    assert "à reconnecter par la Direction" in unescape(
        client.get(url, {"q": "Gérance"}, headers=typing).content.decode()
    )
    answer = client.get(url, {"q": "Gérance SA"}, headers=typing)
    assert answer.headers["HX-Redirect"] == f"/repertoire/demandeurs/{requester.pk}/"


def test_link_only_after_an_explicit_choice_read_again(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    chosen = next(row for row in bexio_fake.contacts.values() if row["street_name"])
    response = client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": chosen["id"]})
    assert response.status_code == 302
    link = ContactLink.objects.get()
    assert (link.contact_id, link.contact_nr, link.company_id) == (chosen["id"], chosen["nr"], 7)
    assert bexio_fake.seen(f"/2.0/contact/{chosen['id']}", "GET")
    entry = AuditEntry.objects.get(action="bexio.contact_link")
    assert (entry.old_value, entry.new_value) == ("", chosen["nr"])
    page = block(login_client(bureau), requester)
    assert chosen["nr"] in page and "Défaire le lien" in page


def test_the_contact_box_comes_right_after_the_contact_details(
    linked, bexio_fake, login_client, bureau, requester
):
    """Le contact bexio dit qui est le demandeur : il passe avant ses interventions et ses
    chantiers, et « Défaire le lien » demande d'abord (D-392)."""
    first = next(iter(bexio_fake.contacts.values()))
    client = login_client(bureau)
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": first["id"]})
    page = client.get(f"/repertoire/demandeurs/{requester.pk}/").content.decode()
    contact = page.index('class="bx-requester"')
    assert contact < page.index('id="history-title"')
    box = page[contact : page.index("</section>", contact)]
    assert box.index('<details class="remove">') < box.index('class="danger">Défaire le lien')
    assert f'href="/repertoire/demandeurs/{requester.pk}/"' in box  # « Annuler » : la même fiche


@pytest.mark.parametrize("posted", ["²", "1" * 5000, "abc"])
def test_an_odd_contact_choice_is_refused_without_error(
    linked, bexio_fake, login_client, bureau, requester, posted
):
    """Revue GStack du lot F13 : un chiffre exotique ne mène jamais à une erreur 500."""
    client = login_client(bureau)
    page = client.post(
        f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": posted}, follow=True
    )
    assert "Choisissez un contact dans la liste." in page.content.decode()
    assert not ContactLink.objects.exists()


def test_changing_then_undoing_the_link_is_journaled(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    first, second = list(bexio_fake.contacts.values())[:2]
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": first["id"]})
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": second["id"]})
    changed = AuditEntry.objects.filter(action="bexio.contact_link").order_by("pk").last()
    assert (changed.old_value, changed.new_value) == (first["nr"], second["nr"])
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/retirer/")
    assert not ContactLink.objects.exists()
    assert AuditEntry.objects.get(action="bexio.contact_unlink").old_value == second["nr"]


def test_a_vanished_contact_is_said_and_not_linked(
    linked, bexio_fake, login_client, bureau, requester
):
    response = login_client(bureau).post(
        f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": "999999"}
    )
    assert response.status_code == 302
    assert not ContactLink.objects.exists()


def test_creation_is_prefilled_checks_homonyms_then_creates_and_links(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    form = client.get(f"/bexio/demandeurs/{requester.pk}/contact/nouveau/").content.decode()
    assert 'value="Exemple Gérance SA"' in form and "contact@example.com" in form
    assert "Créer quand même" not in form  # pas de case tant qu'aucun homonyme n'est montré
    values = {"person": "False", "name": "Exemple Gérance SA", "mail": "contact@example.com"}
    page = client.post(f"/bexio/demandeurs/{requester.pk}/contact/nouveau/", values)
    assert page.status_code == 200
    assert "Déjà dans bexio sous ce nom" in page.content.decode()
    assert "Créer quand même" in page.content.decode()
    assert not bexio_fake.seen("/2.0/contact", "POST")
    response = client.post(
        f"/bexio/demandeurs/{requester.pk}/contact/nouveau/", values | {"confirm": "on"}
    )
    assert response.status_code == 302
    created = bexio_fake.seen("/2.0/contact", "POST")[0].json
    assert created["contact_type_id"] == 1 and created["user_id"] == created["owner_id"] == 3
    link = ContactLink.objects.get()
    assert AuditEntry.objects.filter(action="bexio.contact_create", new_value=link.contact_nr)


def test_a_link_of_another_bexio_company_is_ignored(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    first = next(iter(bexio_fake.contacts.values()))
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": first["id"]})
    Connection.objects.update(company_id=8)
    page = block(client, requester)
    assert "autre entreprise bexio" in page
    assert first["nr"] not in page


def test_without_usable_connection_the_link_stays_visible_without_actions(
    linked, bexio_fake, login_client, bureau, requester
):
    client = login_client(bureau)
    first = next(iter(bexio_fake.contacts.values()))
    client.post(f"/bexio/demandeurs/{requester.pk}/contact/", {"contact": first["id"]})
    Connection.objects.update(state="renew", access_token="", refresh_token="")
    page = block(client, requester)
    assert first["nr"] in page
    assert "Défaire le lien" not in page and "Changer" not in page


def test_odd_contact_fields_from_bexio_stay_bounded_text(
    linked, bexio_fake, login_client, bureau, requester
):
    """Champs d'un contact d'une autre forme (nombre, liste, texte très long) : du texte borné,
    jamais une erreur (revue de sécurité du lot F13, C6)."""
    row = bexio_fake.add_contact("Exemple Bizarre SA")
    row.update({"name_2": 12, "street_name": ["Rue"], "nr": "9" * 500, "mail": {"x": 1}})
    page = search_page(login_client(bureau), requester, "Bizarre")
    assert "Exemple Bizarre SA 12" in page
    assert "9" * 51 not in page


@pytest.mark.parametrize("spaces", [280, 100_000])
def test_a_long_address_is_cut_quickly(requester, spaces):
    """Adresse faite d'espaces : la préparation du contact reste immédiate (revue de sécurité du
    lot F13, C8)."""
    requester.address = "Rue" + " " * spaces + "x, 1200 Genève"
    start = time.monotonic()
    values = contacts.prefill(requester)
    assert time.monotonic() - start < 0.1
    assert values["street"].startswith("Rue")
