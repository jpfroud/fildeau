"""Sortes d'import (US6, T035, D-343, D-344 ; data-model.md « Import ») : chaque colonne
obligatoire, chaque longueur, chaque refus avec sa raison en français, l'existence lue par lots
et la création par les fonctions des apps."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.directory import services
from apps.directory.forms import POSTAL_CODE
from apps.directory.models import Building, Requester
from apps.stock import services as stock
from apps.stock.models import Article, Family, Kind, Movement
from apps.tables.imports import articles, directory, worksites
from apps.tables.imports.base import NEW, PRESENT, REQUIRED, Line, Problem, too_long
from apps.worksites import services as sites
from apps.worksites.models import Worksite

ARTICLE = {
    "Famille": "Robinetterie",
    "Article": "Mitigeur d'évier",
    "Unité": "pièce",
    "Stock de départ": "12",
    "Seuil d'alerte": "3",
    "Emplacement": "Étagère B1",
}


def _line(kind, cells, number=2):
    line = Line(number, dict(cells))
    kind.check(line)
    return line


def _reasons(line):
    return {(problem.column, problem.reason) for problem in line.problems}


def test_an_article_line_is_read():
    line = _line(articles.KIND, ARTICLE)
    assert line.problems == []
    assert line.values == {
        "family": "Robinetterie",
        "name": "Mitigeur d'évier",
        "unit": "pièce",
        "quantity": Decimal("12"),
        "threshold": Decimal("3"),
        "location": "Étagère B1",
    }


@pytest.mark.parametrize("title", ["Famille", "Article", "Unité", "Stock de départ"])
def test_each_required_article_column(title):
    assert _reasons(_line(articles.KIND, {**ARTICLE, title: " "})) == {(title, REQUIRED)}


@pytest.mark.parametrize(
    ("title", "limit"), [("Famille", 60), ("Article", 120), ("Unité", 20), ("Emplacement", 100)]
)
def test_each_article_length(title, limit):
    assert _line(articles.KIND, {**ARTICLE, title: "x" * limit}).problems == []
    too_much = _line(articles.KIND, {**ARTICLE, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


def test_article_refusals_say_why():
    line = _line(
        articles.KIND,
        {**ARTICLE, "Article": "Mitigeur CHF 45", "Stock de départ": "-1", "Seuil d'alerte": "0"},
    )
    assert _reasons(line) == {
        ("Article", stock.MONEY),
        ("Stock de départ", "La quantité doit être 0 ou plus."),
        ("Seuil d'alerte", "La quantité doit être plus grande que 0."),
    }


@pytest.mark.django_db
def test_articles_already_present_are_found_in_one_query(direction, django_assert_num_queries):
    joints = stock.create_family(actor=direction, name="Joints")
    stock.create_article(
        actor=direction, family=joints, name="Joint ½", unit="pièce", quantity=Decimal("4")
    )
    lines = [
        _line(articles.KIND, {**ARTICLE, "Famille": "JOINTS", "Article": "joint ½"}),
        _line(articles.KIND, ARTICLE),
    ]
    with django_assert_num_queries(1):
        assert articles.KIND.look_up(lines) == [PRESENT, NEW]
    assert articles.KIND.announce(lines) == ["Familles à créer : 1 (Robinetterie)"]


@pytest.mark.django_db
def test_articles_are_created_by_the_depot_with_their_starting_stock(direction):
    first = _line(articles.KIND, ARTICLE)
    second = _line(
        articles.KIND,
        {**ARTICLE, "Famille": "robinetterie", "Article": "Robinet", "Seuil d'alerte": ""},
    )
    for line in (first, second):
        articles.KIND.create(line.values, actor=direction)
    assert list(Family.objects.values_list("name", flat=True)) == ["Robinetterie"]
    made = Article.objects.get(name="Mitigeur d'évier")
    assert (made.quantity, made.threshold, made.location) == (12, 3, "Étagère B1")
    start = Movement.objects.get(article=made)
    assert (start.kind, start.quantity) == (Kind.START, made.quantity)
    assert Article.objects.get(name="Robinet").threshold is None
    with pytest.raises(ValidationError) as refused:
        articles.KIND.create(first.values, actor=direction)
    assert [problem.column for problem in articles.KIND.problems(refused.value)] == ["Article"]


DIRECTORY = {
    "Type de client": "Régie",
    "Nom du client": "Exemple Gérance SA",
    "Téléphone": "022 000 00 01",
    "E-mail": "contact@example.com",
    "Rue": "Rue des Essais",
    "Numéro": "12",
    "NPA": "1200",
    "Localité": "Genève",
}
NO_PLACE = {"Rue": "", "Numéro": "", "NPA": "", "Localité": ""}


def test_a_directory_line_is_read():
    line = _line(directory.KIND, DIRECTORY)
    assert line.problems == []
    assert (line.values["kind"], line.values["postal_code"]) == ("regie", "1200")
    assert _line(directory.KIND, {**DIRECTORY, "Type de client": "administration PUBLIQUE"})
    assert _line(directory.KIND, {**DIRECTORY, **NO_PLACE}).problems == []


@pytest.mark.parametrize("title", ["Type de client", "Nom du client"])
def test_each_required_directory_column(title):
    assert _reasons(_line(directory.KIND, {**DIRECTORY, title: ""})) == {(title, REQUIRED)}


@pytest.mark.parametrize(
    ("title", "limit"),
    [("Nom du client", 200), ("Téléphone", 50), ("Rue", 200), ("Numéro", 20), ("Localité", 100)],
)
def test_each_directory_length(title, limit):
    assert _line(directory.KIND, {**DIRECTORY, title: "x" * limit}).problems == []
    too_much = _line(directory.KIND, {**DIRECTORY, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


def test_directory_refusals_say_why():
    line = _line(
        directory.KIND,
        {**DIRECTORY, "Type de client": "Gérance", "E-mail": "pas une adresse", "NPA": "12"},
    )
    assert _reasons(line) == {
        ("Type de client", directory.BAD_KIND),
        ("E-mail", directory.BAD_EMAIL),
        ("NPA", POSTAL_CODE),
    }
    assert "Régie, Propriétaire, Particulier ou Administration publique" in directory.BAD_KIND
    half = _line(directory.KIND, {**DIRECTORY, **NO_PLACE, "Numéro": "12"})
    assert _reasons(half) == {(title, directory.ADDRESS) for title in ("Rue", "NPA", "Localité")}


@pytest.mark.django_db
def test_directory_lines_already_present_are_found_by_batch(direction, django_assert_num_queries):
    agency, _ = services.find_or_create_requester(
        kind="regie", name="Exemple Gérance SA", actor=direction
    )
    services.find_or_create_building(
        street="Rue des Essais", number="12", postal_code="1200", city="Genève", actor=direction
    )
    for _ in range(2):
        Requester.objects.create(kind="particulier", name="Sacha Exemple")
    lines = [
        _line(directory.KIND, {**DIRECTORY, "Nom du client": "exemple  gérance sa"}),
        _line(directory.KIND, {**DIRECTORY, "Rue": "Chemin des Essais"}),
        _line(directory.KIND, {**DIRECTORY, **NO_PLACE}),
        _line(
            directory.KIND,
            {**DIRECTORY, "Type de client": "Particulier", "Nom du client": "Sacha Exemple"},
        ),
    ]
    with django_assert_num_queries(2):
        found = directory.KIND.look_up(lines)
    assert found == [PRESENT, NEW, PRESENT, Problem("Nom du client", directory.NAMESAKES)]
    assert agency.pk


@pytest.mark.django_db
def test_directory_creates_only_what_is_missing_and_changes_nothing(direction):
    kept = services.find_or_create_building(
        street="Rue des Essais", number="12", postal_code="1200", city="Genève", actor=direction
    )[0]
    owner, _ = services.find_or_create_requester(
        kind="proprietaire", name="Noé Rivière", actor=direction
    )
    rows = [
        DIRECTORY,
        {**DIRECTORY, "Rue": "Chemin des Essais", "Numéro": "3"},
        {**DIRECTORY, "Type de client": "Propriétaire", "Nom du client": "Noé Rivière", **NO_PLACE},
    ]
    for cells in rows:
        directory.KIND.create(_line(directory.KIND, cells).values, actor=direction)
    agency = Requester.objects.get(kind="regie")
    assert (agency.phone, agency.email) == ("022 000 00 01", "contact@example.com")
    kept.refresh_from_db()
    owner.refresh_from_db()
    assert kept.managing_agency is None and (owner.phone, owner.email) == ("", "")
    made = Building.objects.get(street="Chemin des Essais")
    assert made.managing_agency == agency
    assert Requester.objects.count() == 2 and Building.objects.count() == 2


WORKSITE = {
    "Nom du chantier": "Villa Exemple",
    "Type de client": "Particulier",
    "Nom du client": "Camille Exemple",
    "Rue": "Chemin des Essais",
    "Numéro": "5",
    "NPA": "1200",
    "Localité": "Genève",
    "Référence du devis": "D-2026-001",
    "Montant du devis": "48'500.50",
    "Budget d'heures": "120",
    "Responsable": "Sacha Exemple",
}


def test_a_worksite_line_is_read():
    line = _line(worksites.KIND, WORKSITE)
    assert line.problems == []
    assert (line.values["quote_amount"], line.values["hours_budget"]) == (Decimal("48500.50"), 120)
    no_quote = {"Référence du devis": "", "Montant du devis": "", "Budget d'heures": ""}
    assert _line(worksites.KIND, {**WORKSITE, **no_quote, "Responsable": ""}).problems == []


@pytest.mark.parametrize(
    "title", ["Nom du chantier", "Type de client", "Nom du client", "Rue", "NPA", "Localité"]
)
def test_each_required_worksite_column(title):
    assert _reasons(_line(worksites.KIND, {**WORKSITE, title: ""})) == {(title, REQUIRED)}


@pytest.mark.parametrize(
    ("title", "limit"),
    [
        ("Nom du chantier", 120),
        ("Nom du client", 200),
        ("Rue", 200),
        ("Numéro", 20),
        ("Localité", 100),
        ("Référence du devis", 50),
    ],
)
def test_each_worksite_length(title, limit):
    assert _line(worksites.KIND, {**WORKSITE, title: "x" * limit}).problems == []
    too_much = _line(worksites.KIND, {**WORKSITE, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


def test_worksite_refusals_say_why():
    line = _line(worksites.KIND, {**WORKSITE, "Montant du devis": "-5", "Budget d'heures": "4,5"})
    assert _reasons(line) == {
        ("Montant du devis", "Le montant ne peut pas être négatif."),
        ("Budget d'heures", "Écrivez un nombre entier, par exemple 40."),
    }
    hours = _line(worksites.KIND, {**WORKSITE, "Budget d'heures": "100000"})
    assert _reasons(hours) == {("Budget d'heures", worksites.TOO_MANY_HOURS)}


def _account(make_user, username, first, last):
    return make_user(username, first_name=first, last_name=last)


@pytest.mark.django_db
def test_worksites_already_present_and_unknown_names(
    direction, make_user, django_assert_num_queries
):
    client, _ = services.find_or_create_requester(
        kind="particulier", name="Camille Exemple", actor=direction
    )
    _account(make_user, "sacha", "Sacha", "Exemple")
    for username in ("noe1", "noe2"):
        _account(make_user, username, "Noé", "Rivière")
    building, _ = services.find_or_create_building(
        street="Chemin des Essais", number="5", postal_code="1200", city="Genève", actor=direction
    )
    for name, reference in (("Maison Exemple", ""), ("Garage Exemple", "D-2026-001")):
        sites.create_worksite(
            actor=direction,
            name=name,
            requester=client,
            building=building,
            quote_reference=reference,
        )
    lines = [
        _line(worksites.KIND, {**WORKSITE, "Référence du devis": "d-2026-001"}),
        _line(
            worksites.KIND,
            {**WORKSITE, "Référence du devis": "", "Nom du chantier": "maison  exemple"},
        ),
        _line(worksites.KIND, {**WORKSITE, "Référence du devis": "D-2026-002"}),
        _line(
            worksites.KIND, {**WORKSITE, "Référence du devis": "D-3", "Nom du client": "Inconnu"}
        ),
        _line(worksites.KIND, {**WORKSITE, "Référence du devis": "D-4", "Responsable": "Personne"}),
        _line(
            worksites.KIND, {**WORKSITE, "Référence du devis": "D-5", "Responsable": "noe riviere"}
        ),
    ]
    with django_assert_num_queries(3):
        found = worksites.KIND.look_up(lines)
    assert found == [
        PRESENT,
        PRESENT,
        NEW,
        Problem("Nom du client", worksites.UNKNOWN_CLIENT),
        Problem("Responsable", worksites.UNKNOWN_MANAGER),
        Problem("Responsable", worksites.AMBIGUOUS_MANAGER),
    ]


@pytest.mark.django_db
def test_worksites_are_created_in_preparation(direction, make_user):
    client, _ = services.find_or_create_requester(
        kind="particulier", name="Camille Exemple", actor=direction
    )
    sacha = _account(make_user, "sacha", "Sacha", "Exemple")
    worksites.KIND.create(_line(worksites.KIND, WORKSITE).values, actor=direction)
    made = Worksite.objects.get(name="Villa Exemple")
    assert (made.requester, made.manager, made.building.street) == (
        client,
        sacha,
        "Chemin des Essais",
    )
    assert (made.quote_reference, made.quote_amount, made.hours_budget) == (
        "D-2026-001",
        Decimal("48500.50"),
        120,
    )
    assert made.number and not made.team.exists()
    stranger = {**WORKSITE, "Nom du client": "Inconnu", "Référence du devis": "D-9"}
    with pytest.raises(ValidationError) as refused:
        worksites.KIND.create(_line(worksites.KIND, stranger).values, actor=direction)
    assert worksites.KIND.problems(refused.value) == [
        Problem("Nom du client", worksites.UNKNOWN_CLIENT)
    ]


def test_the_worksite_preview_says_a_hand_made_worksite_waits_for_the_import():
    assert worksites.KIND.announce([_line(worksites.KIND, WORKSITE)]) == [worksites.WAIT]
    assert worksites.KIND.announce([]) == []
