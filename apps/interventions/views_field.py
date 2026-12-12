"""Écrans de l'intervenant : « Mon planning » et la fiche d'une intervention (D-031).

Lecture seule en L2 ; les saisies du terrain arrivent en L3 sur les mêmes adresses. Seules
les interventions affectées et planifiées s'ouvrent (``interventions_assigned_to``), même pour
un compte du bureau qui intervient aussi sur le terrain. Rien de la facturation n'y figure :
ni demandeur, ni destinataire de la facture, ni référence du bon, ni statut de facturation.
"""

from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy

from . import planning
from .access import interventions_assigned_to
from .views_planning import with_workers

field = access_policy("field")


@field
@require_GET
def my_planning(request):
    monday = planning.week_from(request.GET.get("semaine"))
    week = planning.worker_week(request.user, monday)
    return render(request, "interventions/field/planning.html", {"field_week": week})


@field
@require_GET
def detail(request, number):
    queryset = with_workers(
        interventions_assigned_to(request.user).select_related(
            "location__building", "onsite_contact"
        )
    )
    intervention = get_object_or_404(queryset, number=number)
    files = intervention.attachments.filter(visible_to_field=True, removed_at__isnull=True)
    context = {"intervention": intervention, "files": files}
    return render(request, "interventions/field/detail.html", context)
