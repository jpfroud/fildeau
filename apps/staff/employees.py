"""Fiches des employés : lecture tolérante, modification par la Direction (FR-001, FR-005).

Tout compte est un employé (spec, Assumptions). Une fiche manquante (compte créé par l'ancienne
version pendant un déploiement) se lit vide et naît à la première modification. Le journal
note les champs changés, sans la valeur du téléphone ni de l'e-mail.
"""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.core.audit import record

from .models import Employee

# Champs de la fiche modifiables, dans l'ordre du formulaire.
FIELDS = ("job_title", "work_phone", "work_email", "start_date", "activity_rate")
# Valeurs jamais écrites au journal (seul le changement est noté).
PRIVATE = frozenset({"work_phone", "work_email"})


def employee_of(user) -> Employee:
    """Fiche du compte ; une fiche vide non enregistrée si elle manque (FR-001)."""
    try:
        return user.employee
    except Employee.DoesNotExist:
        return Employee(user=user)


def check_direction(actor) -> None:
    """Le service refuse lui-même tout compte qui n'est pas de la Direction."""
    if not (actor is not None and actor.is_authenticated and actor.allows("direction")):
        raise PermissionDenied


@transaction.atomic
def save_employee(user, values: dict, *, actor) -> list[str]:
    """Enregistre les champs de la fiche ; rend les noms des champs changés (au journal)."""
    check_direction(actor)
    employee, _ = Employee.objects.select_for_update().get_or_create(user=user)
    changed = []
    for name in FIELDS:
        old, new = getattr(employee, name), values.get(name, getattr(employee, name))
        if old != new:
            setattr(employee, name, new)
            changed.append(name)
            record(
                "employee.update",
                actor=actor,
                object_type="account",
                object_id=user.pk,
                field=name,
                old_value="" if name in PRIVATE else old,
                new_value="" if name in PRIVATE else new,
            )
    if changed:
        employee.full_clean()
        employee.save(update_fields=changed)
    return changed
