"""Sortes d'import (US6, T035, D-343, D-344 ; data-model.md « Import ») : chaque colonne
obligatoire, chaque longueur, chaque refus avec sa raison en français, l'existence lue par lots
et la création par les fonctions des apps."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import Building, Location, Occupancy, Requester
from apps.interventions.appointments import AppointmentSlot
from apps.interventions.models import Intervention, Status
from apps.stock import services as stock
from apps.stock.models import Article, Family, Kind, Movement
from apps.tables.imports import articles, directory, interventions, worksites
from apps.tables.imports.base import NEW, PRESENT, REQUIRED, Line, Problem, too_long
from apps.worksites import services as sites
from apps.worksites.models import Worksite
from tests import factories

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
def test_what_is_counted_is_imported_in_whole_numbers():
    """R51-6, D-690 : comme à l'écran, « 2,5 pièces » se corrige dans le fichier, avec sa raison."""
    line = _line(articles.KIND, {**ARTICLE, "Stock de départ": "2,5", "Seuil d'alerte": "0,5"})
    reason = "Les pièces se comptent en nombres entiers, par exemple 2."
    assert _reasons(line) == {("Stock de départ", reason), ("Seuil d'alerte", reason)}
    capital = {**ARTICLE, "Unité": "Boîte", "Stock de départ": "1,5"}
    assert _reasons(_line(articles.KIND, capital)) == {
        ("Stock de départ", "Les boîtes se comptent en nombres entiers, par exemple 2.")
    }
    metres = {**ARTICLE, "Unité": "m", "Stock de départ": "2,5", "Seuil d'alerte": "0,5"}
    assert _line(articles.KIND, metres).problems == []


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
        ("NPA", directory.BAD_POSTAL),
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


INTERVENTION = {
    "Type de client": "Régie",
    "Nom du client": "Régie Exemple SA",
    "Rue": "Chemin des Essais",
    "Numéro": "5",
    "NPA": "1200",
    "Localité": "Genève",
    "Travail": "Remplacement du mitigeur de la cuisine.",
    "Date d'intervention": "04.03.2025",
    "N° de facture": "F-2025-014",
}
DAY = date(2025, 3, 4)


def test_an_intervention_line_is_read():
    line = _line(interventions.KIND, INTERVENTION)
    assert line.problems == []
    assert (line.values["day"], line.values["invoice_ref"]) == (DAY, "F-2025-014")
    bare = {"Numéro": "", "N° de facture": " ", "Date d'intervention": "2025-03-04"}
    line = _line(interventions.KIND, {**INTERVENTION, **bare})
    assert (line.problems, line.values["day"], line.values["invoice_ref"]) == ([], DAY, "")
    # Le travail garde ses lignes, comme à la saisie ; espaces en trop retirés de chacune.
    written = {"Travail": "  Mitigeur   changé.\n Joint refait.  "}
    line = _line(interventions.KIND, {**INTERVENTION, **written})
    assert line.values["description"] == "Mitigeur changé.\nJoint refait."


@pytest.mark.parametrize(
    "title",
    ["Type de client", "Nom du client", "Rue", "NPA", "Localité", "Travail", "Date d'intervention"],
)
def test_each_required_intervention_column(title):
    assert _reasons(_line(interventions.KIND, {**INTERVENTION, title: " "})) == {(title, REQUIRED)}


