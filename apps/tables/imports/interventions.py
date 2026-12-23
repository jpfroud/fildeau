"""Sorte « Interventions sans bon » (lot L7, rang 7, FR-030 ; data-model.md « Interventions sans
bon » ; D-472 à D-479).

Une intervention déjà faite, tenue dans un tableur. Client déjà dans le répertoire (sinon :
l'importer d'abord) ; immeuble repris ou créé ; lieu : l'étage et le logement de la ligne, sinon
l'adresse seule (D-475, D-737) ; l'occupant de la ligne est le contact sur place (D-823). Déjà
présente : même client, même immeuble, même date d'intervention (date de « Suivi » : premier jour
du rendez-vous, sinon jour de réception) et même travail comparé sans majuscules, accents ni
espaces en trop (D-473) ; deux logements connus et différents : deux interventions. Créée close
par ``create_closed_intervention`` : « Terminée » sans numéro de facture, « Facturée » avec
(D-476, D-478).
"""

from collections import defaultdict
from collections.abc import Sequence

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.directory import normalize
from apps.directory import services as directory_services
from apps.directory.models import UNSPECIFIED, Location, LocationKind, Requester, RequesterKind
from apps.interventions.models import Intervention, Status
from apps.interventions.services import create_closed_intervention
from apps.interventions.text import clean_reference

from . import values
from .base import NEW, PRESENT, Column, Line, Problem, address_text, line_numbers
from .directory import NAMESAKES, WithClient, address_columns, client_columns, place
from .worksites import UNKNOWN_CLIENT, client_name

MAX_WORK = 5000  # comme la description d'une demande saisie (apps/interventions/forms.py)
SHOWN_WORK = 100  # le début du travail, à l'aperçu
FIRST_YEAR = 2000
DAY_TITLE = "Date d'intervention"
FUTURE = "La date d'intervention ne peut pas être à venir."
TOO_OLD = f"La date d'intervention doit être en {FIRST_YEAR} ou après."
# Aperçu (D-479) : annoncé sans refuser ; rien n'est gardé sur la sorte d'une étape à l'autre.
ALIKE_ONE = (
    "La ligne {lines} ressemble à une intervention déjà dans Fildeau (même client, même adresse "
    "et même jour, ou même numéro de facture) : vérifiez qu'elle n'y est pas déjà."
)
ALIKE = (
    "Les lignes {lines} ressemblent à des interventions déjà dans Fildeau (même client, même "
    "adresse et même jour, ou même numéro de facture) : vérifiez qu'elles n'y sont pas déjà."
)
TO_INVOICE_ONE = "1 intervention sans numéro de facture entrera dans « À facturer »."
TO_INVOICE = "{count} interventions sans numéro de facture entreront dans « À facturer »."
WAIT = (
    "Pendant l'import, une intervention créée à la main attend la fin de l'import : les numéros "
    "de l'année se suivent sans trou."
)


def invoice_reference(value) -> str:
    """N° de facture facultatif, par la règle de la saisie au bureau (D-045, D-478)."""
    cleaned = values.text(value)
    return clean_reference(cleaned) if cleaned else ""


def work_key(text: str) -> str:
    """Le travail comparé sans majuscules, accents ni espaces en trop (D-473)."""
    return values.heading(text)


def flat(floor: str, designation: str) -> tuple[str, str]:
    """Le logement comparé comme au répertoire ; ``ADDRESS_ONLY`` pour l'adresse seule."""
    return normalize.floor_key(floor), normalize.designation_key(designation)


ADDRESS_ONLY = flat("", "")


def flat_label(row: dict) -> str:
    """« App. 21, étage 2 », comme partout ; « » pour l'adresse seule."""
    if flat(row["floor"], row["designation"]) == ADDRESS_ONLY:
        return ""
    return Location(floor=row["floor"], designation=row["designation"]).place


def _client_problem(count: int) -> str:
    return UNKNOWN_CLIENT if count == 0 else NAMESAKES if count > 1 else ""


