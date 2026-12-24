"""Le terrain : démarrer, heures, matériel, photos, compte rendu et fin (US4, D-035 à D-040).

Depuis F1 (D-191), la seule fin sur le terrain est ``record_visit`` : un passage avec la preuve
du client (signature et nom, « Client absent » ou « Refus de signer ») et le récapitulatif signé.
Les fins sans preuve de la V1 (« terminée », « à poursuivre ») n'existent plus : ``record_visit``
fait leur travail (statut, motif de T1, démarrages effacés, jeton) avec le passage (SC-002).

Chaque écriture suit le même ordre, dans une transaction :

1. l'intervention est relue et verrouillée parmi celles affectées à l'intervenant ; sinon
   404, sans dire si elle existe (il a pu être retiré entre-temps) ;
2. un formulaire déjà reçu (même jeton d'envoi) n'enregistre rien de plus (D-040) ;
3. une intervention qui n'est plus « Planifiée » ni « En cours » ne se modifie plus (FR-039),
   sauf un oubli : du matériel ou une photo, tant qu'elle est « Terminée » (D-809) ;
4. les valeurs sont contrôlées, puis écrites et journalisées avec le jeton d'envoi.

Les retraits n'ont pas de jeton : retirer deux fois ne fait rien de plus.
"""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Role
from apps.core.audit import record
from apps.core.submissions import USED_ELSEWHERE as FORM_USED_ELSEWHERE

from . import attachments, breaks, extensions, timekeeping, visits
from .access import interventions_assigned_to
from .appointments import long_date
from .models import (
    BILLING_STATUSES,
    FIELD_OPEN,
    MAX_DAY_MINUTES,
    MAX_REMARK,
    MAX_SIGNER_NAME,
    Assignment,
    Attachment,
    AttachmentKind,
    ContinueAccess,
    ContinueReason,
    FieldSubmission,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
    Visit,
    VisitOutcome,
    VisitProof,
    VisitSignature,
)
from .planning import name_order, next_planned_day, today
from .text import squeeze

MAX_QUANTITY = Decimal("9999999.99")
CENTS = Decimal("0.01")
MAX_REPORT = 10_000
MAX_REASON = 1_000
SUGGESTIONS = 200
# Plages d'heures actives d'une personne sur un jour, toutes interventions confondues : une
# toutes les demi-heures en moyenne (T1, B1, D-156).
MAX_DAY_ENTRIES = 48
# Règles du motif de « À poursuivre » ([F160], [F162], D-035, D-151).
KIND_REQUIRED = "Choisissez le motif."
PIECE_REQUIRED = "Décrivez la pièce manquante."
ACCESS_REQUIRED = "Choisissez pourquoi l'accès est impossible."
ACCESS_OTHER_REQUIRED = "Précisez pourquoi l'accès est impossible."
OTHER_REQUIRED = "Précisez le motif."
# Passage signé (F1, FR-007, FR-013, FR-016).
NO_NEXT_DAY = (
    "Ce travail n'a plus de jour prévu : choisissez « Intervention terminée » ou « À poursuivre »."
)
OUTCOME_REQUIRED = "Choisissez le résultat : « Intervention terminée » ou « À poursuivre »."
PROOF_REQUIRED = "Faites signer le client, ou choisissez « Client absent » ou « Refus de signer »."
NAME_REQUIRED = "Écrivez le nom de la personne qui signe."
REPORT_EMPTY = "Le compte rendu est vide."
NAME_TOO_LONG = f"Le nom fait {MAX_SIGNER_NAME} caractères au plus."
REMARK_TOO_LONG = f"La remarque fait {MAX_REMARK} caractères au plus."
COVERED_HOURS = "Ces heures font partie d'un passage signé : seul le bureau peut les corriger."
# Lot F6 (FR-004) : la marque d'une durée, jamais d'heures avec un début et une fin.
OUTSIDE_NEEDS_DURATION = (
    "« En dehors des heures de travail » va avec une durée seule : effacez le début et la fin, "
    "ou décochez la case."
)
COVERED_MATERIAL = "Ce matériel fait partie d'un passage signé : seul le bureau peut le corriger."
# Un oubli après la fin (recette R60-1, D-809). Le refus est le même pour toute intervention que
# le bureau a close : jamais un mot de la facture (D-031).
COVERED_PHOTO = "Cette photo fait partie d'un passage signé : seul le bureau peut la retirer."
CLOSED_BY_OFFICE = "Cette intervention est close : dites-le au bureau."
NOT_TODAY = "Cet ajout n'est pas d'aujourd'hui : demandez au bureau."


class FieldLockedError(ValidationError):
    """L'intervention n'est plus « Planifiée » ni « En cours » : plus rien ne se modifie."""


class CoveredLineError(ValidationError):
    """La ligne fait partie d'un passage signé : seul le bureau la corrige (FR-016)."""


class SummaryChangedError(ValidationError):
    """Le récapitulatif a changé pendant la signature (D-193) : rien n'est enregistré."""

    def __init__(self):
        super().__init__(
            "Le récapitulatif a changé pendant la signature (saisie d'un collègue ou correction "
            "du bureau) : rien n'est enregistré. Montrez le nouveau récapitulatif au client, "
            "puis faites signer à nouveau."
        )


class ReportConflictError(ValidationError):
    """Le compte rendu a changé depuis l'ouverture de l'écran (D-039) : rien n'est écrasé."""

    def __init__(self, current: Intervention):
        super().__init__(
            "Quelqu'un a modifié le compte rendu pendant que vous écriviez : rien n'est "
            "enregistré. Sa version est affichée ; votre texte est gardé : reprenez-le, puis "
            "enregistrez."
        )
        self.current = current.report
        self.updated_by = current.report_updated_by
        self.updated_at = current.report_updated_at


@dataclass(frozen=True)
class Outcome:
    """Résultat d'une écriture : faite, sans changement, ou déjà reçue (renvoi)."""

    changed: bool = True
    replayed: bool = False
    added: tuple = ()
    started_at: datetime | None = None
    # Chronomètre commun (lot F6, D-263) : qui l'avait déjà démarré, si ce n'est pas soi.
    started_by: str = ""


