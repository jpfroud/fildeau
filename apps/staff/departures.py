"""Départ d'un employé (spec 010, US12, D-868) : son dernier jour, et son accès qui se ferme après.

La date est sur le compte (``User.last_day``), là où l'accès se contrôle à chaque requête : le
lendemain à 0 h, heure suisse, tout est fermé, sans attendre une tâche de nuit. ``close_ended``, la
nuit, désactive ensuite le compte pour que tout le reste suive (photo, appareils, listes).

Rien n'est effacé : interventions, heures, congés, documents et fiches de salaire gardent son nom,
et la conservation (D-423) se compte depuis le lendemain du dernier jour.
"""

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import LAST_DIRECTION, is_last_direction, lock_departures
from apps.core.audit import record

from .employees import check_direction, employee_of

# Un départ se note au plus un an d'avance : au-delà, c'est une faute de frappe.
MAX_AHEAD = timedelta(days=366)
OWN_ACCOUNT = "Vous ne pouvez pas archiver votre propre fiche : demandez à une autre Direction."
CHANGED = (
    "La date de sortie a changé depuis que vous avez ouvert la page : rien n'est modifié. "
    "Vérifiez-la sur la fiche."
)


def _locked(user, actor):
    """L'employé relu sous verrou, pour une Direction qui l'est encore à cet instant : deux
    personnes qui s'archivent l'une l'autre ne passent pas toutes les deux."""
    check_direction(actor)
    lock_departures(user.pk)
    accounts = get_user_model().objects
    check_direction(accounts.filter(pk=actor.pk).first())
    person = accounts.staff().filter(pk=user.pk).select_related("employee").first()
    if person is None:  # un sous-traitant a sa fin d'accès (D-303)
        raise PermissionDenied
    if person.pk == actor.pk:
        raise ValidationError(OWN_ACCOUNT)
    return person


def _check_day(person, last_day: date) -> None:
    start = employee_of(person).start_date
    first = start or timezone.localdate(person.date_joined)
    if last_day < first:
        raise ValidationError(
            f"Cette date est avant son entrée en fonction, le {first:%d.%m.%Y}."
            if start
            else f"Cette date est avant la création de son compte, le {first:%d.%m.%Y}. Notez "
            "d'abord son entrée en fonction dans « Modifier la fiche »."
        )
    latest = timezone.localdate() + MAX_AHEAD
    if last_day > latest:
        raise ValidationError(f"Choisissez une date jusqu'au {latest:%d.%m.%Y}.")


def _journal(action: str, person, actor, *, old="", new="", field="last_day") -> None:
    record(
        action,
        actor=actor,
        object_type="account",
        object_id=person.pk,
        field=field,
        old_value=old,
        new_value=new,
    )


@transaction.atomic
def archive(user, last_day: date, *, actor, cut_now: bool = False) -> bool:
    """Note le dernier jour d'un employé, ou le change (Direction). Un jour passé, ou ``cut_now`` :
    le compte est fermé tout de suite, ses sessions et ses appareils avec. Sinon il reste ouvert
    jusqu'à la fin de ce jour ; rouvert par une date à venir, sans les sessions d'avant (D-881).
    Faux si rien n'a changé."""
    person = _locked(user, actor)
    _check_day(person, last_day)
    if is_last_direction(person):
        raise ValidationError(LAST_DIRECTION)
    stays_open = last_day >= timezone.localdate() and not cut_now
    before, was_active, was_here = person.last_day, person.is_active, person.still_here()
    if (before, was_active) == (last_day, stays_open):
        return False
    person.last_day, person.is_active = last_day, stays_open
    if stays_open and was_here:
        person.save(update_fields=["last_day", "is_active"])
    else:
        person.close_sessions("last_day", "is_active")
    if before != last_day:
        _journal(
            "employee.departure" if before else "employee.archive",
            person,
            actor,
            old=before.isoformat() if before else "",
            new=last_day.isoformat(),
        )
    if was_active != stays_open:
        action = "account.reactivate" if stays_open else "account.deactivate"
        _journal(action, person, actor, field="")
    return True


def told(person) -> str:
    """Ce qui vient d'être fait, pour la personne qui l'a fait."""
    name, day = person.display_name, f"{person.last_day:%d.%m.%Y}"
    if person.still_here():
        return (
            f"Départ noté : {name} garde son accès jusqu'au {day} compris, puis il se ferme tout "
            "seul."
        )
    return f"Départ noté au {day} : l'accès de {name} est fermé. Son historique est gardé."


@transaction.atomic
def reinstate(user, *, actor, seen: str | None = None) -> bool:
    """Retire la date de sortie et rouvre le compte (Direction). ``seen`` : la date que montrait la
    page de confirmation ; une autre depuis, rien ne change. Faux s'il n'y avait pas de date."""
    person = _locked(user, actor)
    if person.last_day is None:
        return False
    before = person.last_day.isoformat()
    if seen is not None and seen != before:
        raise ValidationError(CHANGED)
    was_here = person.still_here()
    person.last_day, person.is_active = None, True
    if was_here:
        person.save(update_fields=["last_day", "is_active"])
    else:
        # Une session restée ouverte depuis le départ ne se rouvre pas avec le compte.
        person.close_sessions("last_day", "is_active")
    _journal("employee.reinstate", person, actor, old=before)
    return True


@transaction.atomic
def close_ended(today: date) -> int:
    """La nuit : désactive les comptes dont le dernier jour est passé ; combien l'ont été. Au
    journal, sans auteur."""
    ended = get_user_model().objects.filter(is_active=True, last_day__lt=today).order_by("pk")
    count = 0
    for person in ended.select_for_update(of=("self",)):
        person.is_active = False
        person.close_sessions("is_active")
        _journal("account.deactivate", person, None, new=person.last_day.isoformat())
        count += 1
    return count
