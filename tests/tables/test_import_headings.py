"""Un fichier fait à la main se reprend sans être recopié (constat R56-12, D-734) : titres sous
leurs noms courants, titre au-dessus du tableau, colonnes inconnues dites et laissées de côté,
colonnes obligatoires toutes citées. Rien n'est laissé de côté en silence. Noms fictifs.
"""

import pytest

from apps.directory.models import Building, Requester, RequesterKind
from apps.interventions.models import Intervention
from apps.stock.models import Article
from apps.tables.imports import base, flow, reading
from tests import factories
from tests.tables import files

pytestmark = pytest.mark.django_db


def _verify(user, kind, *rows, name="reprise.xlsx"):
    content = files.xlsx(rows) if name.endswith("xlsx") else files.csv_bytes(rows)
    return flow.verify(flow.KINDS[kind], name, content, user), content


def _import(user, kind, *rows, name="reprise.xlsx"):
    """Vérifié puis importé ; rend ce que l'aperçu disait."""
    preview, content = _verify(user, kind, *rows, name=name)
    assert preview.ok, (preview.file_error, preview.errors)
    done = flow.run(flow.KINDS[kind], name, content, user, preview.token)
    assert isinstance(done, flow.Done)
    return preview


# Les noms courants --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["clients.xlsx", "clients.csv"])
def test_a_file_of_the_client_is_read_under_its_own_titles(direction, name):
    """Aucun titre du modèle ; une ligne de titre, puis une ligne vide au-dessus du tableau."""
    preview = _import(
        direction,
        "repertoire",
        ("Clients, état au 22.12.2026",),
        ("", ""),
        ("Type", "Nom", "Prénom", "Tél.", "Mail", "Adresse", "Code postal", "Ville", "Remarque"),
        *[
            ("Particulier", "Modèle", "Camille", "022 000 00 01", "c@example.com")
            + ("Chemin du Modèle 8 bis", "1200", "Exempleville", "Sonner deux fois.")
        ],
        name=name,
    )
    assert preview.ignored == [] and preview.lines[0].number == 4
    client = Requester.objects.get()
    assert (client.kind, client.name) == (RequesterKind.PARTICULIER, "Camille Modèle")
    assert (client.phone, client.email) == ("022 000 00 01", "c@example.com")
    assert client.address == "Chemin du Modèle 8 bis\n1200 Exempleville"
    assert client.notes == "Sonner deux fois."
    building = Building.objects.get()
    assert (building.street, building.number) == ("Chemin du Modèle", "8 bis")


@pytest.mark.parametrize(
    "title",
    [
        *("Téléphone", "TELEPHONE", "Tél.", "Tel", "tél :", "Téléphone *", "Mobile", "Natel"),
        *("Portable", "N° de téléphone"),
    ],
)
def test_the_usual_names_of_the_phone(direction, title):
    _import(direction, "repertoire", ("Type", "Nom", title), ("Régie", "Essai", "0220000001"))
    assert Requester.objects.get().phone == "022 000 00 01"


def test_the_company_name_comes_before_the_name_of_its_contact(direction):
    """« Raison sociale » remplie : c'est elle ; le nom et le prénom laissés de côté sont dits."""
    preview = _import(
        direction,
        "repertoire",
        ("Type", "Raison sociale", "Nom", "Prénom"),
        ("Régie", "Régie Exemple SA", "Modèle", "Camille"),
        ("Particulier", "", "Essai", "Sam"),
        ("Propriétaire", None, "Dominique Test", "Dominique"),
    )
    assert set(Requester.objects.values_list("kind", "name")) == {
        ("regie", "Régie Exemple SA"),
        ("particulier", "Sam Essai"),
        ("proprietaire", "Dominique Test"),  # le prénom y est déjà
    }
    assert preview.left == [
        "Ligne 2 : la colonne « Nom » n'est pas reprise, « Raison sociale » a déjà une valeur.",
        "Ligne 2 : la colonne « Prénom » n'est pas reprise, elle ne sert que pour un particulier "
        "ou un propriétaire.",
    ]


def test_two_phone_columns_keep_the_first_filled_and_say_the_other(direction):
    preview = _import(
        direction,
        "repertoire",
        ("Type", "Nom", "Natel", "Téléphone"),
        ("Régie", "Essai Un", "079 000 00 01", "022 000 00 01"),
        ("Régie", "Essai Deux", "079 000 00 02", ""),
        ("Régie", "Essai Trois", "022 000 00 03", "022 000 00 03"),
    )
    assert dict(Requester.objects.values_list("name", "phone")) == {
        "Essai Un": "022 000 00 01",
        "Essai Deux": "079 000 00 02",
        "Essai Trois": "022 000 00 03",
    }
    assert preview.left == [
        "Ligne 2 : la colonne « Natel » n'est pas reprise, « Téléphone » a déjà une valeur."
    ]


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Rue des Essais 12", ("Rue des Essais", "12")),
        ("Rue des Essais 12 b", ("Rue des Essais", "12 b")),
        ("Rue des Essais", ("Rue des Essais", "")),
        ("Rue du 31-Décembre", ("Rue du 31-Décembre", "")),
        ("Rue des Essais 12\n1200 Genève", ("Rue des Essais", "12")),
        ("Rue des Essais 12, 1200 Genève", ("Rue des Essais", "12")),
    ],
)
def test_the_number_at_the_end_of_an_address(direction, written, expected):
    _import(
        direction,
        "repertoire",
        ("Type", "Nom", "Adresse", "NPA", "Localité"),
        ("Particulier", "Camille Modèle", written, "1200", "Genève"),
    )
    building = Building.objects.get()
    assert (building.street, building.number) == expected
    assert (building.postal_code, building.city) == ("1200", "Genève")


