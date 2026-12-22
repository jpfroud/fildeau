"""Corrections du bureau : heures, matériel et compte rendu (US5-4, FR-044, D-047, D-048).

Mêmes contrôles qu'au terrain (D-036, D-037), à tout statut. Chaque correction suit le même
ordre, dans une transaction :

1. seul un compte du bureau corrige : le service refuse lui-même les autres ;
2. l'intervention est verrouillée ; une ligne d'une autre intervention répond 404, une ligne
   déjà retirée ou corrigée est signalée, sans rien changer ;
3. si l'intervention a changé depuis l'ouverture de l'écran, rien n'est enregistré (D-048) ;
4. la valeur est contrôlée, écrite et journalisée (avant, après), et la version augmentée.

Corriger une ligne la marque retirée et la remplace par une nouvelle, en une seule entrée de
journal ; rien n'est jamais supprimé. Le bureau ne change pas le statut en corrigeant.

Heures : la personne est prévenue de chaque changement après l'enregistrement, sauf des siens
(lot L6, D-543, ``timekeeping.changed``).

Lignes couvertes par un passage signé (F1, FR-016, R13) : la nouvelle ligne reprend le passage
de l'ancienne ; le passage n'est jamais écrit, sa marque « corrigé par le bureau après la
signature » se calcule à la lecture (``visits.corrections``) d'après la ligne retirée.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone

from apps.core.audit import record

from . import breaks, fieldwork, timekeeping
from .access import check_office
from .models import Intervention, MaterialLine, Status, TimeEntry, duration_label
from .planning import name_order
from .services import StaleVersionError

STALE_CORRECTION = (
    "Cette intervention a changé pendant que vous la corrigiez : rien n'est enregistré. Voici "
    "son état actuel ; votre saisie est gardée. Vérifiez, puis renvoyez si elle est toujours juste."
)
HOURS_GONE = "Ces heures ont été retirées ou corrigées entre-temps : rien n'est changé."
MATERIAL_GONE = "Ce matériel a été retiré ou corrigé entre-temps : rien n'est changé."
BEXIO_REMINDER = "Cette intervention est facturée : corrigez aussi la facture dans bexio."


class LineGoneError(ValidationError):
    """La ligne a été retirée ou corrigée entre-temps : rien n'est changé (D-048)."""


def _journal(action, current, actor, field, old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type="intervention",
        object_id=current.pk,
        field=field[:100],
        old_value=old,
        new_value=new,
    )


def _locked(intervention, actor) -> Intervention:
    check_office(actor)
    return Intervention.objects.select_for_update().get(pk=intervention.pk)


def _check_version(current, version) -> None:
    if current.version != version:
        raise StaleVersionError(STALE_CORRECTION)


def _bump(current, *fields) -> None:
    current.version += 1
    current.save(update_fields=["version", "updated_at", *fields])


def _line(model, current, line_id, gone):
    line = model.objects.select_for_update().filter(pk=line_id, intervention=current).first()
    if line is None:
        raise Http404("Ligne introuvable.")
    if line.is_removed:
        raise LineGoneError(gone)
    return line


def _remove(line, actor) -> None:
    line.removed_at = timezone.now()
    line.removed_by = actor
    line.save(update_fields=["removed_at", "removed_by"])


# Heures -------------------------------------------------------------------------------------


def eligible_workers(intervention) -> list:
    """Intervenants affectés, ou qui ont déjà des heures ici, comptes désactivés compris."""
    users = (
        get_user_model()
        .objects.filter(
            Q(assignments__intervention=intervention) | Q(time_entries__intervention=intervention)
        )
        .distinct()
    )
    return sorted(users, key=name_order)


def _locked_worker(current, worker):
    """Intervenant de cette intervention, verrouillé comme au terrain (D-036)."""
    if worker is None or worker.pk not in {user.pk for user in eligible_workers(current)}:
        name = worker.display_name if worker is not None else "Cette personne"
        raise ValidationError(
            f"{name} n'est pas un intervenant de cette intervention : rien n'est enregistré."
        )
    return get_user_model().objects.select_for_update().get(pk=worker.pk)


