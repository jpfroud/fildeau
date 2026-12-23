"""L'aperçu montre les premières lignes telles qu'elles seront enregistrées (R56-6, D-733).

Un import ne s'annule pas : la personne relit cinq vraies lignes avant de le lancer, puis ouvre la
liste de ce qu'elle vient de créer. Tout ce qui vient du fichier est échappé.
"""

import html
import re
from datetime import date

import pytest
from django.urls import reverse

from apps.interventions.models import Intervention
from apps.stock import services as stock
from apps.tables.imports import articles, directory, flow, interventions, worksites
from tests import factories
from tests.tables import files

pytestmark = pytest.mark.django_db

CLIENTS = ("Type de client", "Nom du client", "Téléphone", "E-mail", "Rue", "Numéro", "NPA")
CLIENTS = (*CLIENTS, "Localité")
WARNING = "Un import ne s'annule pas : relisez ces lignes."


def _client(name, kind="particulier", phone="", email="", number="3"):
    return (kind, name, phone, email, "Chemin du Modèle", number, "1212", "Exempleville")


def _first(kind, rows, user) -> list[dict]:
    """Les lignes montrées : la valeur de chaque titre, sans celles qui manquent."""
    preview = flow.verify(kind, "essai.xlsx", files.xlsx(rows), user)
    assert preview.ok, preview.errors
    return [
        {title: text for title, text in zip(kind.shown, row, strict=True) if text}
        for row in preview.first
    ]


def test_the_directory_shows_the_five_first_lines_as_they_will_be_saved(direction):
    rows = [_client(f"Client {number}", number=str(number)) for number in range(1, 8)]
    rows[0] = _client("  Mme   Exemple ", "PARTICULIER", 780000011, "x@example.com")
    first = _first(directory.KIND, [CLIENTS, *rows], direction)
    assert len(first) == 5
    assert first[0] == {
        "Client": "Mme Exemple",
        "Type": "Particulier",
        "Téléphone": "078 000 00 11",  # complété par son 0, comme sur la fiche
        "E-mail": "x@example.com",
        "Adresse": "Chemin du Modèle 3, 1212 Exempleville",
    }


def test_a_client_already_there_shows_only_what_the_line_adds(direction):
    """Son téléphone n'est pas changé : le montrer ferait croire l'inverse."""
    factories.requester(name="Régie Connue SA", phone="022 000 00 01")
    rows = [
        _client("Régie Connue SA", "régie", 220000099, number="1"),
        _client("Régie Nouvelle SA", "régie", 220000098, number="2"),
        _client("Régie Nouvelle SA", "régie", 220000097, number="4"),
    ]
    known, new, again = _first(directory.KIND, [CLIENTS, *rows], direction)
    assert known["Client"] == "Régie Connue SA · client déjà présent"
    assert "Téléphone" not in known and "Chemin du Modèle 1" in known["Adresse"]
    assert (new["Client"], new["Téléphone"]) == ("Régie Nouvelle SA", "022 000 00 98")
    assert again["Client"] == "Régie Nouvelle SA · même client que plus haut"
    assert "Téléphone" not in again and "Chemin du Modèle 4" in again["Adresse"]


def test_a_worksite_shows_the_client_and_the_manager_found_in_fildeau(direction, bureau):
    factories.requester(name="Mme Exemple", kind="particulier")
    head = tuple(column.title for column in worksites.KIND.columns)
    place = ("Chemin des Essais", "5", "1200", "Genève")
    lead = f"{bureau.last_name} {bureau.first_name}".upper()
    row = ("Villa Exemple", "Particulier", "mme EXEMPLE", *place, "D-001", "48500.5", "120", lead)
    assert _first(worksites.KIND, [head, row], direction) == [
        {
            "Chantier": "Villa Exemple",
            "Client": "Mme Exemple",
            "Adresse": "Chemin des Essais 5, 1200 Genève",
            "Devis": "D-001",
            "Montant du devis": "CHF 48'500.50",
            "Budget d'heures": "120 h",
            "Responsable": bureau.display_name,
        }
    ]


def test_an_article_shows_the_family_of_the_depot(direction):
    stock.create_family(actor=direction, name="Joints")
    head = tuple(column.title for column in articles.KIND.columns)
    row = ("JOINTS", "Joint plat", "pièce", "12.0", "3", "Étagère A2")
    assert _first(articles.KIND, [head, row], direction) == [
        {
            "Article": "Joint plat",
            "Famille": "Joints",
            "Stock de départ": "12 pièces",
            "Seuil d'alerte": "3",
            "Emplacement": "Étagère A2",
        }
    ]


