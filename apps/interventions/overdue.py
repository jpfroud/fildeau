"""Rendez-vous passé (N-B1, décision 24 du plan commun, D-440) et visite d'entretien en retard
(R08-10, D-780, plus bas).

Une intervention « Planifiée » ou « En cours » dont le dernier jour du rendez-vous est avant
aujourd'hui (heure de Genève) : le travail est à finir ou à replanifier. Un seul calcul pour les
listes, la fiche, le filtre « État » du suivi et le nombre du tableau de bord (lot L4b) : la
condition de base de données et le contrôle d'une intervention donnent toujours le même résultat.
"""

from datetime import date
from urllib.parse import urlencode

from django.db.models import Case, DateField, F, Q, When
from django.urls import reverse

from . import planning
from .models import Kind, Status

# Valeur du filtre « État » du suivi (``/suivi/?etat=date_passee``) et libellé de la pastille.
STATE = "date_passee"
LABEL = "Date passée"
STATUSES = (Status.PLANIFIEE, Status.EN_COURS)


def condition(today: date | None = None) -> Q:
    """Condition de base de données : même règle que ``is_overdue``."""
    return Q(status__in=STATUSES, appointment_end_date__lt=today or planning.today())


def is_overdue(intervention, today: date | None = None) -> bool:
    end = intervention.appointment_end_date
    return intervention.status in STATUSES and end is not None and end < (today or planning.today())


def of(queryset, today: date | None = None):
    """Les interventions de ``queryset`` dont la date est passée (le nombre du tableau de bord)."""
    return queryset.filter(condition(today))


def list_url() -> str:
    """Le suivi filtré sur « Date passée » : le lien du nombre du tableau de bord."""
    return f"{reverse('billing:tracking')}?{urlencode({'etat': STATE})}"


# Visite d'entretien en retard : sa demande attend encore dans « À planifier » alors que son
# échéance est passée. Planifiée, elle suit la règle de toutes, son rendez-vous (« Date passée »).


def late_visit(today: date | None = None) -> Q:
    """Condition de base de données : même règle que ``is_late_visit``."""
    return Q(
        kind=Kind.ENTRETIEN,
        status=Status.A_PLANIFIER,
        due_date__lt=today or planning.today(),
    )


def is_late_visit(intervention, today: date | None = None) -> bool:
    due = intervention.due_date
    return (
        intervention.is_maintenance
        and intervention.status == Status.A_PLANIFIER
        and due is not None
        and due < (today or planning.today())
    )


def late_visits_first():
    """Ordre d'« À planifier » : les visites en retard, la plus ancienne échéance en tête."""
    late = Case(When(late_visit(), then=F("due_date")), output_field=DateField())
    return late.asc(nulls_last=True)
