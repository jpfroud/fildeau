"""Les chemins vers la reprise des fichiers Excel (constat R56-5, D-739) : un bouton dans chaque
liste encore vide, une ligne au choix dans « À faire pour démarrer », l'ordre sur la page d'import.
Pour la Direction seulement. Données fictives."""

import re

import pytest
from django.urls import reverse

from apps.core.models import SiteSettings, WorkingDay
from apps.staff import getting_started
from apps.stock.models import Article, Family
from tests.tables import files
from tests.worksites import make

pytestmark = pytest.mark.django_db

IMPORT = "/tableaux/import/"
LISTS = {
    "repertoire": "/repertoire/",
    "chantiers": "/chantiers/",
    "articles": "/depot/",
    "interventions": "/tableaux/sans-bon/",
}
LINE = "Reprendre vos fichiers Excel (facultatif)"


def _door(kind: str) -> str:
    return f'<a class="button secondary" href="{IMPORT}?sorte={kind}">Importer un fichier Excel</a>'


def _empty_card(client, kind: str) -> str:
    """La carte de la liste vide, telle qu'elle est servie."""
    response = client.get(LISTS[kind])
    assert response.status_code == 200, LISTS[kind]
    page = response.content.decode()
    card = page[page.index('<div class="card empty-state"') :]
    return card[: card.index("</div>")]


@pytest.mark.parametrize("kind", LISTS)
def test_an_empty_list_offers_its_file_to_the_direction(login_client, direction, kind):
    client = login_client(direction)
    assert _door(kind) in _empty_card(client, kind)
    # Le bouton ouvre l'import, la bonne sorte déjà choisie.
    page = client.get(f"{IMPORT}?sorte={kind}").content.decode()
    assert re.search(rf'<option value="{kind}" selected>', page)


@pytest.mark.parametrize("kind", LISTS)
def test_the_office_has_the_empty_list_without_that_button(login_client, bureau, kind):
    """L'import est à la Direction seule : personne n'est envoyé vers une page refusée."""
    client = login_client(bureau)
    assert "Importer un fichier Excel" not in _empty_card(client, kind)
    assert client.get(f"{IMPORT}?sorte={kind}").status_code == 403


@pytest.mark.parametrize("path", LISTS.values())
def test_the_field_never_reads_of_the_import(login_client, technicien, path):
    page = login_client(technicien).get(path).content.decode()
    assert IMPORT not in page and "Excel" not in page


def test_a_list_with_something_in_it_has_no_such_button(login_client, direction):
    make.worksite(direction)
    family = Family.objects.create(name="Joints", created_by=direction)
    Article.objects.create(family=family, name="Joint fictif", unit="pièce", created_by=direction)
    client = login_client(direction)
    for kind in ("repertoire", "chantiers", "articles"):
        page = client.get(LISTS[kind]).content.decode()
        assert "Importer un fichier Excel" not in page, kind


# « À faire pour démarrer » ------------------------------------------------------------------------


def _start(client) -> str:
    return client.get(reverse("home")).content.decode()


def _new_company() -> None:
    SiteSettings.objects.all().delete()
    WorkingDay.objects.all().delete()


def _import_an_article(client) -> str:
    """Un vrai import, vérifié puis fait ; rend la page qui le dit."""
    rows = [("Famille", "Article", "Unité", "Stock de départ"), ("Joints", "Fictif", "pièce", "1")]

    def sent(**extra):
        return {
            "sorte": "articles",
            "fichier": files.upload(files.csv_bytes(rows), "stock.csv"),
            **extra,
        }

    preview = client.post(f"{IMPORT}verifier/", sent()).content.decode()
    token = re.search(r'name="jeton" value="([^"]+)"', preview)[1]
    done = client.post(f"{IMPORT}importer/", sent(jeton=token), follow=True)
    assert Article.objects.count() == 1
    return done.content.decode()


def test_the_start_list_ends_with_the_files_until_one_is_imported(login_client, direction):
    _new_company()
    client = login_client(direction)
    page = _start(client)
    assert page.count(LINE) == 2  # au bureau et au téléphone
    lines = page[page.index('class="start-list"') :]
    lines = re.findall(r'<li><a href="([^"]+)">([^<]+)</a></li>', lines[: lines.index("</ol>")])
    assert lines[-1][1] == LINE
    assert client.get(lines[-1][0]).url == IMPORT
    # Ouvert depuis la liste, l'import propose la suite comme les autres points (D-721).
    done = _import_an_article(client)
    strip = done[done.index('class="start-next"') :]
    strip = strip[: strip.index("</nav>")]
    assert "saisir le nom de l&#x27;entreprise</a>" in strip and "Revenir à la liste" in strip
    page = _start(client)
    assert LINE not in page and "À faire pour démarrer" in page


def test_the_optional_line_never_keeps_the_list_open(login_client, direction, monkeypatch):
    """Tous les réglages de l'entreprise faits, sans fichier à reprendre : la carte s'en va ; une
    ligne qui n'est pas un réglage (alertes d'un employé) ne la ramène pas."""
    client = login_client(direction)
    alerts = getting_started.Step("alertes", "staff:list", lambda facts: "Une alerte à activer")
    monkeypatch.setattr(getting_started, "missing", lambda user: [])
    assert "À faire pour démarrer" not in _start(client)
    monkeypatch.setattr(getting_started, "missing", lambda user: [(alerts, "Une alerte à activer")])
    page = _start(client)
    assert "Une alerte à activer" in page and LINE not in page


@pytest.mark.parametrize("reader", ["bureau", "technicien"])
def test_only_the_direction_has_that_line(request, login_client, reader):
    _new_company()
    client = login_client(request.getfixturevalue(reader))
    assert LINE not in _start(client)
    assert client.get(reverse("staff:start_step", args=["fichiers"])).status_code == 403


# La page d'import ---------------------------------------------------------------------------------


def test_the_import_page_says_in_which_order(login_client, direction):
    page = login_client(direction).get(IMPORT).content.decode()
    assert (
        "Dans cet ordre : répertoire, chantiers, articles du dépôt, interventions sans bon." in page
    )
    assert '<ol class="tbl-import-list">' in page