def test_a_whole_address_in_one_cell_gives_its_postal_code_and_city(direction):
    head = ("Type", "Nom", "Adresse")
    _import(direction, "repertoire", head, ("Particulier", "C. Modèle", "Rue Test 3, 1200 Genève"))
    assert Building.objects.get().normalized_key.endswith("3 1200 geneve")


def test_the_street_column_of_the_template_is_never_split(direction):
    """Accepté hier : la rue s'écrit comme elle est, le numéro reste vide."""
    _import(
        direction,
        "repertoire",
        ("Type de client", "Nom du client", "Rue", "NPA", "Localité"),
        ("Régie", "Régie Exemple", "Rue des Essais 12", "1200", "Genève"),
    )
    building = Building.objects.get()
    assert (building.street, building.number) == ("Rue des Essais 12", "")


def test_the_other_kinds_are_read_the_same_way(direction):
    factories.requester(name="Camille Modèle", kind="particulier")
    client = ("Type", "Nom", "Prénom", "Adresse", "Code postal", "Ville")
    row = ("Particulier", "Modèle", "Camille", "Rue des Essais 5", "1200", "Genève")
    _import(
        direction,
        "interventions",
        (*client, "Travaux", "Date", "Facture"),
        (*row, "Siphon changé.", "05.12.2025", "F-1"),
    )
    work = Intervention.objects.get()
    assert (work.requester.name, work.invoice_ref) == ("Camille Modèle", "F-1")
    assert (work.location.building.street, work.location.building.number) == ("Rue des Essais", "5")
    preview, _ = _verify(
        direction,
        "chantiers",
        ("Chantier", *client, "N° de devis", "Montant", "Heures"),
        ("Villa", *row, "D-1", "1'000.00", "12"),
    )
    assert preview.ok and preview.first == [
        ("Villa", "Camille Modèle", "Rue des Essais 5, 1200 Genève", "D-1", "CHF 1'000.00")
        + ("12 h", "")
    ]
    _import(
        direction,
        "articles",
        ("Famille", "Désignation", "Unité", "Quantité", "Stock minimum"),
        ("Joints", "Joint plat", "pièce", "4", "2"),
    )
    assert Article.objects.get().name == "Joint plat"


# La ligne des titres ------------------------------------------------------------------------------


def test_the_titles_are_looked_for_in_the_first_ten_lines(direction):
    above = [(f"Ligne {number}", "de présentation") for number in range(1, 10)]
    table = [("Type", "Nom"), ("Régie", "Essai")]
    preview, _ = _verify(direction, "repertoire", *above, *table)
    assert preview.ok and [line.number for line in preview.lines] == [11]
    preview, _ = _verify(direction, "repertoire", ("Une de plus", ""), *above, *table)
    assert "Colonnes obligatoires absentes" in preview.file_error


def test_a_file_of_the_template_is_read_as_before(direction):
    """Les titres sur la première ligne remplie, même si une ligne de données leur ressemble."""
    preview, _ = _verify(
        direction,
        "repertoire",
        ("", ""),
        ("Type de client", "Nom du client"),
        ("Régie", "Nom du client"),
    )
    assert preview.ok and [line.values["name"] for line in preview.lines] == ["Nom du client"]


@pytest.mark.parametrize("title", ["Clients, régies, propriétaires", "Clients ; état ; notes"])
def test_the_separator_is_the_one_of_the_titles(direction, title):
    """Un titre au-dessus du tableau ne décide pas du séparateur du CSV."""
    for separator in ",;":
        rows = [title, f"Type{separator}Nom", f"Régie{separator}Essai"]
        content = "\r\n".join(rows).encode()
        preview = flow.verify(flow.KINDS["repertoire"], "clients.csv", content, direction)
        assert preview.ok, (separator, preview.file_error)
        assert [line.values["name"] for line in preview.lines] == ["Essai"]


