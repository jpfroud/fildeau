"""Contrôle et facturation par le bureau : statuts, référence bexio et motifs (US5, D-044 à D-046).

Chaque changement suit le même ordre, dans une transaction :

1. seul un compte du bureau (Bureau ou Direction) change ces statuts : le service lui-même
   refuse les autres, pas seulement l'écran ;
2. l'intervention est relue et verrouillée ; si sa version a changé depuis l'ouverture de
   l'écran, rien n'est enregistré (FR-047, D-048) ;
3. le changement doit partir d'un statut permis (liste fermée, D-044 et D-046) ;
4. le statut, la référence et le motif sont écrits et journalisés, avant et après (CA-6).

Rien n'est jamais supprimé (FR-045, B-77) : une intervention annulée garde son rendez-vous,
ses intervenants, ses heures, son matériel et ses pièces jointes.
"""

import re
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch

from apps.core.audit import record

from . import extensions, fieldwork, tracking
from .access import check_office, interventions_visible_to
from .appointments import Appointment
from .counted import Billable, billable
from .models import Intervention, Status, TimeEntry, duration_label
from .services import StaleVersionError

MAX_REFERENCE = 40
MAX_REASON = fieldwork.MAX_REASON
# Lettres et chiffres (accents compris), espaces et - / . _ # ; d'abord une lettre ou un chiffre :
# jamais = + - @ en tête, qu'un tableur lirait comme une formule (export de L5, D-045).
REFERENCE = re.compile(r"[^\W_][\w \-/.#]*")
REFERENCE_FORMAT = (
    "Référence : lettres, chiffres, espaces et - / . _ #, en commençant par une lettre ou un "
    "chiffre."
)
STALE_STATUS = (
    "Cette intervention a changé pendant que vous la regardiez : rien n'est enregistré. Voici "
    "son état actuel ; votre saisie est gardée. Vérifiez, puis renvoyez si elle est toujours juste."
)

INVOICE = "invoice"
CORRECT_REFERENCE = "correct_reference"
NOT_BILLABLE = "not_billable"
BACK_TO_COMPLETED = "back_to_completed"
COMPLETE = "complete"
REOPEN = "reopen"
CANCEL = "cancel"
REACTIVATE = "reactivate"

# Ce que l'action demande en plus : la référence de la facture ou un motif.
REFERENCE_NEEDED = "reference"
REASON_NEEDED = "reason"


@dataclass(frozen=True)
class Transition:
    """Action du bureau : depuis quels statuts, vers lequel, et ce qu'elle demande. ``title`` :
    le titre de sa partie de la page, qui ne redit pas le bouton (N-G15, A-F20, D-596)."""

    action: str
    label: str
    sources: tuple
    target: Status
    needs: str = ""
    help: str = ""
    title: str = ""


TRANSITIONS = {
    transition.action: transition
    for transition in (
        Transition(
            INVOICE,
            "Marquer « Facturée »",
            (Status.TERMINEE,),
            Status.FACTUREE,
            REFERENCE_NEEDED,
            "La facture est faite dans bexio : indiquez son numéro. L'intervention quitte "
            "« À facturer ».",
            title="Facture faite",
        ),
        Transition(
            CORRECT_REFERENCE,
            "Corriger la référence",
            (Status.FACTUREE,),
            Status.FACTUREE,
            REFERENCE_NEEDED,
            "Remplace la référence enregistrée ; le journal garde l'ancienne.",
            title="Autre référence de facture",
        ),
        Transition(
            NOT_BILLABLE,
            "Marquer « Non facturable »",
            (Status.TERMINEE,),
            Status.NON_FACTURABLE,
            REASON_NEEDED,
            "Rien à facturer (garantie, geste commercial…) : indiquez pourquoi. L'intervention "
            "quitte « À facturer ».",
            title="Rien à facturer",
        ),
        Transition(
            BACK_TO_COMPLETED,
            "Remettre à facturer",
            (Status.FACTUREE, Status.NON_FACTURABLE),
            Status.TERMINEE,
            help="Efface la référence ou le motif (le journal les garde) : l'intervention "
            "revient « Terminée », dans « À facturer ».",
            title="De nouveau à facturer",
        ),
        Transition(
            COMPLETE,
            "Marquer « Terminée »",
            (Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE),
            Status.TERMINEE,
            help="Le travail est fini, ou le reste n'est plus à faire : l'intervention va dans "
            "« À facturer ». Un chronomètre lancé s'arrête sur le téléphone de l'intervenant, "
            "sans enregistrer le temps compté.",
            title="Fin du travail",
        ),
        Transition(
            REOPEN,
            "Rouvrir",
            (Status.TERMINEE,),
            Status.EN_COURS,
            help="L'intervention repasse « En cours » et quitte « À facturer » : l'intervenant "
            "peut de nouveau saisir ses heures et le compte rendu.",
            title="Travail à reprendre",
        ),
        Transition(
            CANCEL,
            "Annuler l'intervention",
            (Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE),
            Status.ANNULEE,
            REASON_NEEDED,
            "Si l'intervention n'est plus à faire, indiquez pourquoi. Rien n'est supprimé ; "
            "l'intervenant ne la voit plus.",
            title="Plus à faire",
        ),
        Transition(
            REACTIVATE,
            "Réactiver",
            (Status.ANNULEE,),
            Status.A_PLANIFIER,
            help="L'intervention revient « À planifier », avec son rendez-vous et ses "
            "intervenants, à revoir dans « Planifier ».",
            title="De nouveau à faire",
        ),
    )
}


