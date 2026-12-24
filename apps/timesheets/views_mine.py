"""« Mes heures » (lot F6, spec 015, FR-009) : la feuille d'heures de la personne seule.

Rien de ce qui est réservé au bureau (FR-021) : ni durée comptée, ni heures facturables, ni
dépassement, ni prix. Une personne qui n'intervient pas sur le terrain : 403 (politique
``field``).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.interventions import agenda, planning

from . import corrections, overtime, pages, views
from .forms import CorrectionForm
from .models import CorrectionRequest, Overtime

# Ses demandes dans « Mes heures » : les plus récentes (les autres restent au journal).
MY_REQUESTS = 10


def _mine_url(monday) -> str:
    return f"{reverse('timesheets:mine')}?semaine={monday:%Y-%m-%d}"


@access_policy("field")
@require_GET
def mine(request):
    """Sa semaine (la semaine en cours par défaut, ``?semaine=``), le mois choisi (``?mois=``,
    sinon celui de la semaine montrée : R44-6) et ses jours de travail."""
    now = timezone.localtime()
    monday = planning.week_from(request.GET.get("semaine"), today=now.date())
    month = agenda.month_from(request.GET.get("mois"), today=pages.month_shown(monday, now.date()))
    week = pages.person_week(request.user, monday, viewer=request.user, now=now, month=month)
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
    # En attente d'abord : le lien « Demande en attente » d'un jour les trouve toujours (R42-5).
    found = views.pending_first(CorrectionRequest.objects.filter(worker=user))
    requests = [
        pages.request_row(
            item,
            withdraw_url=reverse("timesheets:my_request_withdraw", args=[item.pk]),
        )
        for item in found[:MY_REQUESTS]
    ]
    context = {
        "week": week,
        "overtime": rows,
        "timer": pages.running_timer(user, viewer=user, now=now),
        "overtime_add": views.day_url(reverse("timesheets:my_overtime_add"), monday, week.today),
        "requests": requests,
        "request_url": reverse("timesheets:my_request_new"),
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
        back_url=views.back_week("timesheets:mine", request),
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


@access_policy("field")
@require_http_methods(["GET", "POST"])
def my_request_new(request):
    """Il demande une correction pour un de ses jours (FR-028), même dans une semaine validée ;
    la Direction est notifiée."""
    now = timezone.localtime()
    form = CorrectionForm(request.POST or None)
    day = views.form_day(request, now.date())
    form.initial["day"] = day
    if request.method == "POST" and form.is_valid():
        try:
            item = corrections.create(
                request.user, day=form.cleaned_data["day"], message=form.cleaned_data["message"]
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(
                request,
                f"Demande de correction du {item.day:%d.%m.%Y} envoyée à la Direction.",
            )
            return redirect(_mine_url(planning.monday_of(item.day)))
    context = {
        "form": form,
        "counted": pages.day_view(request.user, day, viewer=request.user, now=now),
        "timer": pages.running_timer(request.user, viewer=request.user, now=now),
        "back_url": views.back_week("timesheets:mine", request),
    }
    return render(request, "timesheets/request_form.html", context)


@access_policy("field")
@require_POST
def my_request_withdraw(request, pk):
    """Il retire sa demande tant qu'elle est en attente (404 pour celle d'un autre)."""
    item = get_object_or_404(CorrectionRequest, pk=pk, worker=request.user)
    if corrections.withdraw(item.pk, actor=request.user):
        messages.success(request, "Demande de correction retirée.")
    else:
        messages.info(request, corrections.NOT_PENDING)
    return redirect(_mine_url(planning.monday_of(item.day)))
