"""Sorte « Chantiers » (US6, T035, D-344 ; data-model.md « Chantiers »).

Client déjà dans le répertoire (sinon : l'importer d'abord) ; immeuble repris ou créé ; chantier
présent par la référence du devis si elle est donnée, sinon par le nom normalisé dans le même
immeuble ; responsable : un compte actif, nommé sans majuscules ni accents (« prénom nom »,
« nom prénom » ou identifiant). Créé « En préparation », sans étape ni équipe, par
``create_worksite`` ; le bureau ajoute ensuite les étapes.
"""

from collections import defaultdict
from collections.abc import Sequence

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Count, Q

from apps.core.templatetags.texts import chf
from apps.directory import normalize
from apps.directory import services as directory_services
from apps.directory.models import Requester, RequesterKind
from apps.worksites import services as sites
from apps.worksites.models import MAX_HOURS_BUDGET, MAX_NAME, MAX_REFERENCE, Worksite

from . import values
from .base import NEW, PRESENT, Column, Line, Problem, address_text, same
from .directory import NAMESAKES, WithClient, address_columns, client_columns, place

UNKNOWN_CLIENT = "Client inconnu : importez d'abord le répertoire."
UNKNOWN_MANAGER = "Aucun compte actif ne porte ce nom."
AMBIGUOUS_MANAGER = "Plusieurs comptes actifs portent ce nom : écrivez l'identifiant du compte."
TOO_MANY_HOURS = f"{MAX_HOURS_BUDGET} heures au plus."
# Plan 021, revue technique (pannes réalistes) : l'import numérote sous le verrou du compteur.
WAIT = (
    "Pendant l'import, un chantier créé à la main attend la fin de l'import : les numéros "
    "des chantiers se suivent sans trou."
)


def people() -> dict[str, set[int]]:
    """Comptes actifs par nom comparé sans majuscules ni accents."""
    found = defaultdict(set)
    accounts = get_user_model().objects.filter(is_active=True)
    for pk, first, last, username in accounts.values_list(
        "pk", "first_name", "last_name", "username"
    ):
        for text in (f"{first} {last}", f"{last} {first}", username):
            if values.heading(text):
                found[values.heading(text)].add(pk)
    return found


def _manager_problem(row: dict, accounts: dict[str, set[int]]) -> str:
    if not row["manager_name"]:
        return ""
    found = accounts.get(values.heading(row["manager_name"]), set())
    if not found:
        return UNKNOWN_MANAGER
    return AMBIGUOUS_MANAGER if len(found) > 1 else ""


def _client_problem(count: int) -> str:
    return UNKNOWN_CLIENT if count == 0 else NAMESAKES if count > 1 else ""


def client_name(row: dict) -> str:
    """Le client de la ligne tel que le répertoire l'écrit."""
    found = Requester.objects.filter(kind=row["kind"], name_key=normalize.name_key(row["client"]))
    return found.values_list("name", flat=True).first() or row["client"]