REPLAYED = Outcome(changed=False, replayed=True)


def locked_message(intervention) -> str:
    """Jamais un statut de facturation : l'intervenant voit « Terminée » (D-031). Terminée, le
    message ne dit pas que rien ne change plus : un oubli s'ajoute encore (D-809)."""
    then = (
        "dites au bureau ce qui doit changer."
        if intervention.is_field_done
        else "vous ne pouvez plus la modifier."
    )
    return (
        f"L'intervention {intervention.number} est « {intervention.field_status_display} » : {then}"
    )


def refusal(intervention, *, forgotten=False) -> str:
    """Pourquoi l'intervenant n'écrit plus sur cette intervention ; vide s'il le peut encore.

    ``forgotten`` : du matériel ou une photo (recette R60-1, D-809), acceptés aussi sur une
    intervention « Terminée ». Dès que le bureau l'a close, le refus est neutre."""
    if intervention.status in FIELD_OPEN:
        return ""
    if forgotten and intervention.status == Status.TERMINEE:
        return ""
    if forgotten and intervention.status in BILLING_STATUSES:
        return CLOSED_BY_OFFICE
    return locked_message(intervention)


def removable(intervention, visit_id, added_at) -> bool:
    """« Retirer » proposé à l'auteur d'une ligne ou d'une photo : après la fin, seulement son
    ajout du jour, jamais ce qu'un rapport signé couvre (D-809)."""
    if not intervention.is_field_done:
        return True
    return visit_id is None and timezone.localdate(added_at) == timezone.localdate()


def fingerprint(text: str) -> str:
    """Empreinte du compte rendu affiché à l'ouverture de l'écran (D-039)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _journal(action, intervention, actor, field="", old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type="intervention",
        object_id=intervention.pk,
        field=field[:100],
        old_value=old,
        new_value=new,
    )


def _lock(intervention, actor) -> Intervention:
    current = (
        interventions_assigned_to(actor).select_for_update().filter(pk=intervention.pk).first()
    )
    if current is None:
        raise Http404("Intervention introuvable.")
    return current


def _replayed(current, actor, token) -> bool:
    sent = FieldSubmission.objects.filter(token=token).first()
    if sent is None:
        return False
    if (sent.intervention_id, sent.actor_id) != (current.pk, actor.pk):
        raise ValidationError(FORM_USED_ELSEWHERE)
    return True


def is_received(token) -> bool:
    """Ce formulaire a déjà été enregistré : son nouvel envoi n'écrit rien (D-040)."""
    return FieldSubmission.objects.filter(token=token).exists()


def _store_token(current, actor, token) -> None:
    FieldSubmission.objects.create(token=token, intervention=current, actor=actor)


def _check_open(current, *, forgotten=False) -> None:
    if refused := refusal(current, forgotten=forgotten):
        raise FieldLockedError(refused)


def _check_removable(current, visit_id, added_at, covered: str) -> None:
    """Après la fin, on ne retire que son propre ajout, le jour même (D-809)."""
    if removable(current, visit_id, added_at):
        return
    raise CoveredLineError(covered) if visit_id is not None else ValidationError(NOT_TODAY)


def _prepare(intervention, actor, token, *, forgotten=False) -> tuple[Intervention, bool]:
    """Intervention verrouillée et ouverte ; vrai si ce formulaire a déjà été reçu."""
    current = _lock(intervention, actor)
    if _replayed(current, actor, token):
        return current, True
    _check_open(current, forgotten=forgotten)
    return current, False


def _changed_after_the_end(current) -> None:
    """Un ajout ou un retrait après la fin change la version : « Facturer », ouvert avant au
    bureau, est refusé et montre ce qui s'est ajouté (D-048, D-809)."""
    if current.is_field_done:
        current.version += 1
        current.save(update_fields=["version", "updated_at"])


def _set_status(current, status, actor, *, also=()) -> None:
    old = current.status
    current.status = status
    current.version += 1
    current.save(update_fields=["status", "version", "updated_at", *also])
    _journal("intervention.status", current, actor, "status", Status(old).label, status.label)


def _clear_starts(current) -> None:
    Assignment.objects.filter(intervention=current, started_at__isnull=False).update(
        started_at=None
    )


# Démarrer -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Timer:
    """Le chronomètre qui tourne sur une intervention : l'affectation qui porte le démarrage,
    qui l'a démarré et quand (lot F6, D-263, research.md R4)."""

    assignment_id: int
    worker: object
    started_at: datetime

    @property
    def reference(self) -> str:
        """Champ caché ``timer`` : la clé de l'affectation et l'heure exacte du démarrage."""
        return f"{self.assignment_id}|{self.started_at.isoformat()}"

    def label(self) -> str:
        """« à 07:45 », ou « le 21.12.2026 à 07:45 » s'il date d'un autre jour."""
        when = timezone.localtime(self.started_at)
        at = f"à {when:%H:%M}"
        return at if when.date() == timezone.localdate() else f"le {when:%d.%m.%Y} {at}"


def timer_among(assignments, user=None) -> Timer | None:
    """Parmi ces affectations (avec leur intervenant) : le démarrage de ``user`` s'il en a un
    (chronomètre d'avant le lot), sinon le plus ancien de l'intervention."""
    running = sorted(
        (a for a in assignments if a.started_at is not None), key=lambda a: (a.started_at, a.pk)
    )
    if not running:
        return None
    own = next((a for a in running if user is not None and a.worker_id == user.pk), None)
    chosen = own or running[0]
    return Timer(chosen.pk, chosen.worker, chosen.started_at)


def running_timer(intervention, user=None) -> Timer | None:
    """Le chronomètre qui tourne sur cette intervention (une requête)."""
    return timer_among(
        Assignment.objects.filter(intervention=intervention, started_at__isnull=False)
        .select_related("worker")
        .order_by("started_at", "pk"),
        user,
    )


