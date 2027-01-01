"""Demandes de congé en attente d'une personne qui part (lot L6, spec 010, FR-040, D-540)."""

from django.urls import reverse

from apps.accounts.open_work import Group, Item

from .models import LeaveRequest, LeaveStatus
from .templatetags.staff_ui import leave_kind, leave_when


def _items(account, rows) -> tuple[Item, ...]:
    page = reverse("staff:employee_leave", args=[account.pk])
    return tuple(Item(leave_kind(leave), page, leave_when(leave)) for leave in rows)


def leaves_after(account) -> Group | None:
    """Ses congés acceptés qui finissent après sa date de sortie (D-886) : à retirer ou à
    raccourcir, sinon ils comptent encore dans son solde et au planning."""
    if account.last_day is None:
        return None
    rows = LeaveRequest.objects.filter(
        employee=account, status=LeaveStatus.ACCEPTED, end_date__gt=account.last_day
    ).order_by("start_date", "pk")
    items = _items(account, rows)
    return Group(
        "conges-apres",
        "i-plane",
        len(items),
        "congé accepté après son départ",
        "congés acceptés après son départ",
        items,
    )


def waiting_leaves(account) -> Group:
    """Ses demandes qui attendent une réponse de la Direction (une requête)."""
    rows = LeaveRequest.objects.filter(employee=account, status=LeaveStatus.PENDING).order_by(
        "start_date", "pk"
    )
    items = _items(account, rows)
    return Group(
        "conges",
        "i-plane",
        len(items),
        "demande de congé en attente",
        "demandes de congé en attente",
        items,
    )
