"""Affichage des congés : nombres de jours et pastilles d'état (lot F4)."""

from django import template
from django.utils.text import capfirst

from apps.core.templatetags.texts import period_text

from .. import photos
from ..balance import days_label, days_number
from ..employees import employee_of
from ..models import KIND_LABELS, LeaveStatus

register = template.Library()

# Ton de la pastille (classes ``status--…`` du look) pour chaque état d'une demande.
TONES = {
    LeaveStatus.PENDING: "warn",
    LeaveStatus.ACCEPTED: "ok",
    LeaveStatus.REFUSED: "late",
    LeaveStatus.CANCELLED: "off",
    LeaveStatus.WITHDRAWN: "off",
}


@register.filter
def days(value) -> str:
    """« 4,5 jours », « 1,5 jour » ; tiret si rien n'est saisi."""
    return days_label(value)


@register.filter(name="days_number")
def number_of_days(value) -> str:
    """« 4,5 », sans l'unité quand elle vient d'être écrite."""
    return days_number(value)


@register.filter
def photo_url(user) -> str:
    """L'adresse protégée de la photo de sa fiche ; vide sans photo ou pour un sous-traitant."""
    return "" if user.is_subcontractor else photos.url(employee_of(user))


@register.filter
def leave_tone(leave) -> str:
    return TONES.get(leave.status, "off")


@register.filter
def leave_kind(leave) -> str:
    """« Vacances » ou « Congé spécial » (D-202)."""
    return KIND_LABELS.get(leave.kind, leave.get_kind_display())


@register.filter
def leave_when(leave) -> str:
    """« Du 21.12.2026 au 03.01.2027 » ou « Le 21.12.2026 », avec le moment si ce n'est pas la
    journée entière."""
    text = capfirst(period_text(leave.start_date, leave.end_date))
    if leave.period != "journee":
        text += f", {leave.get_period_display().lower()}"
    return text