def timer_at(number: str, started_at: datetime) -> Timer | None:
    """Le chronomètre rendu par ``running_starts``, avec sa référence pour l'arrêter."""
    return timer_among(
        Assignment.objects.filter(
            intervention__number=number, started_at=started_at
        ).select_related("worker")
    )


def already_noted(intervention, timer, workers, *, today: date) -> list:
    """Parmi ces personnes, celles dont « Terminer » compterait les heures en double (constat
    T2c-1, D-846). Démarré un autre jour : des heures gardées ce jour-là, sur n'importe quel
    travail, ou des heures supplémentaires (le bureau a corrigé la journée, le chronomètre oublié
    tournait encore). Démarré aujourd'hui : des heures de ce travail notées depuis le démarrage et
    qui ne finissent pas avant lui ; la matinée passée ailleurs n'empêche rien."""
    started = timezone.localtime(timer.started_at)
    rows = TimeEntry.objects.filter(worker__in=workers, day=started.date(), removed_at__isnull=True)
    if started.date() == today:
        rows = rows.filter(intervention=intervention, created_at__gte=timer.started_at).exclude(
            end_time__lte=started.time()
        )
    found = set(rows.values_list("worker_id", flat=True))
    if started.date() != today:
        found |= timekeeping.noted([worker.pk for worker in workers], started.date())
    return [worker for worker in workers if worker.pk in found]


def _parse_timer(reference: str) -> tuple[int, datetime] | None:
    key, _, moment = (reference or "").partition("|")
    try:
        return int(key), datetime.fromisoformat(moment)
    except ValueError:
        return None


def _running_assignment(current, reference: str):
    """L'affectation verrouillée dont le démarrage est encore celui du champ ``timer`` ; None
    s'il ne tourne plus (arrêté, terminé, intervention close ou intervenant retiré)."""
    parsed = _parse_timer(reference)
    if parsed is None:
        return None
    key, moment = parsed
    assignment = (
        Assignment.objects.select_for_update(of=("self",))
        .select_related("worker")
        .filter(pk=key, intervention=current)
        .first()
    )
    if assignment is None or assignment.started_at != moment:
        return None
    return assignment


TIMER_GONE = (
    "Le chronomètre a déjà été arrêté : les heures de l'équipe sont enregistrées. Ajoutez les "
    "vôtres avec « Saisir des heures » si elles manquent."
)
TIMER_NOT_RUNNING = "Le chronomètre ne tourne plus : rien n'a changé."


@transaction.atomic
def start(intervention, *, actor, token) -> Outcome:
    """« Démarrer » : un seul chronomètre par intervention (lot F6, D-263) ; déjà démarrée par
    un autre, rien n'est noté. « En cours » au premier démarrage."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    running = running_timer(current, actor)
    if running is not None:
        _store_token(current, actor, token)
        by = "" if running.worker.pk == actor.pk else running.worker.display_name
        return Outcome(changed=False, started_at=running.started_at, started_by=by)
    assignment = Assignment.objects.select_for_update().get(intervention=current, worker=actor)
    assignment.started_at = timezone.now()
    assignment.save(update_fields=["started_at"])
    # L'heure notée est journalisée (revue de sécurité de L6, R3, D-069).
    started = f"{timezone.localtime(assignment.started_at):%H:%M}"
    _journal("assignment.start", current, actor, actor.display_name, new=started)
    if current.status == Status.PLANIFIEE:
        _set_status(current, Status.EN_COURS, actor)
    extensions.field_worked(current, actor)
    _store_token(current, actor, token)
    return Outcome(changed=True, started_at=assignment.started_at)


def _stop(current, actor, reference: str) -> bool:
    """Arrête le chronomètre sans heures, au journal (``assignment.stop``) ; faux s'il ne
    tourne plus."""
    assignment = _running_assignment(current, reference)
    if assignment is None:
        return False
    started = timezone.localtime(assignment.started_at)
    assignment.started_at = None
    assignment.save(update_fields=["started_at"])
    _journal(
        "assignment.stop",
        current,
        actor,
        assignment.worker.display_name,
        old=f"{started:%d.%m.%Y %H:%M}",
    )
    return True


@transaction.atomic
def stop_timer(intervention, *, actor, timer) -> bool:
    """« Arrêter sans enregistrer » au terrain, par un intervenant affecté (lot F6, R4)."""
    current = _lock(intervention, actor)
    return _stop(current, actor, timer)


def running_starts(worker_ids, start: date, end: date) -> dict[int, tuple[datetime, str]]:
    """Chronomètres démarrés un jour du ``start`` au ``end`` (heure de Zurich) qui tournent
    encore sur une intervention où chacune de ces personnes est affectée : le plus ancien par
    personne, avec le numéro de l'intervention, en une requête (lot F6, revue technique R1).
    Un démarrage d'avant le lot (un par intervenant) compte aussi."""
    ids = sorted(set(worker_ids))
    if not ids:
        return {}
    zone = timezone.get_current_timezone()
    low = datetime.combine(start, time.min, tzinfo=zone)
    high = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone)
    rows = (
        Assignment.objects.filter(
            worker_id__in=ids,
            intervention__assignments__started_at__gte=low,
            intervention__assignments__started_at__lt=high,
        )
        .order_by("intervention__assignments__started_at", "pk")
        .values_list("worker_id", "intervention__assignments__started_at", "intervention__number")
    )
    found: dict[int, tuple[datetime, str]] = {}
    for worker_id, started_at, number in rows:
        found.setdefault(worker_id, (started_at, number))
    return found


# Heures -------------------------------------------------------------------------------------


