"""« Mes heures » (lot F6, spec 015, FR-009) : la feuille d'heures de la personne seule.

Rien de ce qui est réservé au bureau (FR-021) : ni durée comptée, ni heures facturables, ni
dépassement, ni prix. Une personne qui n'intervient pas sur le terrain : 403 (politique
``field``).
"""

from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy
from apps.interventions import planning

from . import pages


@access_policy("field")
@require_GET
def mine(request):
    """Sa semaine (la semaine en cours par défaut, ``?semaine=``), le mois en cours et ses
    jours de travail."""
    now = timezone.localtime()
    monday = planning.week_from(request.GET.get("semaine"), today=now.date())
    week = pages.person_week(request.user, monday, now=now)
    return render(request, "timesheets/mine.html", {"week": week})
