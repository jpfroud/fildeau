"""Tableau « Sans bon reçu » (US2, FR-005, data-model.md « Tableau Sans bon reçu »).

Les interventions que le bureau voit, sauf les annulées, sans aucune pièce jointe « Bon de
travail » gardée : une référence du bon écrite sans fichier joint ne suffit pas. Ni les entretiens,
qui n'ont jamais de bon, ni les commandes arrivées par un e-mail sans pièce jointe (D-778).
« Reçue depuis » : jours depuis la réception de la demande, comptés en heure suisse. Les
colonnes de son tableau Excel (rang 8, D-470) : date d'intervention (celle de « Suivi »),
travail, numéro de facture ; à l'écran, « Intervention » ne montre que le rendez-vous (D-586).
Par défaut, ni les particuliers, qui n'envoient jamais de bon, ni les interventions closes
(facturées, non facturables) : deux filtres les font revoir (D-471). Requêtes en nombre fixe :
les interventions, puis leurs intervenants en une lecture des affectations.
"""

from datetime import date

from django.db.models import Exists, OuterRef, Prefetch
from django.urls import reverse
from django.utils import timezone

from apps.directory.models import RequesterKind
from apps.interventions import extensions, planning, tracking
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import (
    OFFICE_STATES,
    Assignment,
    Attachment,
    AttachmentKind,
    Status,
)
from apps.interventions.templatetags.intervention_ui import TONES

from ..columns import Column, Link, Pill, Table
from ..forms import FilterForm, choice
from . import intervention_place

NOUN = ("intervention", "interventions")
TABLE = Table(
    slug="sans-bon",
    title="Sans bon reçu",
    columns=(
        Column("number", "Numéro", "link", nowrap=True),
        # D-586 : le jour de l'intervention et le temps depuis la demande, dits comme tels ;
        # l'export garde « Date » et sa valeur, la date de « Suivi » (D-470).
        Column("date", "Intervention", "date", export_label="Date", export_key="tracked"),
        Column("since", "Reçue depuis", "days", card_label="Demande reçue depuis"),
        Column("client", "Demandeur"),  # F12 : le mot des pages des interventions
        Column("place", "Lieu", wide=True),
        Column("work", "Travail"),
        Column("state", "État"),  # décision 27 (R-136) : « État », comme les autres listes
        Column("workers", "Intervenants"),
        Column("invoice", "N° de facture"),
    ),
    sort="since",
    order="desc",
    # Cahier de recette : rien ne dit « tout a son bon » quand il n'y a rien.
    empty="Aucune intervention sans bon de travail pour ces filtres.",
    nothing="Aucune intervention pour l'instant.",
    start=("interventions:create", "Nouvelle intervention"),
)
# R-89 : « Sans bon depuis : N'importe quand », pas « Toutes ».
SINCE = [("", "N'importe quand"), *((str(days), f"Plus de {days} jours") for days in (7, 14, 30))]
# Jamais les annulées (FR-005) : leur état n'est pas un choix du filtre. Par défaut, « À
# traiter » comme « Suivi » : sans les closes (D-471) ; « Toutes » les reprend.
CLOSED = (Status.FACTUREE, Status.NON_FACTURABLE)
ALL = "toutes"
STATES = [
    ("", "À traiter"),
    (ALL, "Toutes"),
    *(choice for choice in OFFICE_STATES if choice[0] != Status.ANNULEE),
]
# Un particulier n'envoie jamais de bon (D-471) : hors du tableau, sauf si on le demande.
PRIVATE, EVERYONE = "particuliers", "tous"
CLIENTS = [("", "Sans les particuliers"), (PRIVATE, "Particuliers seulement"), (EVERYONE, "Tous")]


class Filters(FilterForm):
    search_help = "Numéro, adresse, demandeur, objet ou référence du bon."
    depuis = choice("Sans bon depuis", SINCE)
    etat = choice("État", STATES)
    clients = choice("Clients", CLIENTS)


def rows(user, filters: dict, today: date) -> list[dict]:
    """Interventions sans bon de travail gardé que ce compte du bureau voit."""
    kept_orders = Attachment.objects.filter(
        intervention=OuterRef("pk"), kind=AttachmentKind.BON, removed_at__isnull=True
    )
    queryset = (
        extensions.expecting_order(interventions_visible_to(user))
        .exclude(status=Status.ANNULEE)
        .filter(~Exists(kept_orders))
        .annotate(intervention_date=tracking.INTERVENTION_DATE)
        .select_related("requester", "location__building")
        .prefetch_related(
            Prefetch("assignments", queryset=Assignment.objects.select_related("worker"))
        )
    )
    if not filters["etat"]:
        queryset = queryset.exclude(status__in=CLOSED)
    elif filters["etat"] != ALL:
        queryset = queryset.filter(status=filters["etat"])
    if not filters["clients"]:
        queryset = queryset.exclude(requester__kind=RequesterKind.PARTICULIER)
    elif filters["clients"] == PRIVATE:
        queryset = queryset.filter(requester__kind=RequesterKind.PARTICULIER)
    queryset, _text = tracking.searched(queryset, {"q": filters["q"]})
    minimum = int(filters["depuis"]) if filters["depuis"] else None
    lines = []
    for intervention in queryset:
        since = (today - timezone.localdate(intervention.created_at)).days
        if minimum is not None and since <= minimum:
            continue
        workers = sorted(
            (assignment.worker for assignment in intervention.assignments.all()),
            key=planning.name_order,
        )
        lines.append(
            {
                "number": Link(
                    intervention.number,
                    reverse("interventions:detail", args=[intervention.number]),
                ),
                "date": intervention.appointment_start_date,  # D-586 : « — » sans rendez-vous
                "tracked": intervention.intervention_date,  # export : sinon la réception
                "since": since,
                "client": intervention.requester.name,
                "place": intervention_place(intervention.location),
                "work": intervention.title,
                "state": Pill(
                    intervention.office_label,
                    TONES.get(intervention.status, "").removeprefix("status--"),
                ),
                "workers": ", ".join(worker.display_name for worker in workers),
                "invoice": intervention.invoice_ref,
            }
        )
    return lines


def anything(user, today: date) -> bool:
    """Une intervention non annulée que ce compte voit, quels que soient les filtres."""
    return interventions_visible_to(user).exclude(status=Status.ANNULEE).exists()
