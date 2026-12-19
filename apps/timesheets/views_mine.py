"""« Mes heures » (lot F6, spec 015, FR-009) : la feuille d'heures de la personne seule.

Rien de ce qui est réservé au bureau (FR-021) : ni durée comptée, ni heures facturables, ni
dépassement, ni prix. Une personne qui n'intervient pas sur le terrain : 403 (politique
``field``).
"""

from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.interventions import planning

from . import overtime, pages, views
from .models import Overtime


def _mine_url(monday) -> str:
    return f"{reverse('timesheets:mine')}?semaine={monday:%Y-%m-%d}"


@access_policy("field")
@require_GET
def mine(request):
    """Sa semaine (la semaine en cours par défaut, ``?semaine=``), le mois en cours et ses
    jours de travail."""
    now = timezone.localtime()
    monday = planning.week_from(request.GET.get("semaine"), today=now.date())
    week = pages.person_week(request.user, monday, now=now)
    user = request.user
    # Heures supplémentaires (US4) : il retire celles qu'il a notées lui-même.
    rows = pages.overtime_rows(
        user,
        monday,
        validated=week.validation is not None,
        remove_url=lambda entry: (
            reverse("timesheets:my_overtime_remove", args=[entry.pk])
            if entry.entered_by_id == user.pk
            else ""
        ),
    )
    context = {
        "week": week,
        "overtime": rows,
        "overtime_add": reverse("timesheets:my_overtime_add"),
    }
    return render(request, "timesheets/mine.html", context)


@access_policy("field")
@require_http_methods(["GET", "POST"])
def my_overtime_add(request):
    """Il note ses heures supplémentaires, pour lui seul (FR-025) : une autre personne envoyée
    dans le formulaire est ignorée."""
    return views.overtime_page(
        request,
        request.user,
        action=reverse("timesheets:my_overtime_add"),
        back_url=reverse("timesheets:mine"),
        title="Noter des heures supplémentaires",
        done=_mine_url,
    )


@access_policy("field")
@require_POST
def my_overtime_remove(request, pk):
    """Il retire des heures supplémentaires qu'il a notées lui-même (404 sinon)."""
    entry = get_object_or_404(Overtime, pk=pk, worker=request.user, entered_by=request.user)
    views.removed_message(request, lambda: overtime.remove(entry.pk, actor=request.user, mine=True))
    return redirect(_mine_url(planning.monday_of(entry.day)))