def _minutes(start_time, end_time, duration, outside_hours=False) -> int:
    """Durée de la saisie, ou ValidationError si elle est incohérente (D-036) ; la marque
    « en dehors des heures » ne va qu'avec une durée seule (lot F6, FR-004)."""
    if start_time is not None or end_time is not None:
        if outside_hours:
            raise ValidationError(OUTSIDE_NEEDS_DURATION)
        if start_time is None or end_time is None:
            raise ValidationError("Indiquez le début et la fin, ou une durée.")
        if duration is not None:
            raise ValidationError("Indiquez le début et la fin, ou une durée, pas les deux.")
        if end_time <= start_time:
            raise ValidationError(
                "La fin doit suivre le début. Pour un travail de nuit, saisissez une durée."
            )
        return (end_time.hour - start_time.hour) * 60 + end_time.minute - start_time.minute
    if duration is None:
        raise ValidationError("Indiquez le début et la fin, ou une durée.")
    if not 1 <= duration <= MAX_DAY_MINUTES:
        raise ValidationError("Durée : entre 1 minute et 24 heures.")
    return duration


def first_hours_day(current) -> date:
    """Premier jour où des heures se notent (recette R18-1) : le plus ancien de la réception et
    du premier jour planifié. Un travail planifié avant d'être noté, ou noté après coup
    (« Travail déjà fait », dont le jour devient aussi la réception), reçoit ses heures."""
    created = timezone.localdate(current.created_at)
    planned = current.appointment_start_date
    return min(created, planned) if planned else created


def _check_day(current, day) -> None:
    """Le jour des heures : déjà là, et pas avant ``first_hours_day`` (l'ouvrier, le bureau, le
    chronomètre et la correction, R18-1)."""
    if day > today():
        raise ValidationError(
            "Ce jour n'est pas encore passé : saisissez les heures le jour même ou après."
        )
    first = first_hours_day(current)
    if day < first:
        if first == timezone.localdate(current.created_at):
            raise ValidationError(
                f"Ce jour est avant la réception de l'intervention, le {first:%d.%m.%Y}."
            )
        raise ValidationError(
            f"Ce jour est avant le premier jour planifié de l'intervention, le {first:%d.%m.%Y}."
        )


def _locked_workers(current, workers) -> list:
    """Intervenants relus et verrouillés : affectés à l'intervention et encore sur le terrain.

    Le verrou (dans l'ordre des identifiants) empêche deux saisies simultanées pour le même
    intervenant de se chevaucher, même sur deux interventions différentes (D-036).
    """
    if not workers:
        raise ValidationError("Choisissez au moins un intervenant.")
    wanted = {worker.pk: worker for worker in workers}
    fresh = {
        worker.pk: worker
        for worker in get_user_model()
        .objects.select_for_update()
        .filter(pk__in=wanted)
        .order_by("pk")
    }
    assigned = set(current.assignments.values_list("worker_id", flat=True))
    for pk, worker in wanted.items():
        found = fresh.get(pk)
        if found is None or pk not in assigned or not found.allows("field"):
            raise ValidationError(
                f"{worker.display_name} n'est pas un intervenant de cette intervention qui "
                "travaille encore sur le terrain : rien n'est enregistré."
            )
    return sorted(fresh.values(), key=name_order)


def _check_worker_day(worker, day, start_time, end_time, minutes, *, exclude=None) -> None:
    """Pas de chevauchement, ni plus de 24 heures, ni plus de ``MAX_DAY_ENTRIES`` plages ce
    jour-là ; ``exclude`` : la ligne corrigée (une correction remplace, elle n'ajoute pas)."""
    others = TimeEntry.objects.filter(worker=worker, day=day, removed_at__isnull=True)
    if exclude is not None:
        others = others.exclude(pk=exclude)
    if others.count() >= MAX_DAY_ENTRIES:
        raise ValidationError(
            f"{worker.display_name} a déjà {MAX_DAY_ENTRIES} plages d'heures le "
            f"{long_date(day)} : rien n'est enregistré. Regroupez des plages, ou retirez celles "
            "en trop."
        )
    if start_time is not None:
        clash = (
            others.filter(start_time__lt=end_time, end_time__gt=start_time)
            .order_by("start_time")
            .first()
        )
        if clash is not None:
            # Les heures en cause, jamais l'autre intervention (FR-005).
            raise ValidationError(
                f"{worker.display_name} a déjà des heures de {clash.start_time:%H:%M} à "
                f"{clash.end_time:%H:%M} le {long_date(day)} : rien n'est enregistré."
            )
    if sum(entry.minutes for entry in others) + minutes > MAX_DAY_MINUTES:
        raise ValidationError(
            f"{worker.display_name} aurait plus de 24 heures le {long_date(day)} : "
            "rien n'est enregistré."
        )