@pytest.mark.parametrize(
    ("title", "limit"),
    [("Nom du client", 200), ("Rue", 200), ("Numéro", 20), ("Localité", 100), ("Travail", 5000)],
)
def test_each_intervention_length(title, limit):
    assert _line(interventions.KIND, {**INTERVENTION, title: "x" * limit}).problems == []
    too_much = _line(interventions.KIND, {**INTERVENTION, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


@pytest.mark.parametrize(
    ("reference", "reason"),
    [
        (
            "=1+1",
            "Référence : lettres, chiffres, espaces et - / . _ #, en commençant par une "
            "lettre ou un chiffre.",
        ),
        (
            "@total",
            "Référence : lettres, chiffres, espaces et - / . _ #, en commençant par une "
            "lettre ou un chiffre.",
        ),
        ("x" * 41, "La référence fait 40 caractères au plus."),
    ],
)
def test_the_invoice_number_follows_the_rule_of_the_office(reference, reason):
    """Même règle et mêmes messages que la saisie au bureau (D-045, D-478)."""
    line = _line(interventions.KIND, {**INTERVENTION, "N° de facture": reference})
    assert _reasons(line) == {("N° de facture", reason)}


def test_an_intervention_date_is_past_and_from_2000(monkeypatch):
    """D-474 : ni à venir (jour suisse), ni avant 2000. À 23 h 30 en temps universel, il est
    déjà 0 h 30 le lendemain à Genève : ce lendemain est aujourd'hui."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 22, 23, 30, tzinfo=UTC))
    for written in ("23.12.2026", "01.01.2000"):
        line = _line(interventions.KIND, {**INTERVENTION, "Date d'intervention": written})
        assert line.problems == []
    refused = {
        "24.12.2026": interventions.FUTURE,
        "31.12.1999": interventions.TOO_OLD,
        "05.12.1926": interventions.TOO_OLD,
        "31.02.2025": "Écrivez une date comme 05.12.2026.",
    }
    for written, reason in refused.items():
        line = _line(interventions.KIND, {**INTERVENTION, "Date d'intervention": written})
        assert _reasons(line) == {("Date d'intervention", reason)}


def test_the_same_intervention_twice_in_the_file_has_one_key():
    """Doublon dans le fichier : même client, adresse, date et travail, sans majuscules ni
    accents."""
    other = {
        "Nom du client": "RÉGIE exemple sa",
        "Rue": "chemin des essais",
        "Travail": "remplacement du  MITIGEUR de la cuisine.",
        "Date d'intervention": "2025-03-04",
        "N° de facture": "",
    }
    first = _line(interventions.KIND, INTERVENTION).values
    second = _line(interventions.KIND, {**INTERVENTION, **other}).values
    assert interventions.KIND.key(first) == interventions.KIND.key(second)
    later = _line(interventions.KIND, {**INTERVENTION, "Date d'intervention": "05.03.2025"})
    assert interventions.KIND.key(later.values) != interventions.KIND.key(first)


def _done(direction, client, building, *, day=None, received=None, work="Fuite réparée."):
    """Une intervention de Fildeau, au premier jour ``day`` ou reçue ``received`` (heure suisse)."""
    made = factories.intervention(
        direction,
        requester_=client,
        # Un logement par intervention : un lieu est unique dans son immeuble.
        location_=factories.location(building, designation=work[:100]),
        description=work,
    )
    if day:
        Intervention.objects.filter(pk=made.pk).update(
            appointment_start_date=day, appointment_end_date=day, appointment_slot="journee"
        )
    if received:
        Intervention.objects.filter(pk=made.pk).update(created_at=received)
    return made


@pytest.mark.django_db
def test_interventions_already_present_unknown_clients_and_namesakes(
    direction, django_assert_num_queries
):
    client = factories.requester(name="Régie Exemple SA")
    factories.requester(name="Régie Double SA")
    factories.requester(name="Régie Double SA")
    building = factories.building(
        street="Chemin des Essais", number="5", postal_code="1200", city="Genève"
    )
    _done(direction, client, building, day=DAY, work="Remplacement du mitigeur de la cuisine.")
    # Sans rendez-vous, la date de « Suivi » est le jour de réception, à Genève.
    _done(
        direction,
        client,
        building,
        received=datetime(2025, 3, 5, 23, 30, tzinfo=UTC),
        work="Détartrage du chauffe-eau",
    )
    lines = [
        _line(
            interventions.KIND,
            {
                **INTERVENTION,
                "Travail": "REMPLACEMENT du mitigeur de la cuisine.",
                "N° de facture": "",
            },
        ),
        _line(
            interventions.KIND,
            {
                **INTERVENTION,
                "Travail": "Détartrage du chauffe-eau",
                "Date d'intervention": "06.03.2025",
            },
        ),
        _line(interventions.KIND, {**INTERVENTION, "Date d'intervention": "05.03.2025"}),
        _line(interventions.KIND, {**INTERVENTION, "Travail": "Autre travail."}),
        _line(interventions.KIND, {**INTERVENTION, "Nom du client": "Inconnue SA"}),
        _line(interventions.KIND, {**INTERVENTION, "Nom du client": "Régie Double SA"}),
        _line(interventions.KIND, {**INTERVENTION, "Type de client": "Particulier"}),
    ]
    with django_assert_num_queries(2):
        found = interventions.KIND.look_up(lines)
    assert found == [
        PRESENT,
        PRESENT,
        NEW,
        NEW,
        Problem("Nom du client", worksites.UNKNOWN_CLIENT),
        Problem("Nom du client", directory.NAMESAKES),
        Problem("Nom du client", worksites.UNKNOWN_CLIENT),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("count", [3, 30])
def test_interventions_present_are_read_in_two_queries(direction, count, django_assert_num_queries):
    client = factories.requester(name="Régie Exemple SA")
    building = factories.building(
        street="Chemin des Essais", number="5", postal_code="1200", city="Genève"
    )
    for number in range(count):
        _done(direction, client, building, day=DAY, work=f"Travail {number}")
    lines = [
        _line(interventions.KIND, {**INTERVENTION, "Travail": f"Travail {number}"})
        for number in range(count)
    ]
    with django_assert_num_queries(2):
        assert interventions.KIND.look_up(lines) == [PRESENT] * count


@pytest.mark.django_db
def test_interventions_are_created_closed_at_an_unspecified_place(direction):
    client = factories.requester(name="Régie Exemple SA")
    kept = factories.building(
        street="Chemin des Essais", number="5", postal_code="1200", city="Genève"
    )
    interventions.KIND.create(_line(interventions.KIND, INTERVENTION).values, actor=direction)
    open_work = {"N° de facture": "", "Travail": "Joint du siphon refait."}
    interventions.KIND.create(
        _line(interventions.KIND, {**INTERVENTION, **open_work}).values, actor=direction
    )
    elsewhere = {"Rue": "Rue des Exemples", "Numéro": "", "Date d'intervention": "02.01.2026"}
    interventions.KIND.create(
        _line(interventions.KIND, {**INTERVENTION, **elsewhere}).values, actor=direction
    )
    invoiced, completed, new_place = Intervention.objects.order_by("pk")
    assert (invoiced.status, invoiced.invoice_ref) == (Status.FACTUREE, "F-2025-014")
    assert (completed.status, completed.invoice_ref) == (Status.TERMINEE, "")
    # D-478 : le travail en description, objet vide ; D-476 : numéro de l'année de la date.
    assert (invoiced.subject, invoiced.description) == ("", INTERVENTION["Travail"])
    assert [made.number for made in (invoiced, completed, new_place)] == [
        "2025-0001",
        "2025-0002",
        "2026-0001",
    ]
    assert timezone.localtime(invoiced.created_at).date() == DAY
    assert (invoiced.appointment_start_date, invoiced.appointment_end_date) == (DAY, DAY)
    assert invoiced.appointment_slot == AppointmentSlot.JOURNEE
    assert not invoiced.assignments.exists()
    # Immeuble repris, ou créé géré par la régie ; l'adresse seule, une fois par immeuble (D-737).
    assert invoiced.location == completed.location
    assert invoiced.location.building == kept
    assert new_place.location.building.managing_agency == client
    assert Location.objects.unspecified().count() == Location.objects.count() == 2
    assert (invoiced.location.place, str(invoiced.location)) == ("", str(kept))
    imported = AuditEntry.objects.filter(action="intervention.import")
    assert sorted(imported.values_list("object_id", flat=True)) == sorted(
        str(made.pk) for made in (invoiced, completed, new_place)
    )
    assert not AuditEntry.objects.filter(action__in=["intervention.create", "intervention.status"])


FLAT = {"Étage": "2e étage", "Logement": "App. 21", "Occupant": " Mme  Exemple "}


@pytest.mark.django_db
def test_the_flat_and_the_occupant_of_a_line(direction):
    """R56-14, D-823 : trois colonnes facultatives, le répertoire ne dit pas qui habite là."""
    factories.requester(name="Régie Exemple SA")
    create = interventions.KIND.create
    line = _line(interventions.KIND, {**INTERVENTION, **FLAT})
    shown = dict(zip(interventions.KIND.shown, interventions.KIND.show(line), strict=True))
    assert shown["Adresse"].endswith("Genève, App. 21, étage 2")
    assert shown["Occupant"] == "Mme Exemple"
    create(line.values, actor=direction)
    other = {"Étage": "", "Logement": "3", "Occupant": "MME EXEMPLE"}
    create(_line(interventions.KIND, {**INTERVENTION, **other}).values, actor=direction)
    create(_line(interventions.KIND, INTERVENTION).values, actor=direction)
    first, second, bare = Intervention.objects.order_by("pk")
    assert (first.location.place, second.location.place) == ("App. 21, étage 2", "Logement 3")
    assert (first.onsite_contact.name, first.onsite_contact_role) == ("Mme Exemple", "occupant")
    assert second.onsite_contact == first.onsite_contact  # connue dans l'immeuble
    assert (bare.location.place, bare.onsite_contact, bare.onsite_contact_role) == ("", None, "")
    assert not Occupancy.objects.exists()


@pytest.mark.parametrize(("title", "limit"), [("Étage", 50), ("Logement", 100), ("Occupant", 200)])
def test_each_optional_place_length(title, limit):
    assert _line(interventions.KIND, {**INTERVENTION, title: "x" * limit}).problems == []
    too_much = _line(interventions.KIND, {**INTERVENTION, title: "x" * (limit + 1)})
    assert _reasons(too_much) == {(title, too_long(limit))}


@pytest.mark.django_db
def test_the_same_work_in_two_flats_is_two_interventions(direction):
    """D-823 : deux logements différents ; sans logement d'un côté, l'adresse suffit."""
    factories.requester(name="Régie Exemple SA")
    kind = interventions.KIND

    def found(**place):
        return kind.look_up([_line(kind, {**INTERVENTION, **place})])

    kind.create(_line(kind, {**INTERVENTION, **FLAT}).values, actor=direction)
    assert found(Étage="2", Logement="21") == [PRESENT]
    assert found(Étage="3", Logement="31") == [NEW]
    assert found() == [PRESENT]
    kind.create(_line(kind, INTERVENTION).values, actor=direction)
    assert found(Étage="3", Logement="31") == [PRESENT]


@pytest.mark.django_db
def test_an_unknown_client_at_creation_is_a_line_error(direction):
    stranger = {**INTERVENTION, "Nom du client": "Inconnue SA"}
    with pytest.raises(ValidationError) as refused:
        interventions.KIND.create(_line(interventions.KIND, stranger).values, actor=direction)
    assert interventions.KIND.problems(refused.value) == [
        Problem("Nom du client", worksites.UNKNOWN_CLIENT)
    ]
    assert not Intervention.objects.exists()


def test_line_numbers_are_written_out_then_capped():
    assert interventions.line_numbers([4]) == "4"
    assert interventions.line_numbers([2, 5, 9]) == "2, 5 et 9"
    twenty = ", ".join(str(number) for number in range(2, 22))
    assert interventions.line_numbers(list(range(2, 23))) == f"{twenty} et 1 autre"
    assert interventions.line_numbers(list(range(2, 27))) == f"{twenty} et 5 autres"


@pytest.mark.django_db
def test_the_preview_announces_look_alikes_open_invoices_and_the_wait(
    direction, django_assert_num_queries, monkeypatch
):
    """D-479 : annoncé sans refuser, en une lecture ; rien n'est gardé sur la sorte."""
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 22, 9, 0, tzinfo=UTC))
    client = factories.requester(name="Régie Exemple SA")
    building = factories.building(
        street="Chemin des Essais", number="5", postal_code="1200", city="Genève"
    )
    _done(direction, client, building, day=DAY, work="Contrôle du chauffe-eau.")
    billed = _done(direction, client, factories.building(), day=date(2024, 6, 1), work="Fuite.")
    Intervention.objects.filter(pk=billed.pk).update(status="facturee", invoice_ref="F-2025-014")
    rows = [
        {"N° de facture": "F-2025-099"},  # même client, immeuble et jour, autre travail
        {"Date d'intervention": "10.03.2025", "N° de facture": "f-2025-014"},  # même facture
        {"Date d'intervention": "11.03.2025", "N° de facture": ""},
        {"Date d'intervention": "12.03.2025", "N° de facture": ""},
    ]
    lines = [
        _line(interventions.KIND, {**INTERVENTION, **row}, number=number)
        for number, row in enumerate(rows, 2)
    ]
    with django_assert_num_queries(1):
        said = interventions.KIND.announce(lines)
    assert said == [
        interventions.ALIKE.format(lines="2 et 3"),
        interventions.TO_INVOICE.format(count=2),
    ]
    this_year = _line(
        interventions.KIND,
        {**INTERVENTION, "Date d'intervention": "01.12.2026", "N° de facture": ""},
        number=6,
    )
    assert interventions.KIND.announce([lines[1], this_year]) == [
        interventions.ALIKE_ONE.format(lines="3"),
        interventions.TO_INVOICE_ONE,
        interventions.WAIT,
    ]
    assert interventions.KIND.announce([]) == []
    assert vars(interventions.KIND) == {}