def test_an_intervention_shows_its_state_and_the_start_of_a_long_work(direction):
    factories.requester(name="Régie Exemple SA")
    head = tuple(column.title for column in interventions.KIND.columns)
    base = ("Régie", "régie exemple SA", "Rue des Essais", "1", "1200", "Genève")
    rows = [
        (
            *base,
            "2",
            "App. 21",
            "Mme Exemple",
            "Remplacement du mitigeur.",
            date(2025, 3, 4),
            "F-2025-1",
        ),
        (*base, "", "", "", "Mot " * 60, "05.03.2025", ""),
    ]
    billed, open_ = _first(interventions.KIND, [head, *rows], direction)
    assert billed == {
        "Client": "Régie Exemple SA",
        "Adresse": "Rue des Essais 1, 1200 Genève, App. 21, étage 2",
        "Occupant": "Mme Exemple",
        "Travail": "Remplacement du mitigeur.",
        "Date": "04.03.2025",
        "N° de facture": "F-2025-1",
        "État": "Facturée",
    }
    assert open_["Adresse"] == "Rue des Essais 1, 1200 Genève" and "Occupant" not in open_
    assert open_["État"] == "Terminée" and "N° de facture" not in open_
    assert open_["Travail"].endswith("…") and len(open_["Travail"]) <= 101
    assert not Intervention.objects.exists()


# La page ---------------------------------------------------------------------------------------


def _check(client, rows, **extra) -> str:
    data = {"sorte": "repertoire", "fichier": files.upload(files.xlsx(rows))}
    response = client.post(reverse("tables:import_check"), data, **extra)
    assert response.status_code == 200
    return response.content.decode()


def test_the_page_asks_to_read_these_lines_again(boss):
    rows = [_client(f"Client {number}", number=str(number)) for number in range(1, 8)]
    page = html.unescape(_check(boss, [CLIENTS, *rows]))
    assert "Les 5 premières lignes sur 7, telles qu'elles seront enregistrées" in page
    assert WARNING in page
    # En cartes sous 1024 px : chaque valeur porte le titre de sa colonne ; ce qui manque est omis.
    assert '<td data-label="Client">Client 1</td>' in page
    assert re.search(r'<td data-label="Téléphone" class="tbl-absent">—</td>', page)
    assert "Client 5" in page and "Client 6" not in page


@pytest.mark.parametrize(
    ("count", "title"),
    [
        (1, "La ligne, telle qu'elle sera enregistrée"),
        (3, "Les 3 lignes, telles qu'elles seront enregistrées"),
    ],
)
def test_a_short_file_is_shown_whole(boss, count, title):
    rows = [_client(f"Client {number}", number=str(number)) for number in range(count)]
    assert title in html.unescape(_check(boss, [CLIENTS, *rows]))


def test_what_comes_from_the_file_is_escaped(boss):
    name = "<script>alert(1)</script>"
    page = _check(boss, [CLIENTS, _client(name)])
    assert name not in page and "&lt;script&gt;" in page


def test_lines_with_an_error_or_nothing_to_save_are_not_shown(boss, direction):
    wrong = _check(boss, [CLIENTS, _client("Mme Exemple"), _client("M. Modèle", "ami")])
    assert "Mme Exemple" not in wrong and html.escape(WARNING) not in wrong
    factories.requester(name="Régie Connue SA")
    known = [("Type de client", "Nom du client"), ("Régie", "Régie Connue SA")]
    assert html.escape(WARNING) not in _check(boss, known)


# Après l'import ----------------------------------------------------------------------------------


def _import(client, slug, rows) -> str:
    content = files.xlsx(rows)
    data = {"sorte": slug, "fichier": files.upload(content)}
    page = client.post(reverse("tables:import_check"), data).content.decode()
    token = re.search(r'name="jeton" value="([^"]+)"', page)[1]
    data = {"sorte": slug, "fichier": files.upload(content), "jeton": token}
    response = client.post(reverse("tables:import_run"), data, follow=True)
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def test_after_the_import_a_link_opens_the_list(boss, direction):
    done = _import(boss, "repertoire", [CLIENTS, _client("Mme Exemple")])
    assert "1 ligne du répertoire créée, 0 déjà présente." in done
    link = f'<a href="{reverse("directory:index")}">Voir les fiches créées</a>'
    assert link in done
    # Une fois : la page rouverte ne parle plus de cet import.
    assert link not in html.unescape(boss.get(reverse("tables:import")).content.decode())
    head = tuple(column.title for column in articles.KIND.columns)
    done = _import(boss, "articles", [head, ("Joints", "Joint", "pièce", "1", "", "")])
    assert f'<a href="{reverse("stock:index")}">Voir les articles créés</a>' in done
    head = tuple(column.title for column in interventions.KIND.columns)
    place = ("Chemin du Modèle", "3", "1212", "Exempleville")
    row = ("Particulier", "Mme Exemple", *place, "", "", "", "Travail d'essai.", "04.03.2025", "")
    done = _import(boss, "interventions", [head, row])
    # Le filtre du tableau cache d'habitude les particuliers et les interventions closes.
    found = re.search(r'<a href="([^"]+)">Voir les interventions créées</a>', done)[1]
    number = Intervention.objects.get().number
    assert number in boss.get(found).content.decode()
