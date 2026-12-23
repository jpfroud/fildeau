"""Heures supplémentaires notées (lot F6, spec 015, US4, FR-025, FR-026, data-model.md).

Pour soi dans « Mes heures », pour toute personne suivie au bureau. Chaque ajout et chaque
retrait passe la garde des semaines validées (``guard``) et va au journal ; un retrait garde la
ligne, marquée retirée (B-77). La personne est prévenue de ce que le bureau note ou retire pour
elle, jamais de ses propres gestes (lot L6, D-543, FR-041).
"""

from datetime import date, timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.core.audit import record
from apps.core.templatetags.texts import de
from apps.interventions.counted import parse_minutes
from apps.interventions.models import duration_label
from apps.interventions.planning import open_days
from apps.worksites.models import Step, Worksite

from . import days, guard, notify
from .models import MAX_NOTE, OVERTIME_MAX, OVERTIME_STEP, Overtime

DURATION_INVALID = "Durée : de 5 min à 12 h, par 5 minutes."
FUTURE_DAY = "Les heures supplémentaires se notent pour aujourd'hui ou un jour passé."
BEFORE_START = "Ce jour est avant l'entrée en fonction {of_name} : rien n'est enregistré."
NOT_TRACKED = "{name} n'intervient pas sur le terrain : ses heures ne sont pas suivies."
SITE_NOT_THAT_DAY = (
    "Ce chantier n'a pas d'étape {of_name} ce jour-là : choisissez-en un autre, ou aucun."
)
NOTE_TOO_LONG = f"La remarque fait {MAX_NOTE} caractères au plus."
GONE = "Ces heures supplémentaires sont déjà retirées : rien n'a changé."


def parse_duration(text: str) -> int:
    """La durée saisie, en minutes, de 5 min à 12 h par 5 min (``ValidationError`` sinon)."""
    minutes = parse_minutes(
        text, maximum=OVERTIME_MAX, invalid=DURATION_INVALID, step=OVERTIME_STEP
    )
    if minutes is None:
        raise ValidationError(DURATION_INVALID)
    return minutes


def label(entry: Overtime) -> str:
    """« 1 h 30 le 15.12.2026, chantier CH-2026-001 » : le journal et les messages."""
    text = f"{duration_label(entry.minutes)} le {entry.day:%d.%m.%Y}"
    return f"{text}, chantier {entry.worksite.number}" if entry.worksite_id else text


def _steps(person):
    """Étapes gardées de la personne, sur des chantiers non annulés."""
    return Step.objects.filter(
        removed_at__isnull=True, worksite__cancelled_at__isnull=True, team=person
    )


def site_choices(person, day: date) -> list[Worksite]:
    """Chantiers proposés pour ce jour seulement (constat R43-3, D-841) : ceux dont une étape
    gardée de la personne occupe ce jour (jusqu'au jour où elle a été terminée, D-672). Revérifié
    à l'envoi (``allowed_site``)."""
    if day not in open_days(day, day):
        return []
    ids = _steps(person).occupying(day, day)
    return list(Worksite.objects.filter(pk__in=ids.values("worksite_id")).order_by("number"))


def allowed_site(person, worksite: Worksite, day: date) -> bool:
    """Une étape gardée de ce chantier non annulé occupe ce jour (D-271) avec la personne ; plus
    après le jour où elle a été terminée (D-672)."""
    if day not in open_days(day, day):
        return False
    return _steps(person).occupying(day, day).filter(worksite=worksite).exists()


def week_entries(person, monday: date, *, removed: bool = False) -> list[Overtime]:
    """Les heures supplémentaires gardées de sa semaine, avec leur auteur et leur chantier ;
    ``removed`` : aussi celles qui ont été retirées."""
    rows = Overtime.objects.filter(
        worker=person, day__gte=monday, day__lte=monday + timedelta(days=6)
    )
    if not removed:
        rows = rows.filter(removed_at__isnull=True)
    return list(
        rows.select_related("entered_by", "removed_by", "worksite").order_by(
            "day", "created_at", "pk"
        )
    )


def _check_values(person, day: date, minutes: int, worksite, note: str) -> str:
    name = person.display_name
    if not days.tracked(person):
        raise ValidationError(NOT_TRACKED.format(name=name))
    if day > timezone.localdate():
        raise ValidationError(FUTURE_DAY)
    if day < days.first_day(person):
        raise ValidationError(BEFORE_START.format(of_name=de(name)))
    if not OVERTIME_STEP <= minutes <= OVERTIME_MAX or minutes % OVERTIME_STEP:
        raise ValidationError(DURATION_INVALID)
    note = (note or "").strip()
    if len(note) > MAX_NOTE:
        raise ValidationError(NOTE_TOO_LONG)
    if worksite is not None and not allowed_site(person, worksite, day):
        raise ValidationError(SITE_NOT_THAT_DAY.format(of_name=de(name)))
    return note


def _journal(action, entry, actor, *, old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type="overtime",
        object_id=entry.pk,
        field=entry.worker.display_name[:100],
        old_value=old,
        new_value=new,
    )


@transaction.atomic
def add(person, *, actor, day: date, minutes: int, worksite=None, note="") -> Overtime:
    """Note des heures supplémentaires : pour soi (personne suivie), ou par le bureau pour une
    personne suivie. Refusées dans une semaine validée (``guard``)."""
    if actor.pk != person.pk and not actor.allows("office"):
        raise PermissionDenied
    note = _check_values(person, day, minutes, worksite, note)
    guard.check_open([person.pk], [day], actor=actor)
    entry = Overtime.objects.create(
        worker=person,
        day=day,
        minutes=minutes,
        worksite=worksite,
        note=note,
        entered_by=actor,
    )
    _journal("overtime.add", entry, actor, new=label(entry))
    notify.overtime_changed(entry, removed=False, actor=actor)
    return entry


@transaction.atomic
def remove(entry_id: int, *, actor, mine: bool = False) -> bool:
    """Retire des heures supplémentaires : ``mine``, celles que la personne a notées pour
    elle-même (404 sinon) ; sinon le bureau, toutes. Faux si elles sont déjà retirées."""
    found = Overtime.objects.filter(pk=entry_id)
    if mine:
        found = found.filter(worker=actor, entered_by=actor)
    elif not actor.allows("office"):
        raise PermissionDenied
    entry = found.select_related("worker").first()
    if entry is None:
        raise Http404("Heures supplémentaires introuvables.")
    guard.check_open([entry.worker_id], [entry.day], actor=actor)
    entry = (
        Overtime.objects.select_for_update(of=("self",))
        .select_related("worker", "worksite")
        .get(pk=entry.pk)
    )
    if entry.removed_at is not None:
        return False
    entry.removed_at = timezone.now()
    entry.removed_by = actor
    entry.save(update_fields=["removed_at", "removed_by"])
    _journal("overtime.remove", entry, actor, old=label(entry))
    notify.overtime_changed(entry, removed=True, actor=actor)
    return True