@pytest.mark.parametrize(
    ("number", "expected"), [("12", ("Rue Test", "12")), ("14", ("Rue Test 12", "14"))]
)
def test_a_number_written_twice_is_never_lost(direction, number, expected):
    """« Adresse » et « Numéro » dans le même fichier : le même numéro, ou les deux gardés."""
    _import(
        direction,
        "repertoire",
        ("Type", "Nom", "Adresse", "N°", "NPA", "Ville"),
        ("Régie", "Essai", "Rue Test 12", number, "1200", "Genève"),
    )
    building = Building.objects.get()
    assert (building.street, building.number) == expected


def test_an_address_that_contradicts_its_columns_is_refused(direction):
    head = ("Type", "Nom", "Adresse", "NPA", "Ville")
    row = ("Régie", "Essai", "Rue Test 12, 1200 Genève", "1227", "Carouge")
    preview, _ = _verify(direction, "repertoire", head, row)
    [error] = preview.errors
    assert (error.number, error.column) == (2, "Adresse")


# Les colonnes laissées de côté --------------------------------------------------------------------


def test_an_unknown_column_is_told_and_never_blocks(direction):
    preview = _import(
        direction,
        "repertoire",
        ("Type", "Anniversaire", "Nom", "Groupe", "", ""),
        ("Régie", "01.01.1970", "Essai", "A", "", "perdu"),
    )
    assert preview.ignored_text == (
        "Colonnes non reprises : « Anniversaire », « Groupe », la colonne F (sans titre)."
    )
    assert Requester.objects.get().name == "Essai"


def test_the_names_of_unknown_columns_are_short_and_bounded(direction):
    many = [f"Colonne {number} {'x' * 200}" for number in range(40)]
    preview, _ = _verify(direction, "repertoire", ("Type", "Nom", *many), ("Régie", "Essai"))
    assert len(preview.ignored) == 40 and all(len(name) < 50 for name in preview.ignored)
    assert preview.ignored_text.count("«") == flow.IGNORED
    assert preview.ignored_text.endswith(f" et {40 - flow.IGNORED} autres.")


def test_the_same_title_twice_is_still_refused(direction):
    rows = [("Type", "Nom", "NOM"), ("Régie", "Essai", "Autre")]
    preview, _ = _verify(direction, "repertoire", *rows)
    assert preview.file_error == "La colonne « NOM » est là deux fois."


# Les colonnes obligatoires ------------------------------------------------------------------------


def test_every_missing_column_is_named_at_once(direction):
    preview, _ = _verify(direction, "chantiers", ("Chantier", "Ville"), ("Villa", "Genève"))
    absent = "« Type de client », « Nom du client », « Rue » et « NPA »"
    assert preview.file_error == f"Colonnes obligatoires absentes : {absent}."
    assert preview.missing
    preview, _ = _verify(direction, "repertoire", ("Type", "Ville"), ("Régie", "Genève"))
    assert preview.file_error == "Colonne obligatoire absente : « Nom du client »."


def test_the_page_offers_the_template_when_a_column_is_missing(login_client, direction):
    content = files.xlsx([("Chantier", "Ville"), ("Villa", "Genève")])
    data = {"sorte": "chantiers", "fichier": files.upload(content, "c.xlsx")}
    page = login_client(direction).post("/tableaux/import/verifier/", data).content.decode()
    assert "Recopiez vos lignes dans le modèle" in page
    refusal = page[page.index("Colonnes obligatoires absentes") :][:900]
    assert "/tableaux/import/modele/chantiers.xlsx" in refusal


def test_the_page_names_the_columns_left_out_escaped(login_client, direction):
    content = files.xlsx([("Type", "Nom", "<b>Groupe</b>"), ("Régie", "Essai", "A")])
    data = {"sorte": "repertoire", "fichier": files.upload(content, "c.xlsx")}
    page = login_client(direction).post("/tableaux/import/verifier/", data).content.decode()
    assert "Colonne non reprise : « &lt;b&gt;Groupe&lt;/b&gt; »." in page.replace("\u00a0", " ")
    assert "<b>Groupe</b>" not in page


# Lecture seule ------------------------------------------------------------------------------------


def test_a_model_of_yesterday_with_its_example_is_still_refused(direction):
    """Les colonnes ajoutées depuis au modèle n'y sont pas : son exemple reste un exemple."""
    for kind in flow.KINDS.values():
        old = [column for column in kind.columns if not column.added]
        rows = [[column.title for column in old], [column.example for column in old]]
        preview = flow.verify(kind, "ancien.xlsx", files.xlsx(rows), direction)
        assert [error.reason for error in preview.errors] == [base.EXAMPLE], kind.slug


def test_the_limit_of_lines_counts_the_lines_of_the_table():
    rows = [("Clients",), ("Type", "Nom"), *(("Régie", f"Essai {n}") for n in range(5_001))]

    def rank(cells):
        return 1 if cells[0] == "Type" else 0

    with pytest.raises(reading.Unreadable, match="plus de 5"):
        reading.read("c.csv", files.csv_bytes(rows), rank)
    found = reading.read("d.csv", files.csv_bytes(rows[:-1]), rank)
    assert (found.headings, len(found.rows)) == (("Type", "Nom"), 5_000)