class Interventions(WithClient):
    slug = "interventions"
    title = "Interventions sans bon"
    one, many = "intervention", "interventions"
    feminine = True
    # Mesure du 22.12.2026 (revue de t1) : environ 11 s pour 1 000 lignes à la vérification, autant
    # à l'import, chacune une requête ; 2 000 lignes restent loin des 60 s du serveur (D-646).
    max_rows = 2_000
    columns = (
        *client_columns("client", example=("Régie", "Régie Exemple SA")),
        *address_columns(required=True, example=("Chemin des Essais", "5", "1200", "Genève")),
        Column("Étage", "floor", limit=50, example="2", names=("Niveau",), added=True),
        Column(
            "Logement",
            "designation",
            limit=100,
            example="App. 21",
            names=("Appartement", "N° ou nom du logement", "N° de logement", "N° d'appartement"),
            added=True,
        ),
        Column(
            "Occupant",
            "occupant",
            limit=200,
            example="Mme Exemple",
            names=("Locataire", "Nom de l'occupant", "Nom du locataire"),
            added=True,
        ),
        Column(
            "Travail",
            "description",
            required=True,
            read=values.lines,
            limit=MAX_WORK,
            example="Remplacement du mitigeur de la cuisine.",
            names=("Travaux", "Description", "Travail effectué", "Travaux effectués"),
        ),
        # Date passée écrite en texte (FR-019) : le tableur ne la change pas en date américaine.
        Column(
            DAY_TITLE,
            "day",
            required=True,
            read=values.day,
            example="05.12.2026",
            names=("Date", "Date de l'intervention"),
        ),
        Column(
            "N° de facture",
            "invoice_ref",
            read=invoice_reference,
            example="F-2026-001",
            names=("Facture", "Facture n°", "Numéro de facture"),
        ),
    )
    notes = (
        "N'importez que les interventions qui ne sont pas encore dans Fildeau.",
        "Le client doit être dans le répertoire : importez d'abord le répertoire.",
        "Une intervention déjà présente (même client, même adresse, même date et même travail) "
        "est laissée de côté.",
        "Étage, logement et occupant sont facultatifs. L'occupant devient le contact sur place de "
        "l'intervention.",
        "Avec un numéro de facture, l'intervention est « Facturée » ; sans, elle est "
        "« Terminée » et entre dans « À facturer ».",
        f"Au plus {max_rows:_} lignes par fichier : partagez un fichier plus long, puis importez "
        "les parties l'une après l'autre.".replace("_", "\u202f"),
    )
    shown = ("Client", "Adresse", "Occupant", "Travail", "Date", "N° de facture", "État")
    created_link = "Voir les interventions créées"
    list_route = "tables:no_order"
    # Sans ces filtres, « Sans bon reçu » cache les closes et les particuliers (D-471).
    list_filters = "?etat=toutes&clients=tous"

    def rules(self, line: Line) -> None:
        day = line.values.get("day")
        if day is None:
            return
        if day > timezone.localdate():  # jour suisse (D-474)
            line.refuse(DAY_TITLE, FUTURE)
        elif day.year < FIRST_YEAR:
            line.refuse(DAY_TITLE, TOO_OLD)

    def key(self, row: dict) -> tuple:
        return (
            row["kind"],
            normalize.name_key(row["client"]),
            place(row),
            row["day"],
            work_key(row["description"]),
            flat(row["floor"], row["designation"]),
        )

    def look_up(self, lines: list[Line]) -> list:
        """Deux lectures pour tout le fichier (D-473) : les clients par leur nom, puis les
        interventions de ces clients à ces immeubles et à ces dates ; jamais une lecture par ligne
        ni de toutes les interventions. Sans logement d'un côté ou de l'autre, l'adresse suffit :
        une ligne déjà reprise sans son étage ne revient pas une deuxième fois avec (D-823)."""
        names = {normalize.name_key(line.values["client"]) for line in lines}
        clients = defaultdict(list)
        for pk, kind, key in Requester.objects.filter(name_key__in=names).values_list(
            "pk", "kind", "name_key"
        ):
            clients[(kind, key)].append(pk)
        alone = [pks[0] for pks in clients.values() if len(pks) == 1]
        days = {line.values["day"] for line in lines}
        known = defaultdict(set)  # les logements de chaque même travail
        rows = Intervention.objects.filter(
            Q(appointment_start_date__in=days)
            | Q(appointment_start_date__isnull=True, created_at__date__in=days),
            requester_id__in=alone,
            location__building__normalized_key__in={place(line.values) for line in lines},
        ).values_list(
            "requester__kind",
            "requester__name_key",
            "location__building__normalized_key",
            "appointment_start_date",
            "created_at",
            "description",
            "location__floor_key",
            "location__designation_key",
        )
        unspecified = ("", normalize.designation_key(UNSPECIFIED))
        for kind, key, building, start, created, description, *place_keys in rows:
            day = start or timezone.localdate(created)
            there = tuple(place_keys)
            known[(kind, key, building, day, work_key(description))].add(
                ADDRESS_ONLY if there == unspecified else there
            )
        found = []
        for line in lines:
            row = line.values
            count = len(clients[(row["kind"], normalize.name_key(row["client"]))])
            *work, wanted = self.key(row)
            there = known.get(tuple(work), set())
            if there and (wanted == ADDRESS_ONLY or there & {wanted, ADDRESS_ONLY}):
                found.append(PRESENT)
            elif _client_problem(count):
                found.append(Problem("Nom du client", _client_problem(count)))
            else:
                found.append(NEW)
        return found

    def announce(self, lines: list[Line], present: Sequence[Line] = ()) -> list[str]:
        """Ce que l'aperçu annonce sans refuser (D-479) : les lignes qui ressemblent à une
        intervention de Fildeau (une lecture), celles qui entreront dans « À facturer », l'attente
        des créations à la main avec des lignes de l'année en cours."""
        if not lines:
            return []
        said = []
        alike = self._alike(lines)
        if alike:
            said.append((ALIKE if alike[1:] else ALIKE_ONE).format(lines=line_numbers(alike)))
        open_lines = sum(1 for line in lines if not line.values["invoice_ref"])
        if open_lines:
            said.append(TO_INVOICE_ONE if open_lines == 1 else TO_INVOICE.format(count=open_lines))
        if any(line.values["day"].year == timezone.localdate().year for line in lines):
            said.append(WAIT)
        return said

    def _alike(self, lines: list[Line]) -> list[int]:
        """Numéros des lignes qui ressemblent à une intervention de Fildeau : même client, même
        immeuble et même jour de « Suivi », ou même numéro de facture sans majuscules."""
        days = {line.values["day"] for line in lines}
        references = {line.values["invoice_ref"].lower() for line in lines} - {""}
        same_day = Q(
            Q(appointment_start_date__in=days)
            | Q(appointment_start_date__isnull=True, created_at__date__in=days),
            requester__name_key__in={normalize.name_key(line.values["client"]) for line in lines},
            location__building__normalized_key__in={place(line.values) for line in lines},
        )
        rows = (
            Intervention.objects.annotate(reference=Lower("invoice_ref"))
            .filter(same_day | Q(reference__in=references))
            .values_list(
                "requester__kind",
                "requester__name_key",
                "location__building__normalized_key",
                "appointment_start_date",
                "created_at",
                "reference",
            )
        )
        visits, invoices = set(), set()
        for kind, key, building, start, created, reference in rows:
            visits.add((kind, key, building, start or timezone.localdate(created)))
            invoices.add(reference)
        return [
            line.number
            for line in lines
            if self.key(line.values)[:4] in visits
            or line.values["invoice_ref"].lower() in invoices - {""}
        ]

    def show(self, line: Line) -> tuple[str, ...]:
        row = line.values
        return (
            client_name(row),
            ", ".join(part for part in (address_text(row), flat_label(row)) if part),
            row["occupant"],
            values.cut(values.text(row["description"]), SHOWN_WORK),
            f"{row['day']:%d.%m.%Y}",
            row["invoice_ref"],
            (Status.FACTUREE if row["invoice_ref"] else Status.TERMINEE).label,
        )

    def create(self, row: dict, *, actor) -> None:
        matches = list(
            Requester.objects.filter(kind=row["kind"], name_key=normalize.name_key(row["client"]))[
                :2
            ]
        )
        if _client_problem(len(matches)):
            raise ValidationError({"client": _client_problem(len(matches))})
        client = matches[0]
        building, _ = directory_services.find_or_create_building(
            street=row["street"],
            number=row["number"],
            postal_code=row["postal_code"],
            city=row["city"],
            actor=actor,
            managing_agency=client if client.kind == RequesterKind.REGIE else None,
        )
        # Sans étage ni logement : l'adresse seule, un lieu par immeuble (D-737).
        location, _ = directory_services.find_or_create_location(
            building=building,
            kind=LocationKind.LOGEMENT,
            floor=row["floor"],
            designation=row["designation"],
            actor=actor,
        )
        create_closed_intervention(
            actor=actor,
            requester=client,
            location=location,
            description=row["description"],
            day=row["day"],
            invoice_ref=row["invoice_ref"],
            occupant=row["occupant"],
        )


KIND = Interventions()