@transaction.atomic
def record_hours(
    intervention,
    *,
    actor,
    token,
    day,
    workers,
    start_time=None,
    end_time=None,
    duration_minutes=None,
    outside_hours=False,
    from_timer=False,
    timer="",
    remove_break=False,
) -> Outcome:
    """Heures pour soi et, avec les mêmes heures, pour des collègues affectés (FR-037, D-036) ;
    une durée seule peut être marquée « en dehors des heures de travail » (lot F6, FR-004).

    « Terminer » (``from_timer``) : le chronomètre du champ ``timer`` doit tourner encore, puis
    il s'arrête (lot F6, R4) ; un second « Terminer » est refusé, rien n'est enregistré."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    entries = _add_hours(
        current,
        actor=actor,
        day=day,
        workers=workers,
        start_time=start_time,
        end_time=end_time,
        duration_minutes=duration_minutes,
        outside_hours=outside_hours,
        from_timer=from_timer,
        timer=timer,
        remove_break=remove_break,
    )
    extensions.field_worked(current, actor)
    _store_token(current, actor, token)
    return Outcome(added=tuple(entries))


def _add_hours(
    current,
    *,
    actor,
    day,
    workers,
    start_time=None,
    end_time=None,
    duration_minutes=None,
    outside_hours=False,
    from_timer=False,
    timer="",
    remove_break=False,
) -> list:
    """Les lignes d'heures et l'arrêt du chronomètre, sous le verrou déjà pris : « Enregistrer
    les heures » et les heures du rapport (recette R10-5), dans la transaction de l'appelant.
    ``remove_break`` : la pause de midi comprise dans la plage en est retirée (R10-6)."""
    running = None
    if from_timer and timer:
        running = _running_assignment(current, timer)
        if running is None:
            raise ValidationError(TIMER_GONE)
    minutes = _minutes(start_time, end_time, duration_minutes, outside_hours)
    _check_day(current, day)
    chosen = _locked_workers(current, workers)
    # Semaine validée d'une des personnes cochées : refus entier (lot F6, FR-014, D-266).
    timekeeping.check_open([worker.pk for worker in chosen], [day], actor=actor)
    # Pause de midi retirée (recette R10-6) : deux morceaux, chacun vérifié puis écrit, dans la
    # même transaction ; sinon la plage entière, vérifiée pour chacun avant toute écriture.
    parts = breaks.pieces(day, start_time, end_time, remove_break)
    if len(parts) == 1:
        for worker in chosen:
            _check_worker_day(worker, day, start_time, end_time, minutes)
    entries = []
    for worker in chosen:
        for start, end in parts:
            if len(parts) > 1:
                _check_worker_day(worker, day, start, end, _minutes(start, end, None))
            entry = TimeEntry.objects.create(
                intervention=current,
                worker=worker,
                day=day,
                start_time=start,
                end_time=end,
                duration_minutes=None if start is not None else duration_minutes,
                outside_hours=bool(outside_hours),
                entered_by=actor,
            )
            _journal("time_entry.add", current, actor, worker.display_name, new=entry.label)
            entries.append(entry)
    if current.status == Status.PLANIFIEE:
        _set_status(current, Status.EN_COURS, actor)
    if running is not None:
        running.started_at = None
        running.save(update_fields=["started_at"])
    elif from_timer:
        # Formulaire d'avant le lot F6 (sans champ ``timer``) : son propre démarrage.
        Assignment.objects.filter(intervention=current, worker=actor).update(started_at=None)
    return entries


@transaction.atomic
def remove_time_entry(intervention, entry_id, *, actor) -> bool:
    """Retrait par l'auteur de la saisie ou par l'intervenant concerné ; la ligne reste."""
    current = _lock(intervention, actor)
    entry = (
        TimeEntry.objects.select_for_update()
        .filter(Q(entered_by=actor) | Q(worker=actor), pk=entry_id, intervention=current)
        .first()
    )
    if entry is None:
        raise Http404("Heures introuvables.")
    _check_open(current)
    if entry.is_removed:
        return False
    if entry.visit_id is not None:
        raise CoveredLineError(COVERED_HOURS)
    timekeeping.check_open([entry.worker_id], [entry.day], actor=actor)
    entry.removed_at = timezone.now()
    entry.removed_by = actor
    entry.save(update_fields=["removed_at", "removed_by"])
    _journal("time_entry.remove", current, actor, entry.worker.display_name, old=entry.label)
    return True


# Matériel -----------------------------------------------------------------------------------


def _check_material(quantity, unit, label) -> tuple[Decimal, str, str]:
    quantity = Decimal(quantity)
    if not quantity.is_finite():
        raise ValidationError("Quantité : un nombre, par exemple 2 ou 1,5.")
    if quantity <= 0:
        raise ValidationError("La quantité doit être plus grande que 0.")
    if quantity > MAX_QUANTITY:
        raise ValidationError("Cette quantité est trop grande.")
    if quantity != quantity.quantize(CENTS):
        raise ValidationError("Quantité : deux décimales au plus.")
    unit = " ".join(str(unit).split())
    label = " ".join(str(label).split())
    if not unit or len(unit) > 20:
        raise ValidationError("Indiquez l'unité (pce, m, kg…), 20 caractères au plus.")
    if not label or len(label) > 200:
        raise ValidationError("Indiquez le libellé du matériel, 200 caractères au plus.")
    return quantity, unit, label


@transaction.atomic
def add_material(intervention, *, actor, token, quantity, unit, label) -> Outcome:
    """Une ligne de matériel : quantité, unité et libellé, jamais de prix (FR-038, D-037) ; aussi
    un oubli, tant que l'intervention est « Terminée » : le rapport signé ne change pas (D-809)."""
    current, replayed = _prepare(intervention, actor, token, forgotten=True)
    if replayed:
        return REPLAYED
    quantity, unit, label = _check_material(quantity, unit, label)
    line = MaterialLine.objects.create(
        intervention=current, quantity=quantity, unit=unit, label=label, added_by=actor
    )
    _journal("material.add", current, actor, label, new=str(line))
    _changed_after_the_end(current)
    _store_token(current, actor, token)
    return Outcome(added=(line,))


@transaction.atomic
def remove_material(intervention, line_id, *, actor) -> bool:
    """Retrait d'une ligne par son auteur seulement ; la ligne reste, marquée retirée. Après la
    fin : son oubli, le jour même (D-809)."""
    current = _lock(intervention, actor)
    line = (
        MaterialLine.objects.select_for_update()
        .filter(pk=line_id, intervention=current, added_by=actor)
        .first()
    )
    if line is None:
        raise Http404("Matériel introuvable.")
    _check_open(current, forgotten=True)
    if line.is_removed:
        return False
    if line.visit_id is not None:
        raise CoveredLineError(COVERED_MATERIAL)
    _check_removable(current, line.visit_id, line.created_at, COVERED_MATERIAL)
    line.removed_at = timezone.now()
    line.removed_by = actor
    line.save(update_fields=["removed_at", "removed_by"])
    _journal("material.remove", current, actor, line.label, old=str(line))
    _changed_after_the_end(current)
    # Lot F9 : le dépôt annule la prise de cette ligne, dans cette transaction (research.md R4).
    extensions.material_removed(line, actor)
    return True


