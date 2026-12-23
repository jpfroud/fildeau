"""Une erreur de l'import dit où regarder (constat R56-7, D-734) : la ligne, la personne, le titre
de la colonne et la valeur lue, dans l'encadré rouge commun. La valeur est coupée et échappée : un
fichier n'est pas une donnée sûre. Noms fictifs.
"""

import html
import re
from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.tables.imports import flow, values
from tests import factories
from tests.pages import as_read
from tests.tables import files

pytestmark = pytest.mark.django_db

DIRECTORY = ("Type de client", "Nom du client", "Rue", "NPA", "Localité")
CHECK = "/tableaux/import/verifier/"


def _errors(user, kind, *rows, name="reprise.xlsx") -> list[str]:
    content = files.xlsx(rows) if name.endswith("xlsx") else files.csv_bytes(rows)
    preview = flow.verify(flow.KINDS[kind], name, content, user)
    assert preview.file_error == ""
    return [error.text for error in preview.errors]


def _page(client, kind, *rows) -> str:
    data = {"sorte": kind, "fichier": files.upload(files.xlsx(rows), "reprise.xlsx")}
    return as_read(client.post(CHECK, data).content.decode()).replace("\u00a0", " ")


@pytest.mark.parametrize("name", ["reprise.xlsx", "reprise.csv"])
def test_the_line_the_person_and_the_value_are_told(direction, name):
    rows = [("Particulier", f"M. Modèle {n}", "Rue Test", "1205", "Genève") for n in range(4)]
    wrong = ("Particulier", "M. Modèle", "Rue Test", "12O5", "Genève")
    assert _errors(direction, "repertoire", DIRECTORY, *rows, wrong, name=name) == [
        "Ligne 6 · M. Modèle · NPA « 12O5 » : quatre chiffres attendus (cinq en France)"
    ]


def test_the_column_has_the_title_of_the_file(direction):
    head = ("Type", "Raison sociale", "Adresse", "Code postal", "Ville")
    row = ("Régie", "Régie Essai", "Rue Test 1", "120", "Genève")
    assert _errors(direction, "repertoire", head, row) == [
        "Ligne 2 · Régie Essai · Code postal « 120 » : quatre chiffres attendus (cinq en France)"
    ]


def test_the_column_of_the_name_is_not_told_twice(direction):
    factories.requester(name="Régie Double")
    factories.requester(name="Régie Double")
    found = _errors(
        direction,
        "repertoire",
        DIRECTORY,
        ("Régie", "", "Rue Test", "1205", "Genève"),
        ("Régie", "Régie Double", "Rue Test", "1205", "Genève"),
        ("Inconnu", "Essai", "Rue Test", "1205", "Genève"),
    )
    assert found[0] == "Ligne 2 · Nom du client : cette valeur est obligatoire"
    assert found[1].startswith("Ligne 3 · Nom du client « Régie Double » : plusieurs clients ")
    assert found[2].startswith("Ligne 4 · Essai · Type de client « Inconnu » : écrivez Régie, ")


def test_a_whole_line_in_error_names_who_it_is(direction):
    row = ("Régie", "Régie Essai", "Rue Test", "1205", "Genève")
    assert _errors(direction, "repertoire", DIRECTORY, row, row) == [
        "Ligne 3 · Régie Essai : déjà plus haut dans ce fichier, ligne 2"
    ]


def test_a_date_is_written_as_in_switzerland(direction):
    """Une cellule date d'Excel, refusée parce qu'elle est à venir."""
    factories.requester(name="Régie Essai")
    later = timezone.localdate() + timedelta(days=30)
    [error] = _errors(
        direction,
        "interventions",
        (*DIRECTORY, "Travail", "Date d'intervention"),
        ("Régie", "Régie Essai", "Rue Test", "1205", "Genève", "Fuite", later),
    )
    assert error.startswith(f"Ligne 2 · Régie Essai · Date d'intervention « {later:%d.%m.%Y} » : ")


def test_a_number_and_a_date_are_quoted_as_they_are_read():
    read = [1250.0, 1250.5, date(2026, 12, 5), "  deux \n mots ", None]
    assert [values.quoted(value) for value in read] == [
        "1250",
        "1250.5",
        "05.12.2026",
        "deux mots",
        "",
    ]


def test_every_kind_says_who_its_line_is_about():
    for kind in flow.KINDS.values():
        assert kind.named in kind.required, kind.slug


# À l'écran --------------------------------------------------------------------------------------


def test_the_red_box_tells_what_to_do_then_each_error(login_client, direction):
    wrong = [("Régie", f"Essai {n}", "Rue Test", "12", "Genève") for n in range(2)]
    page = _page(login_client(direction), "repertoire", DIRECTORY, *wrong)
    box = page[page.index('<div class="errors tbl-import-errors"') :]
    box = box[: box.index("</div>")]
    assert "Corrigez votre fichier, puis choisissez-le de nouveau." in box
    assert "Rien n&#x27;est importé" in box or "Rien n'est importé" in box
    assert len(re.findall(r"<li>Ligne \d+ · Essai \d · NPA « 12 » : quatre chiffres", box)) == 2
    assert 'name="jeton"' not in page and "import/importer/" not in page


def test_what_the_file_says_is_cut_and_escaped(login_client, direction):
    evil = "<script>alert(1)</script>" + "x" * 500
    row = (evil, f"<b>Essai</b>{'y' * 500}", "Rue Test", evil, "Genève")
    page = _page(login_client(direction), "repertoire", DIRECTORY, row)
    assert "<script>alert(1)" not in page and "<b>Essai" not in page
    assert "x" * 41 not in page and "y" * 41 not in page
    lines = [html.unescape(line) for line in re.findall(r"<li>(Ligne 2 .*?)</li>", page)]
    assert lines[1].startswith("Ligne 2 · Nom du client « <b>Essai</b>y")
    assert lines[2].startswith("Ligne 2 · <b>Essai</b>y") and "… · NPA « <script>" in lines[2]


def test_two_hundred_errors_are_shown_with_their_total(login_client, direction):
    wrong = [("Régie", f"Essai {n}", "Rue Test", "12", "Genève") for n in range(203)]
    page = _page(login_client(direction), "repertoire", DIRECTORY, *wrong)
    assert page.count("<li>Ligne ") == flow.SHOWN
    assert "200 erreurs montrées sur 203." in page
