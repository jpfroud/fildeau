"""Étapes de chantier encore au nom d'une personne qui part (lot L6, spec 010, FR-040, D-540) :
les étapes à faire dont elle est de l'équipe, en retard comprises."""

from django.urls import reverse

from apps.accounts.open_work import Group, Item

from .models import Step
from .states import step_dates


def steps(account) -> Group:
    """Ni terminée, ni retirée, ni d'un chantier annulé (une requête)."""
    rows = (
        Step.objects.active()
        .filter(team=account, done_at__isnull=True, worksite__cancelled_at__isnull=True)
        .select_related("worksite")
        .in_order()
    )
    items = tuple(
        Item(
            f"{step.worksite.name} · {step.label}",
            reverse("worksites:step_edit", args=[step.worksite.number, step.pk]),
            step_dates(step.start_date, step.end_date),
        )
        for step in rows
    )
    return Group("etapes", "i-helmet", len(items), "étape de chantier", "étapes de chantier", items)