@transaction.atomic
def add_hours(
    intervention,
    *,
    actor,
    version,
    worker,
    day,
    start_time=None,
    end_time=None,
    duration_minutes=None,
    outside_hours=False,
    remove_break=False,
) -> TimeEntry:
    """Heures ajoutées par le bureau (D-047) ; ``remove_break`` : la pause de midi comprise
    en est retirée, deux lignes (recette R10-6). Rend la première ligne."""
    current = _locked(intervention, actor)
    _check_version(current, version)
    minutes = fieldwork._minutes(start_time, end_time, duration_minutes, outside_hours)
    fieldwork._check_day(current, day)
    worker = _locked_worker(current, worker)
    timekeeping.check_open([worker.pk], [day], actor=actor)
    parts = breaks.pieces(day, start_time, end_time, remove_break)
    if len(parts) == 1:
        fieldwork._check_worker_day(worker, day, start_time, end_time, minutes)
    entries = []
    for start, end in parts:
        if len(parts) > 1:
            fieldwork._check_worker_day(
                worker, day, start, end, fieldwork._minutes(start, end, None)
            )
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
    _bump(current)
    timekeeping.changed(worker.pk, [day], timekeeping.ADDED, actor=actor)
    return entries[0]


@transaction.atomic
def correct_hours(
    intervention,
    entry_id,
    *,
    actor,
    version,
    day,
    start_time=None,
    end_time=None,
    duration_minutes=None,
    outside_hours=False,
    remove_break=False,
) -> TimeEntry | None:
    """Nouvelle ligne à la place de l'ancienne, marquée retirée ; None si rien ne change (la
    marque « en dehors des heures » comprise, lot F6). ``remove_break`` : la pause de midi
    comprise en est retirée, deux lignes à la place de l'ancienne (recette R10-6)."""
    current = _locked(intervention, actor)
    old = _line(TimeEntry, current, entry_id, HOURS_GONE)
    _check_version(current, version)
    minutes = fieldwork._minutes(start_time, end_time, duration_minutes, outside_hours)
    duration = None if start_time is not None else duration_minutes
    outside_hours = bool(outside_hours)
    # Mêmes heures, pause retirée : la ligne se coupe en deux, ce n'est pas « rien ne change ».
    parts = breaks.pieces(day, start_time, end_time, remove_break)
    if len(parts) == 1 and (
        old.day,
        old.start_time,
        old.end_time,
        old.duration_minutes,
        old.outside_hours,
    ) == (day, start_time, end_time, duration, outside_hours):
        return None
    fieldwork._check_day(current, day)
    worker = get_user_model().objects.select_for_update().get(pk=old.worker_id)
    # L'ancien jour et le nouveau : déplacer une heure hors d'une semaine validée, ou vers elle,
    # est refusé (lot F6, FR-014).
    timekeeping.check_open([worker.pk], [old.day, day], actor=actor)
    if len(parts) == 1:
        fieldwork._check_worker_day(worker, day, start_time, end_time, minutes, exclude=old.pk)
    _remove(old, actor)
    added = []
    for start, end in parts:
        if len(parts) > 1:
            part = fieldwork._minutes(start, end, None)
            fieldwork._check_worker_day(worker, day, start, end, part, exclude=old.pk)
        added.append(
            TimeEntry.objects.create(
                intervention=current,
                worker=worker,
                day=day,
                start_time=start,
                end_time=end,
                duration_minutes=duration,
                outside_hours=outside_hours,
                entered_by=actor,
                visit_id=old.visit_id,
            )
        )
    new = added[0]
    labels = " et ".join(entry.label for entry in added)
    _journal("time_entry.update", current, actor, worker.display_name, old.label, labels)
    _bump(current)
    timekeeping.changed(worker.pk, [old.day, day], timekeeping.CORRECTED, actor=actor)
    return new