def material_suggestions(user) -> list[str]:
    """Libellés proposés, sans rien d'une autre intervention (D-037).

    Ceux que des comptes Technicien ont employés sur au moins deux interventions différentes,
    plus ceux de la personne ; les lignes retirées ne comptent pas. Le texte seul : ni numéro,
    ni lieu, ni quantité, ni auteur. Un libellé écrit par le bureau ou la Direction, même sur
    l'écran du terrain, n'est jamais proposé aux autres : il pourrait contenir un montant
    (revue de sécurité de L6, R1, D-068).
    """
    rows = (
        MaterialLine.objects.filter(removed_at__isnull=True)
        .values("label")
        .annotate(
            uses=Count("intervention", distinct=True, filter=Q(added_by__role=Role.TECHNICIEN)),
            mine=Count("pk", filter=Q(added_by=user)),
        )
        .filter(Q(uses__gte=2) | Q(mine__gte=1))
        .order_by("-uses", "label")[:SUGGESTIONS]
    )
    return [row["label"] for row in rows]


# Photos -------------------------------------------------------------------------------------


def add_photos_from(intervention, reduce, *, actor, token, label="") -> Outcome:
    """Photos décodées seulement pour un formulaire neuf et une intervention ouverte (D-065).

    ``reduce`` décode et réduit les photos (``PhotoForm.reduce``) : il n'est appelé qu'après
    ces deux contrôles, faits sous verrou (revue de sécurité de L6, M1). Appelé hors d'une
    transaction (la vue des photos), le décodage se fait verrou rendu ; ``add_photos`` refait
    les contrôles à l'enregistrement.
    """
    with transaction.atomic():
        if _prepare(intervention, actor, token, forgotten=True)[1]:
            return REPLAYED
    return add_photos(intervention, reduce(), actor=actor, token=token, label=label)


@transaction.atomic
def add_photos(intervention, photos, *, actor, token, label="") -> Outcome:
    """Photos déjà réduites (``photos.reduce``), visibles du bureau et des affectés (D-038) ;
    l'étiquette choisie à l'envoi vaut pour chacune (F1, FR-023). Aussi un oubli, tant que
    l'intervention est « Terminée » (D-809)."""
    current, replayed = _prepare(intervention, actor, token, forgotten=True)
    if replayed:
        return REPLAYED
    if not photos:
        raise ValidationError("Choisissez au moins une photo.")
    if len(photos) > attachments.MAX_FILES:
        raise ValidationError(f"Envoyez {attachments.MAX_FILES} photos au plus à la fois.")
    added = attachments.add_all(
        current,
        [(AttachmentKind.PHOTO, photo.as_file(), photo.checked) for photo in photos],
        actor=actor,
        label=label,
    )
    try:
        _changed_after_the_end(current)
        _store_token(current, actor, token)
    except Exception:
        # Jamais de fichier sans sa ligne : ceux de cet envoi sont effacés aussitôt.
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    return Outcome(added=tuple(added))


@transaction.atomic
def remove_photo(intervention, attachment_id, *, actor) -> bool:
    """Retrait d'une photo par son auteur ; le fichier est effacé, la ligne reste (FR-028). Après
    la fin : son oubli, le jour même (D-809).

    Une photo que le bureau a masquée n'existe plus pour le terrain (D-020) : 404. La ligne est
    verrouillée, comme dans ``attachments.set_visibility``, pour que les deux ne se croisent pas.
    """
    current = _lock(intervention, actor)
    photo = (
        Attachment.objects.select_for_update()
        .filter(
            pk=attachment_id,
            intervention=current,
            kind=AttachmentKind.PHOTO,
            uploaded_by=actor,
            visible_to_field=True,
        )
        .first()
    )
    if photo is None:
        raise Http404("Photo introuvable.")
    _check_open(current, forgotten=True)
    if photo.is_removed:
        return False
    _check_removable(current, photo.visit_id, photo.uploaded_at, COVERED_PHOTO)
    removed = attachments.remove_attachment(photo, actor=actor)
    if removed:
        _changed_after_the_end(current)
    return removed


@transaction.atomic
def set_photo_label(intervention, attachment_id, label, *, actor) -> bool:
    """Étiquette d'une photo changée sur le terrain (F1, FR-023) : intervention ouverte et
    photo visible par le terrain, de n'importe quel intervenant affecté ; sinon 404."""
    current = _lock(intervention, actor)
    photo = (
        Attachment.objects.select_for_update()
        .filter(
            pk=attachment_id,
            intervention=current,
            kind=AttachmentKind.PHOTO,
            visible_to_field=True,
            removed_at__isnull=True,
        )
        .first()
    )
    if photo is None:
        raise Http404("Photo introuvable.")
    _check_open(current)
    return attachments.set_label(photo, label, actor=actor)


# Compte rendu -------------------------------------------------------------------------------


def clean_report(text) -> str:
    return str(text).replace("\r\n", "\n").replace("\r", "\n").strip()