@dataclass(frozen=True)
class Outcome:
    """Changement fait (ou rien à changer) et autres interventions qui ont cette référence."""

    changed: bool = True
    duplicates: tuple = ()


def actions_for(status) -> list[Transition]:
    """Actions du bureau possibles depuis ce statut, dans l'ordre de la page."""
    return [transition for transition in TRANSITIONS.values() if status in transition.sources]


def clean_reference(text) -> str:
    """Référence de la facture bexio : espaces en trop retirés, casse gardée (D-045)."""
    reference = " ".join(str(text).split())
    if not reference:
        raise ValidationError("Indiquez la référence de la facture bexio.")
    if len(reference) > MAX_REFERENCE:
        raise ValidationError(f"La référence fait {MAX_REFERENCE} caractères au plus.")
    if not REFERENCE.fullmatch(reference):
        raise ValidationError(REFERENCE_FORMAT)
    return reference


def clean_reason(text) -> str:
    reason = fieldwork.clean_report(text)
    if not reason:
        raise ValidationError("Indiquez le motif.")
    if len(reason) > MAX_REASON:
        raise ValidationError(f"Le motif fait {MAX_REASON} caractères au plus.")
    return reason


def not_allowed_message(transition, intervention) -> str:
    return (
        f"« {transition.label} » n'est pas possible : l'intervention {intervention.number} est "
        f"« {intervention.get_status_display()} »."
    )


def lock(intervention, version) -> Intervention:
    """Intervention relue et verrouillée ; refusée si elle a changé depuis l'écran (D-048)."""
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if current.version != version:
        raise StaleVersionError(STALE_STATUS)
    return current


def _journal(current, actor, action, field, old, new) -> None:
    record(
        action,
        actor=actor,
        object_type="intervention",
        object_id=current.pk,
        field=field,
        old_value=old,
        new_value=new,
    )


def duplicates_of(reference, current) -> tuple:
    """Autres interventions qui portent cette référence, casse ignorée (D-045)."""
    return tuple(
        Intervention.objects.filter(invoice_ref__iexact=reference)
        .exclude(pk=current.pk)
        .order_by("number")
        .values_list("number", flat=True)
    )


@transaction.atomic
def apply(intervention, action, *, actor, version, reference="", reason="") -> Outcome:
    """Change le statut, la référence ou le motif d'une intervention (D-044 à D-046)."""
    check_office(actor)
    transition = TRANSITIONS.get(action)
    if transition is None:
        raise ValidationError("Cette action n'existe pas.")
    if transition.needs == REFERENCE_NEEDED:
        reference = clean_reference(reference)
    elif transition.needs == REASON_NEEDED:
        reason = clean_reason(reason)
    current = lock(intervention, version)
    if current.status not in transition.sources:
        raise ValidationError(not_allowed_message(transition, current))

    new_reference = reference if transition.target == Status.FACTUREE else ""
    new_reason = reason if transition.needs == REASON_NEEDED else ""
    before = (current.status, current.invoice_ref, current.closing_reason)
    if before == (transition.target, new_reference, new_reason):
        return Outcome(changed=False, duplicates=duplicates_of(new_reference, current))

    current.status = transition.target
    current.invoice_ref = new_reference
    current.closing_reason = new_reason
    current.version += 1
    current.save(update_fields=["status", "invoice_ref", "closing_reason", "version", "updated_at"])
    if before[0] != current.status:
        _journal(
            current,
            actor,
            "intervention.status",
            "status",
            Status(before[0]).label,
            Status(current.status).label,
        )
    if before[1] != current.invoice_ref:
        _journal(current, actor, "intervention.update", "invoice_ref", before[1], new_reference)
    if before[2] != current.closing_reason:
        _journal(current, actor, "intervention.update", "closing_reason", before[2], new_reason)
    if transition.action in (COMPLETE, CANCEL):
        fieldwork._clear_starts(current)
    if before[0] != current.status:
        # Notifications et urgences (spec 004, D-214) : annulée, rouverte, terminée.
        workers = frozenset(current.assignments.values_list("worker_id", flat=True))
        appointment = Appointment.of(current)
        extensions.planning_changed(
            current,
            extensions.PlanningSnapshot(before[0], appointment, workers),
            extensions.PlanningSnapshot(current.status, appointment, workers),
            actor,
        )
    duplicates = duplicates_of(new_reference, current) if new_reference else ()
    return Outcome(duplicates=duplicates)