@transaction.atomic
def remove_hours(intervention, entry_id, *, actor, version) -> None:
    current = _locked(intervention, actor)
    entry = _line(TimeEntry, current, entry_id, HOURS_GONE)
    _check_version(current, version)
    timekeeping.check_open([entry.worker_id], [entry.day], actor=actor)
    _remove(entry, actor)
    _journal("time_entry.remove", current, actor, entry.worker.display_name, old=entry.label)
    _bump(current)
    timekeeping.changed(entry.worker_id, [entry.day], timekeeping.REMOVED, actor=actor)


# Durée comptée et chronomètre (lot F6, D-262, D-263, research.md R4, R5) ---------------------

INVOICED_COUNTED = "Cette intervention est facturée : sa durée comptée ne change plus."


@transaction.atomic
def set_counted(intervention, *, actor, version, minutes) -> bool:
    """Durée comptée d'un dépannage, déplacement compris (Bureau ou Direction) ; None l'efface.
    Faux si rien ne change. Refusée une fois l'intervention facturée ; au journal."""
    current = _locked(intervention, actor)
    _check_version(current, version)
    if current.status == Status.FACTUREE:
        raise ValidationError(INVOICED_COUNTED)
    if current.counted_minutes == minutes:
        return False
    old = current.counted_minutes
    current.counted_minutes = minutes
    _bump(current, "counted_minutes")
    _journal(
        "intervention.counted",
        current,
        actor,
        "counted_minutes",
        duration_label(old) if old else "",
        duration_label(minutes) if minutes else "",
    )
    return True


@transaction.atomic
def stop_timer(intervention, *, actor, timer) -> bool:
    """« Arrêter le chronomètre » depuis la fiche du bureau, sans heures (lot F6, R4) ; faux
    si le démarrage ne tourne plus."""
    current = _locked(intervention, actor)
    return fieldwork._stop(current, actor, timer)


# Matériel -----------------------------------------------------------------------------------


@transaction.atomic
def add_material(intervention, *, actor, version, quantity, unit, label) -> MaterialLine:
    current = _locked(intervention, actor)
    _check_version(current, version)
    quantity, unit, label = fieldwork._check_material(quantity, unit, label)
    line = MaterialLine.objects.create(
        intervention=current, quantity=quantity, unit=unit, label=label, added_by=actor
    )
    _journal("material.add", current, actor, label, new=str(line))
    _bump(current)
    return line


@transaction.atomic
def correct_material(
    intervention, line_id, *, actor, version, quantity, unit, label
) -> MaterialLine | None:
    """Nouvelle ligne à la place de l'ancienne, marquée retirée ; None si rien ne change."""
    current = _locked(intervention, actor)
    old = _line(MaterialLine, current, line_id, MATERIAL_GONE)
    _check_version(current, version)
    quantity, unit, label = fieldwork._check_material(quantity, unit, label)
    if (old.quantity, old.unit, old.label) == (quantity, unit, label):
        return None
    _remove(old, actor)
    new = MaterialLine.objects.create(
        intervention=current,
        quantity=quantity,
        unit=unit,
        label=label,
        added_by=actor,
        visit_id=old.visit_id,
    )
    _journal("material.update", current, actor, old.label, str(old), str(new))
    _bump(current)
    return new


@transaction.atomic
def remove_material(intervention, line_id, *, actor, version) -> None:
    current = _locked(intervention, actor)
    line = _line(MaterialLine, current, line_id, MATERIAL_GONE)
    _check_version(current, version)
    _remove(line, actor)
    _journal("material.remove", current, actor, line.label, old=str(line))
    _bump(current)


# Compte rendu -------------------------------------------------------------------------------


@transaction.atomic
def save_report(intervention, *, actor, version, text) -> bool:
    """Compte rendu corrigé par le bureau ; faux s'il est inchangé."""
    current = _locked(intervention, actor)
    _check_version(current, version)
    text = fieldwork.clean_report(text)
    if len(text) > fieldwork.MAX_REPORT:
        raise ValidationError(f"Le compte rendu fait {fieldwork.MAX_REPORT} caractères au plus.")
    if text == current.report:
        return False
    before = current.report
    current.report = text
    current.report_updated_at = timezone.now()
    current.report_updated_by = actor
    _bump(current, "report", "report_updated_at", "report_updated_by")
    _journal("intervention.update", current, actor, "report", before, text)
    return True