@transaction.atomic
def save_report(intervention, *, actor, token, text, base) -> Outcome:
    """Compte rendu commun ; jamais écrasé si quelqu'un l'a changé entre-temps (D-039)."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    if base != fingerprint(current.report):
        raise ReportConflictError(current)
    text = clean_report(text)
    if len(text) > MAX_REPORT:
        raise ValidationError(f"Le compte rendu fait {MAX_REPORT} caractères au plus.")
    if text == current.report:
        _store_token(current, actor, token)
        return Outcome(changed=False)
    before = current.report
    current.report = text
    current.report_updated_at = timezone.now()
    current.report_updated_by = actor
    current.version += 1
    current.save(
        update_fields=["report", "report_updated_at", "report_updated_by", "version", "updated_at"]
    )
    _journal("intervention.update", current, actor, "report", before, text)
    _store_token(current, actor, token)
    return Outcome()


# Fin de l'intervention ----------------------------------------------------------------------


def end_warnings(intervention, actor) -> list[str]:
    """Avertissements de « Fin de l'intervention » (D-035) : ils n'empêchent rien."""
    return [warning for warning, _ in end_reminders(intervention, actor)]


def end_reminders(intervention, actor, *, timed=None) -> list[tuple[str, str]]:
    """Les avertissements de ``end_warnings``, chacun avec ce qui le règle (relecture du Safari
    d'iPhone, R-101) : ``finish`` (son propre démarrage, « Terminer » de la fiche), ``hours``
    ou ``report``. ``timed`` : l'intervenant dont le démarrage a ses heures sur le rapport
    même (recette R10-5) ; pas de rappel pour lui."""
    warnings = []
    with_hours = set(
        intervention.time_entries.filter(removed_at__isnull=True).values_list(
            "worker_id", flat=True
        )
    )
    # « Terminée » et « À poursuivre » effacent les démarrages de tous : chacun est signalé,
    # celui d'un collègue compris (revue de la PR 11).
    starts = (
        Assignment.objects.filter(intervention=intervention, started_at__isnull=False)
        .exclude(worker_id__in=with_hours | ({timed.pk} if timed else set()))
        .select_related("worker")
        .order_by("started_at")
    )
    for assignment in starts:
        at = f"{timezone.localtime(assignment.started_at):%H:%M}"
        if assignment.worker_id == actor.pk:
            warnings.append(
                (
                    f"Vous avez démarré à {at} sans saisir vos heures : "
                    "« Terminer », sur la fiche, les prépare.",
                    "finish",
                )
            )
        else:
            warnings.append(
                (
                    f"{assignment.worker.display_name} a démarré à {at} sans saisir ses heures : "
                    "saisissez-les avant de terminer, sinon l'heure de démarrage sera perdue.",
                    "hours",
                )
            )
    if not with_hours:
        warnings.append(("Aucune heure n'est saisie.", "hours"))
    if not intervention.report.strip():
        warnings.append((REPORT_EMPTY, "report"))
    return warnings


def _reason_label(kind) -> str:
    return ContinueReason(kind).label if kind else ""


def _access_label(access) -> str:
    return ContinueAccess(access).label if access else ""


def continue_problems(kind, access, reason) -> dict[str, str]:
    """Règles du motif de « À poursuivre » ([F160], [F162], D-151), par champ du formulaire ;
    vide si le motif est complet. ``reason`` est déjà nettoyée ; ``access`` ne compte que pour
    « Accès impossible ». Le formulaire et ``record_visit`` appliquent les mêmes."""
    if kind not in ContinueReason.values:
        return {"kind": KIND_REQUIRED}
    if kind == ContinueReason.ACCES_IMPOSSIBLE:
        if access not in ContinueAccess.values:
            return {"access": ACCESS_REQUIRED}
        if access == ContinueAccess.AUTRE and not reason:
            return {"reason": ACCESS_OTHER_REQUIRED}
    elif not reason:
        piece = kind == ContinueReason.PIECE_MANQUANTE
        return {"reason": PIECE_REQUIRED if piece else OTHER_REQUIRED}
    if len(reason) > MAX_REASON:
        return {"reason": f"Le motif fait {MAX_REASON} caractères au plus."}
    return {}


def _write_reason(current, actor, kind, access, reason, photo) -> None:
    before = (
        current.continue_reason_kind,
        current.continue_access,
        current.continue_reason,
        current.continue_photo if current.continue_photo_id else None,
    )
    current.continue_reason_kind = kind
    current.continue_access = access
    current.continue_reason = reason
    current.continue_photo = photo
    _set_status(
        current,
        Status.A_POURSUIVRE,
        actor,
        also=("continue_reason_kind", "continue_access", "continue_reason", "continue_photo"),
    )
    changes = (
        ("continue_reason_kind", _reason_label(before[0]), _reason_label(kind)),
        ("continue_access", _access_label(before[1]), _access_label(access)),
        ("continue_reason", before[2], reason),
    )
    for field, old, new in changes:
        if old != new:
            _journal("intervention.update", current, actor, field, old, new)
    # Photos comparées par pièce jointe : deux photos peuvent porter le même nom.
    old_photo = before[3]
    if getattr(old_photo, "pk", None) != getattr(photo, "pk", None):
        _journal(
            "intervention.update",
            current,
            actor,
            "continue_photo",
            old_photo.original_name if old_photo else "",
            photo.original_name if photo else "",
        )


# Passage signé (F1, D-191 à D-193) ----------------------------------------------------------


@dataclass(frozen=True)
class Proof:
    """Preuve retenue : la signature (nom et image dessinée par le serveur) ou une mention."""

    kind: str
    signer_name: str = ""
    remark: str = ""
    image: bytes = b""


@dataclass(frozen=True)
class VisitEnd:
    """Issue et preuve contrôlées d'un passage."""

    outcome: str
    proof: Proof
    kind: str = ""
    access: str = ""
    reason: str = ""


def proof_problems(
    proof, signer_name, remark, strokes, *, draw=True
) -> tuple[dict[str, str], Proof | None]:
    """Règles de la preuve (FR-007, FR-013) par champ du formulaire, et la preuve retenue.

    La signature exige le nom et des traits lisibles, assez longs (``visits.parse_strokes``) ;
    les mentions gardent une remarque facultative. Ce qui ne va pas avec la preuve choisie
    (nom ou traits d'une mention, remarque d'une signature) est ignoré. ``draw`` : dessiner
    l'image (le formulaire ne fait que lire les traits).
    """
    if proof not in VisitProof.values:
        return {"proof": PROOF_REQUIRED}, None
    if proof != VisitProof.SIGNATURE:
        remark = squeeze(remark)
        if len(remark) > MAX_REMARK:
            return {"remark": REMARK_TOO_LONG}, None
        return {}, Proof(proof, remark=remark)
    problems = {}
    name = squeeze(signer_name)
    if not name:
        problems["signer_name"] = NAME_REQUIRED
    elif len(name) > MAX_SIGNER_NAME:
        problems["signer_name"] = NAME_TOO_LONG
    image = b""
    try:
        strokes = visits.parse_strokes(strokes)
        if draw:
            image = visits.render(strokes)
    except ValidationError as error:
        problems["strokes"] = error.messages[0]
    if problems:
        return problems, None
    return {}, Proof(proof, signer_name=name, image=image)


def _checked_end(outcome, kind, access, reason, proof, signer_name, remark, strokes) -> VisitEnd:
    """Issue, motif et preuve retenus ; ValidationError par champ pour tout ce qui manque."""
    problems = {}
    if outcome not in VisitOutcome.values:
        problems["outcome"] = OUTCOME_REQUIRED
    elif outcome == VisitOutcome.A_POURSUIVRE:
        reason = clean_report(reason)
        access = access if kind == ContinueReason.ACCES_IMPOSSIBLE else ""
        problems.update(continue_problems(kind, access, reason))
    proof_errors, checked = proof_problems(proof, signer_name, remark, strokes)
    problems.update(proof_errors)
    if problems:
        raise ValidationError({field: [message] for field, message in problems.items()})
    if outcome in (VisitOutcome.TERMINEE, VisitOutcome.CONTINUE):
        return VisitEnd(outcome, checked)
    return VisitEnd(outcome, checked, kind=kind, access=access, reason=reason)


def record_visit(
    intervention,
    reduce,
    *,
    actor,
    token,
    shown,
    outcome,
    proof,
    kind="",
    access="",
    reason="",
    signer_name="",
    remark="",
    strokes="",
    hours=None,
) -> Outcome:
    """« Terminer et envoyer le rapport » (US1) : la seule fin sur le terrain (SC-002).

    ``hours`` (recette R10-5) : les heures du travail encore en marche, remplies sur le rapport
    et corrigeables (arguments de ``record_hours`` sans jeton) ; enregistrées dans la même
    transaction que le passage, après la vérification du récapitulatif montré, et comptées
    dans ce qu'il couvre : un travail démarré n'est jamais « Terminée » sans heures.

    1. Transaction courte : verrou, jeton déjà reçu (D-040), intervention ouverte, issue et
       motif (règles de T1), preuve ; l'image de la signature est dessinée ici.
    2. Photo facultative du motif de « À poursuivre » décodée verrou rendu (``reduce``, D-065).
    3. Transaction : tout est revérifié ; le récapitulatif recalculé doit avoir l'empreinte
       montrée (``shown``, D-193), sinon rien n'est enregistré ; puis statut (règles de la V1),
       passage, signature, lignes couvertes, journal et jeton, ensemble ou pas du tout (FR-008).
    """
    with transaction.atomic():
        if _prepare(intervention, actor, token)[1]:
            return REPLAYED
        end = _checked_end(outcome, kind, access, reason, proof, signer_name, remark, strokes)
    photo = reduce() if end.outcome == VisitOutcome.A_POURSUIVRE else None
    return _record_visit(
        intervention, actor=actor, token=token, shown=shown, end=end, photo=photo, hours=hours
    )


@transaction.atomic
def _record_visit(intervention, *, actor, token, shown, end, photo, hours=None) -> Outcome:
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    summary, covered = visits.build_summary(current)
    if summary.fingerprint() != shown:
        raise SummaryChangedError()
    if hours:
        # Les heures écrites sur ce rapport, à côté du récapitulatif (recette R10-5) : ajoutées
        # puis comptées dans ce que le passage couvre ; un refus annule tout l'envoi.
        _add_hours(current, actor=actor, **hours)
        summary, covered = visits.build_summary(current)
    added = []
    if photo is not None:
        added = attachments.add_all(
            current, [(AttachmentKind.PHOTO, photo.as_file(), photo.checked)], actor=actor
        )
    try:
        if end.outcome == VisitOutcome.TERMINEE:
            _set_status(current, Status.TERMINEE, actor)
        elif end.outcome == VisitOutcome.CONTINUE:
            # Recette R14-1 (D-756) : passage enregistré, l'intervention reste planifiée aux
            # jours restants, pour l'ouvrier comme pour le bureau ; refusé le dernier jour.
            if next_planned_day(current, today()) is None:
                raise ValidationError({"outcome": [NO_NEXT_DAY]})
            if current.status != Status.PLANIFIEE:
                _set_status(current, Status.PLANIFIEE, actor)
        else:
            reason_photo = added[0] if added else None
            _write_reason(current, actor, end.kind, end.access, end.reason, reason_photo)
        _clear_starts(current)
        _store_visit(current, actor, end, summary, covered)
        extensions.field_worked(current, actor)
        _store_token(current, actor, token)
    except Exception:
        # Jamais de fichier sans sa ligne : la photo de cet envoi est effacée aussitôt.
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    return Outcome(added=tuple(added))


def _store_visit(current, actor, end, summary, covered) -> Visit:
    now = timezone.now()
    text = summary.recorded_with(end.outcome, now).to_json()
    visit = Visit.objects.create(
        intervention=current,
        recorded_by=actor,
        recorded_at=now,
        outcome=end.outcome,
        proof=end.proof.kind,
        signer_name=end.proof.signer_name,
        remark=end.proof.remark,
        summary=text,
        continue_reason_kind=end.kind,
        continue_access=end.access,
        continue_reason=end.reason,
    )
    if end.proof.image:
        VisitSignature.objects.create(visit=visit, image=end.proof.image)
    # Exactement ce que le récapitulatif a compté (R1) ; sous le verrou, rien n'a pu changer.
    for model, ids in (
        (TimeEntry, covered.hours),
        (MaterialLine, covered.material),
        (Attachment, covered.photos),
    ):
        if ids and model.objects.filter(pk__in=ids, visit__isnull=True).update(visit=visit) != len(
            ids
        ):
            raise RuntimeError("Lignes du récapitulatif changées sous le verrou.")
    # Empreintes du texte enregistré et de l'image (R2, R16, R17) ; ni nom ni remarque.
    number = Visit.objects.filter(intervention=current).count()
    parts = [
        f"Passage {number}",
        VisitOutcome(end.outcome).label,
        VisitProof(end.proof.kind).label,
        f"récapitulatif SHA-256 {visits.sha256(text)}",
    ]
    if end.proof.image:
        parts.append(f"signature SHA-256 {visits.sha256(end.proof.image)}")
    _journal("visit.record", current, actor, "visit", new=" · ".join(parts))
    return visit