# Lignes « À facturer » (lot F15, tâche T6 de la revue, R6) : la page et le tableau du même nom.


@dataclass(frozen=True)
class InvoiceRow:
    """Une intervention prête à facturer et ses heures (lot F6, FR-019, FR-020) : au bureau
    seulement, jamais au terrain."""

    intervention: Intervention
    total: str  # heures saisies gardées, « 2 h 30 » ; vide sans saisie
    hours: Billable  # heures facturables et dépassement


def ready_to_invoice(user):
    """Exactement les « Terminée » que ce compte du bureau voit : urgentes d'abord, puis les
    plus anciennes (D-049), avec leurs saisies d'heures gardées. Un technicien n'en lit aucune
    (AGENTS.md : jamais le statut « à facturer » au terrain), même hors de la page."""
    if not user.allows("office"):
        return Intervention.objects.none()
    kept_hours = TimeEntry.objects.filter(removed_at__isnull=True)
    return (
        interventions_visible_to(user)
        .filter(status=Status.TERMINEE)
        .annotate(intervention_date=tracking.INTERVENTION_DATE)
        .select_related("requester", "invoice_recipient", "location__building")
        .prefetch_related(Prefetch("time_entries", queryset=kept_hours, to_attr="kept_hours"))
        .order_by(tracking.URGENT_FIRST, "intervention_date", "created_at", "pk")
    )


def invoice_rows(interventions) -> list[InvoiceRow]:
    """Les lignes des interventions de ``ready_to_invoice`` (une page ou toutes), dans leur
    ordre, avec leurs heures saisies et facturables."""
    return [
        InvoiceRow(
            intervention,
            duration_label(sum(entry.minutes for entry in intervention.kept_hours))
            if intervention.kept_hours
            else "",
            billable(intervention.kept_hours, intervention.counted_minutes),
        )
        for intervention in interventions
    ]


# « Facturée » d'après bexio (spec 022, FR-030, FR-031 ; revue RV2) : la relecture de bexio est
# seule à l'appeler (frontière, tests/test_boundaries.py) ; la saisie à la main reste ``apply``.


@transaction.atomic
def invoice_by_system(intervention, reference) -> Outcome:
    """Passe une intervention « Terminée » à « Facturée » avec le numéro de la facture bexio.

    Mêmes règles que la saisie à la main (D-045) : seulement depuis « Terminée », référence
    nettoyée et vérifiée de la même façon, doublons rendus comme par ``apply`` ; journal
    « Système » (sans auteur). Une intervention qui n'est plus « Terminée » ne change pas, et
    une référence déjà saisie n'est jamais remplacée : ``changed`` est faux.
    """
    reference = clean_reference(reference)
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if current.status != Status.TERMINEE:
        return Outcome(changed=False, duplicates=())
    before = current.status
    current.status = Status.FACTUREE
    current.invoice_ref = reference
    current.version += 1
    current.save(update_fields=["status", "invoice_ref", "version", "updated_at"])
    _journal(current, None, "bexio.invoiced", "status", Status(before).label, Status.FACTUREE.label)
    _journal(current, None, "intervention.update", "invoice_ref", "", reference)
    workers = frozenset(current.assignments.values_list("worker_id", flat=True))
    appointment = Appointment.of(current)
    extensions.planning_changed(
        current,
        extensions.PlanningSnapshot(before, appointment, workers),
        extensions.PlanningSnapshot(current.status, appointment, workers),
        None,
    )
    return Outcome(duplicates=duplicates_of(reference, current))
