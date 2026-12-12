"""Accueil, « Planifier », « À planifier » et planning de la semaine (US3, D-034).

Les écrans du planning sont réservés au Bureau et à la Direction (FR-005) ; chaque lecture
passe par ``interventions_visible_to``. L'accueil s'adapte au compte : le bureau voit son
résumé et la semaine, l'intervenant son planning (D-031, D-035).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.policies import access_policy

from . import planning, services
from .access import interventions_visible_to
from .forms_planning import PlanForm
from .models import Assignment, Status
from .views import PAGE_SIZE, URGENT_FIRST, visible_intervention

office = access_policy("office")


def with_workers(queryset):
    """Intervenants affectés, dans l'ordre alphabétique, lus en une requête."""
    workers = Assignment.objects.select_related("worker").order_by(
        "worker__last_name", "worker__first_name", "worker__username"
    )
    return queryset.prefetch_related(Prefetch("assignments", queryset=workers))


@access_policy("authenticated")
@require_GET
def home(request):
    user = request.user
    monday = planning.monday_of(planning.today())
    context = {}
    if user.is_office:
        context["summary"] = planning.summary(interventions=interventions_visible_to(user))
        context["week"] = planning.office_week(monday)
    elif user.allows("field"):
        # Intervenant du terrain : son planning, comme sur /mes-interventions/ (D-035).
        context["field_lists"] = planning.worker_lists(user)
    return render(request, "interventions/home.html", context)


@office
@require_GET
def week(request):
    monday = planning.week_from(request.GET.get("semaine"))
    return render(
        request, "interventions/planning/week.html", {"week": planning.office_week(monday)}
    )


@office
@require_GET
def to_plan(request):
    """Demandes « À planifier » : urgentes d'abord, puis les plus anciennes (US3-1)."""
    interventions = with_workers(
        interventions_visible_to(request.user)
        .filter(status=Status.A_PLANIFIER)
        .select_related("location__building")
        .order_by(URGENT_FIRST, "created_at", "pk")
    )
    page = Paginator(interventions, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "interventions/planning/to_plan.html", {"page": page})


def _report(request, intervention, result) -> None:
    """Message après l'enregistrement, puis une alerte par chevauchement (FR-033)."""
    if not result.changed:
        messages.info(request, "Aucune modification.")
        return
    intervention.refresh_from_db()
    if intervention.status == Status.PLANIFIEE:
        messages.success(request, f"Demande {intervention.number} planifiée.")
    elif intervention.status == Status.EN_COURS:
        messages.success(
            request, f"Demande {intervention.number} enregistrée : elle reste « En cours »."
        )
    else:
        missing = []
        if not intervention.appointment:
            missing.append("la date")
        if not intervention.assignments.exists():
            missing.append("un intervenant")
        messages.info(
            request,
            f"Demande {intervention.number} enregistrée : elle reste à planifier, "
            f"il manque {' et '.join(missing)}.",
        )
    for conflict in result.conflicts:
        messages.warning(request, conflict.message())


@office
@require_http_methods(["GET", "POST"])
def plan(request, number):
    """Rendez-vous et intervenants (US3-2 à US3-5, US3-7) ; jamais d'écrasement (FR-047)."""
    intervention = visible_intervention(request, number)
    if intervention.status not in services.PLANNABLE:
        messages.error(request, services.not_plannable_message(intervention))
        return redirect("interventions:detail", number=number)
    form = PlanForm(request.POST or None, intervention=intervention)
    if request.method == "POST" and form.is_valid():
        try:
            result = services.plan_intervention(
                intervention,
                appointment=form.cleaned_data["appointment"],
                workers=form.chosen_workers(),
                version=form.cleaned_data["version"],
                actor=request.user,
            )
        except services.NotPlannableError as error:
            messages.error(request, error.message)
            return redirect("interventions:detail", number=number)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            _report(request, intervention, result)
            return redirect("interventions:detail", number=number)
    return render(
        request, "interventions/planning/plan.html", {"form": form, "intervention": intervention}
    )
