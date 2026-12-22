"""Ce qu'une personne qui part laisse sur les chantiers (lot L6, spec 010, FR-040, D-540) : les
étapes à faire dont elle est de l'équipe, en retard comprises, puis les chantiers ouverts dont elle
est responsable ou dans l'équipe par défaut."""

from django.urls import reverse
from django.utils import timezone

from apps.accounts.open_work import Group, Item

from .models import Step, Worksite
from .states import step_dates, summary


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


def _open_sites(**whose) -> tuple[Item, ...]:
    """En préparation ou en cours, par nom (une requête) : ni terminé, ni facturé, ni annulé
    (``states.summary``, le seul juge). Le responsable et l'équipe par défaut se changent tous deux
    dans la fiche à modifier."""
    today = timezone.localdate()
    rows = Worksite.objects.filter(cancelled_at__isnull=True, **whose).with_progress(today)
    read = [(site, summary(site, today)) for site in rows.order_by("name", "number")]
    return tuple(
        Item(
            f"{site.number} · {site.name}",
            reverse("worksites:edit", args=[site.number]),
            f"{state.dates} · {state.office_label}",
        )
        for site, state in read
        if state.is_active
    )


def managed(account) -> Group:
    """Les chantiers ouverts dont elle est responsable."""
    items = _open_sites(manager=account)
    return Group(
        "responsable",
        "i-helmet",
        len(items),
        "chantier sous sa responsabilité",
        "chantiers sous sa responsabilité",
        items,
    )


def default_teams(account) -> Group:
    """Les chantiers ouverts où elle est dans l'équipe par défaut, proposée à chaque nouvelle
    étape."""
    items = _open_sites(team=account)
    return Group(
        "equipe",
        "i-helmet",
        len(items),
        "chantier avec son nom dans l'équipe par défaut",
        "chantiers avec son nom dans l'équipe par défaut",
        items,
    )
