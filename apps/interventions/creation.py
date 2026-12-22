"""Intervention saisie et planifiée en un seul envoi (spéc. 023, D-460 à D-465).

« Nouvelle intervention » passe toujours par ici (revue technique R3) : la demande seule, ou
avec son rendez-vous, sa durée comptée et « Travail déjà fait ». Tout ou rien : une étape
refusée annule les précédentes. Un jeton par affichage du formulaire ; renvoyé, il rend
l'intervention qu'il a créée sans rien créer de plus (D-463).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.core.seen import reopen

from . import billing, corrections, extensions, planning, services
from .access import check_office
from .appointments import Appointment
from .models import FieldSubmission, Intervention, Status

# Issues d'un envoi : elles choisissent le message de la fiche (contracts/routes.md).
SAVED = "saved"
PLANNED = "planned"
TO_PLAN = "to_plan"
DONE = "done"

FORM_USED = reopen("Ce formulaire a déjà servi : recommencez depuis sa dernière version.")
DONE_NEEDS = "Pour un travail déjà fait, indiquez le jour et qui l'a fait."
DONE_IN_FUTURE = "Un travail déjà fait ne peut pas être daté après aujourd'hui."
# Clé du jeton : une erreur d'intégrité sur elle est un envoi jumeau ; toute autre est relancée
# (comme au stock, revue technique R2).
ONE_SUBMISSION_PER_FORM = "interventions_fieldsubmission_pkey"
# Verrou consultatif par jeton, le temps de la transaction (D-465) : un second envoi du même
# formulaire attend la fin du premier, puis le retrouve, au lieu de heurter une autre
# contrainte (un immeuble nouveau, créé deux fois en même temps).
LOCK_FORMS = 0x464F524D  # « FORM »


class FormUsedError(ValidationError):
    """Jeton déjà pris par l'envoi d'un autre compte : la page doit être rechargée."""

    def __init__(self):
        super().__init__(FORM_USED)


@dataclass(frozen=True)
class Created:
    intervention: Intervention
    outcome: str
    conflicts: tuple = ()
    absences: tuple = ()
    replayed: bool = False


def check_done(appointment: Appointment, workers) -> None:
    """Règles de « Travail déjà fait » : un jour, au moins un intervenant, au plus aujourd'hui
    (heure de Genève). Le formulaire les montre sous leurs champs ; le service les revérifie."""
    if not appointment or not workers:
        raise ValidationError(DONE_NEEDS)
    if appointment.end_date > planning.today():
        raise ValidationError(DONE_IN_FUTURE)


def create_and_plan(
    data: dict,
    *,
    actor,
    token,
    appointment: Appointment | None = None,
    workers=(),
    counted: int | None = None,
    done: bool = False,
) -> Created:
    """Crée l'intervention, puis la planifie, compte sa durée et la termine si c'est demandé.

    Mêmes services, mêmes contrôles, même journal et mêmes notifications que « Planifier »,
    la fiche et « Marquer « Terminée » » ; un travail déjà fait ne prévient personne (D-461).
    """
    check_office(actor)
    token = uuid.UUID(str(token))
    appointment = appointment or Appointment()
    workers = list(workers)
    if done:
        check_done(appointment, workers)
    try:
        with transaction.atomic():
            _lock(token)
            found = _replayed(token, actor)
            if found is not None:
                return found
            return _create(data, actor, token, appointment, workers, counted, done)
    except IntegrityError as error:
        if ONE_SUBMISSION_PER_FORM not in str(error):
            raise
    # Deux envois du même jeton sans verrou commun : le premier a gagné, tout ce second est
    # annulé par son point de sauvegarde, notifications comprises.
    found = _replayed(token, actor)
    if found is None:
        raise FormUsedError
    return found


def _lock(token: uuid.UUID) -> None:
    key = token.int & 0x7FFFFFFF
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_FORMS, key])


def _replayed(token, actor) -> Created | None:
    sent = FieldSubmission.objects.select_related("intervention").filter(token=token).first()
    if sent is None:
        return None
    if sent.actor_id != actor.pk:
        raise FormUsedError
    return Created(sent.intervention, outcome_of(sent.intervention), replayed=True)


def _create(data, actor, token, appointment, workers, counted, done) -> Created:
    intervention = services.submit_request(data, actor=actor)
    result = services.PlanningResult(changed=False)
    if appointment or workers:
        result = services.plan_intervention(
            intervention,
            appointment=appointment,
            workers=workers,
            version=_version(intervention),
            actor=actor,
            cause=extensions.ALREADY_DONE if done else "",
        )
    # Chaque étape vérifie puis augmente la version : relue avant la suivante (revue R1).
    if counted is not None:
        corrections.set_counted(
            intervention, actor=actor, version=_version(intervention), minutes=counted
        )
    if done:
        billing.apply(intervention, billing.COMPLETE, actor=actor, version=_version(intervention))
        _received_on(intervention, appointment)
    FieldSubmission.objects.create(token=token, intervention=intervention, actor=actor)
    intervention.refresh_from_db()
    return Created(
        intervention,
        outcome_of(intervention),
        conflicts=tuple(result.conflicts),
        absences=tuple(result.absences),
    )


def _received_on(intervention, appointment) -> None:
    """« Travail déjà fait » un jour passé : ce jour devient la date de réception (recette
    R18-1), à l'heure du début si elle est écrite, sinon à celle de la saisie ; le journal garde
    le moment réel de la saisie."""
    noted = timezone.localtime(intervention.created_at)
    if appointment.start_date is None or appointment.start_date >= noted.date():
        return
    at = datetime.combine(appointment.start_date, appointment.start_time or noted.time())
    Intervention.objects.filter(pk=intervention.pk).update(created_at=timezone.make_aware(at))


def _version(intervention) -> int:
    return Intervention.objects.values_list("version", flat=True).get(pk=intervention.pk)


def outcome_of(intervention) -> str:
    """Issue lue sur l'état enregistré : la même pour un envoi et pour son renvoi."""
    if intervention.status == Status.TERMINEE:
        return DONE
    if intervention.status in (Status.PLANIFIEE, Status.EN_COURS):
        return PLANNED
    if intervention.status == Status.A_PLANIFIER and (
        intervention.appointment or intervention.assignments.exists()
    ):
        return TO_PLAN
    return SAVED
