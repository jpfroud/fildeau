"""Demandes de congé en attente d'une personne qui part (lot L6, spec 010, FR-040, D-540)."""

from django.urls import reverse

from apps.accounts.open_work import Group, Item

from .models import LeaveRequest, LeaveStatus
from .templatetags.staff_ui import leave_kind, leave_when


def waiting_leaves(account) -> Group:
    """Ses demandes qui attendent une réponse de la Direction (une requête)."""
    rows = LeaveRequest.objects.filter(employee=account, status=LeaveStatus.PENDING).order_by(
        "start_date", "pk"
    )
    page = reverse("staff:employee_leave", args=[account.pk])
    items = tuple(Item(leave_kind(leave), page, leave_when(leave)) for leave in rows)
    return Group(
        "conges",
        "i-plane",
        len(items),
        "demande de congé en attente",
        "demandes de congé en attente",
        items,
    )