class Worksites(WithClient):
    slug = "chantiers"
    title = "Chantiers"
    one, many = "chantier", "chantiers"
    named = "Nom du chantier"
    columns = (
        Column(
            "Nom du chantier",
            "name",
            required=True,
            limit=MAX_NAME,
            example="Villa Exemple",
            names=("Chantier", "Objet", "Projet"),
        ),
        *client_columns("client", example=("Particulier", "Camille Exemple")),
        *address_columns(required=True, example=("Chemin des Essais", "5", "1200", "Genève")),
        Column(
            "Référence du devis",
            "quote_reference",
            limit=MAX_REFERENCE,
            example="D-001",
            names=("N° de devis", "N° du devis", "Devis n°", "Référence"),
        ),
        Column(
            "Montant du devis",
            "quote_amount",
            read=values.amount,
            example="48'500.50",
            names=("Montant",),
        ),
        Column(
            "Budget d'heures",
            "hours_budget",
            read=values.whole,
            example="120",
            names=("Heures prévues", "Heures"),
        ),
        Column(
            "Responsable",
            "manager_name",
            limit=150,
            example="Sacha Exemple",
            names=("Responsable du chantier", "Chef de chantier"),
        ),
    )
    notes = (
        "Le client doit être dans le répertoire : importez d'abord le répertoire.",
        "Un chantier déjà présent (même référence du devis, sinon même nom au même immeuble) "
        "est laissé de côté.",
        "Le chantier est créé « En préparation », sans étape ni équipe.",
    )
    shown = (
        *("Chantier", "Client", "Adresse", "Devis", "Montant du devis", "Budget d'heures"),
        "Responsable",
    )
    created_link = "Voir les chantiers créés"
    list_route = "worksites:list"
    list_filters = "?etat=preparation"

    def rules(self, line: Line) -> None:
        budget = line.values.get("hours_budget")
        if budget and budget > MAX_HOURS_BUDGET:
            line.refuse("Budget d'heures", TOO_MANY_HOURS)

    def key(self, row: dict) -> tuple:
        if row["quote_reference"]:
            return ("devis", same(row["quote_reference"]))
        return ("nom", place(row), normalize.name_key(row["name"]))

    def look_up(self, lines: list[Line]) -> list:
        names = {normalize.name_key(line.values["client"]) for line in lines}
        clients = defaultdict(int)
        for kind, key in Requester.objects.filter(name_key__in=names).values_list(
            "kind", "name_key"
        ):
            clients[(kind, key)] += 1
        accounts = people()
        known = set()
        for reference, name, building in Worksite.objects.values_list(
            "quote_reference", "name", "building__normalized_key"
        ):
            known.add(("nom", building, normalize.name_key(name)))
            if reference:
                known.add(("devis", same(reference)))
        found = []
        for line in lines:
            row = line.values
            client = _client_problem(clients[(row["kind"], normalize.name_key(row["client"]))])
            manager = _manager_problem(row, accounts)
            if self.key(row) in known:
                found.append(PRESENT)
            elif client:
                found.append(Problem("Nom du client", client))
            elif manager:
                found.append(Problem("Responsable", manager))
            else:
                found.append(NEW)
        return found

    def announce(self, lines: list[Line], present: Sequence[Line] = ()) -> list[str]:
        return [WAIT] if lines else []

    def show(self, line: Line) -> tuple[str, ...]:
        row, manager = line.values, ""
        if row["manager_name"]:
            (pk,) = people()[values.heading(row["manager_name"])]
            manager = get_user_model().objects.get(pk=pk).display_name
        hours = f"{row['hours_budget']} h" if row["hours_budget"] else ""
        quote = (row["quote_reference"], chf(row["quote_amount"]))
        return row["name"], client_name(row), address_text(row), *quote, hours, manager

    def create(self, row: dict, *, actor) -> None:
        matches = list(
            Requester.objects.filter(kind=row["kind"], name_key=normalize.name_key(row["client"]))[
                :2
            ]
        )
        if _client_problem(len(matches)):
            raise ValidationError({"client": _client_problem(len(matches))})
        accounts = people()
        if _manager_problem(row, accounts):
            raise ValidationError({"manager_name": _manager_problem(row, accounts)})
        manager = None
        if row["manager_name"]:
            (pk,) = accounts[values.heading(row["manager_name"])]
            manager = get_user_model().objects.get(pk=pk)
        client = matches[0]
        building, _ = directory_services.find_or_create_building(
            street=row["street"],
            number=row["number"],
            postal_code=row["postal_code"],
            city=row["city"],
            actor=actor,
            managing_agency=client if client.kind == RequesterKind.REGIE else None,
        )
        sites.create_worksite(
            actor=actor,
            name=row["name"],
            requester=client,
            building=building,
            quote_reference=row["quote_reference"],
            quote_amount=row["quote_amount"],
            hours_budget=row["hours_budget"],
            manager=manager,
        )


KIND = Worksites()


def waiting() -> int:
    """Chantiers sans étape active, hors annulés : dans aucun planning tant que le bureau ne leur
    en ajoute pas (cahier de recette V13) ; dit après un import de chantiers."""
    active = Q(steps__removed_at__isnull=True)
    return (
        Worksite.objects.filter(cancelled_at__isnull=True)
        .annotate(active_steps=Count("steps", filter=active))
        .filter(active_steps=0)
        .count()
    )


def waiting_text(count: int) -> str:
    if count == 1:
        return "1 chantier attend ses étapes : sans étape ni équipe, il n'est dans aucun planning."
    return (
        f"{count} chantiers attendent leurs étapes : sans étape ni équipe, "
        "ils ne sont dans aucun planning."
    )
