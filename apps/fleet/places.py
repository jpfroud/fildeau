"""Lieux du jour de la carte (lot F12, spec 019, research.md R6, FR-002 à FR-007).

Le planning de l'équipe dit ce que le jour montre (``planning.team_day``) ; ce module en fait des
lieux : un par intervention, même avec deux intervenants, et un par étape de chantier, avec les
intervenants de son équipe montrés ce jour-là. Leurs identifiants (``lieu-i-<numéro>``,
``lieu-s-<étape>``) sont seuls à partir dans les données de la carte, avec des coordonnées :
la page porte le texte (contracts/routes.md, TM-078). Lectures : celles du planning du jour,
plus une pour les étapes et leurs immeubles ; leur nombre ne dépend pas du nombre de lieux.
"""

from dataclasses import dataclass
from datetime import date

from django.urls import reverse
from django.utils.text import capfirst

from apps.directory.models import Building
from apps.interventions import planning
from apps.interventions.appointments import Appointment
from apps.interventions.colors import short_name
from apps.interventions.templatetags.intervention_ui import TONES
from apps.worksites import states
from apps.worksites.models import Step
from apps.worksites.sheets import STEP_TONES

# Plage écrite pour une étape « Toute la journée » (FR-003) ; une autre écrit son moment
# (spec 024, FR-010).
WHOLE_DAY = "Journée"


@dataclass(frozen=True)
class Place:
    """Un lieu du jour (FR-003) : ce que la liste écrit et ce que la carte place."""

    id: str  # « lieu-i-<numéro> » (intervention) ou « lieu-s-<étape> » (étape de chantier)
    building: Building  # adresse écrite et convertie en coordonnées (clé normalisée)
    when: str  # « Matin », « 07:30–12:00 »… ou « Journée » (majuscule en tête)
    title: str  # titre de l'intervention, ou « Chantier <nom> – <étape> »
    workers: tuple[str, ...]  # intervenants prévus, « Tom T. », dans l'ordre alphabétique
    state: str  # état en mots
    url: str  # fiche de l'intervention ou du chantier
    order: tuple  # début (minutes), puis numéro ; les étapes « Toute la journée » en tête
    tone: str = ""  # teinte de la pastille, celle des listes du planning et des chantiers

    @property
    def address(self) -> str:
        """« Rue des Essais 12, 1000 Exempleville »."""
        return str(self.building)

    @property
    def key(self) -> str:
        """Clé normalisée de l'adresse : un repère par adresse (FR-004)."""
        return self.building.normalized_key

    @property
    def is_step(self) -> bool:
        return self.id.startswith("lieu-s-")


def _names(workers) -> tuple[str, ...]:
    people = {worker.pk: worker for worker in workers}.values()
    ordered = sorted(people, key=lambda worker: (short_name(worker).casefold(), worker.username))
    return tuple(short_name(worker) for worker in ordered)


def _intervention(intervention, workers) -> Place:
    appointment = Appointment.of(intervention)
    start, end = appointment.minutes()
    return Place(
        id=f"lieu-i-{intervention.number}",
        building=intervention.location.building,
        when=capfirst(appointment.when()),
        title=intervention.title,
        workers=_names(workers),
        state=intervention.get_status_display(),
        url=reverse("interventions:detail", args=[intervention.number]),
        order=(start, end, intervention.number),
        tone=TONES.get(intervention.status, ""),
    )


def _step(step: Step, span, workers, day: date) -> Place:
    # Moment de l'étape (spec 024, FR-010) : écrit, et rangé dans la journée comme un rendez-vous ;
    # « Toute la journée » en tête.
    moment = span.moment
    start, end = (0, -1) if moment.all_day else moment.minutes()
    state = states.step_state(
        done=step.done_at is not None,
        start_date=step.start_date,
        end_date=step.end_date,
        today=day,
    )
    return Place(
        id=f"lieu-s-{step.pk}",
        building=step.worksite.building,
        when=moment.when or WHOLE_DAY,
        title=span.title,
        workers=_names(workers),
        state=states.STEP_LABELS[state],
        url=span.url,
        order=(start, end, f"{span.number}-{step.pk:012d}"),
        tone=f"status--{STEP_TONES[state]}",
    )


def today(day: date) -> list[Place]:
    """Les lieux que le planning de l'équipe montre ce jour-là, dans l'ordre des heures."""
    found = planning.team_day(day, today=day)
    interventions: dict[int, tuple] = {}
    for assignment in found.assignments:
        _, workers = interventions.setdefault(
            assignment.intervention_id, (assignment.intervention, [])
        )
        workers.append(assignment.worker)
    spans: dict[int, tuple] = {}
    for span in found.spans:
        spans.setdefault(span.key, (span, []))[1].append(span.worker)
    places = [_intervention(item, workers) for item, workers in interventions.values()]
    if spans:
        steps = Step.objects.filter(pk__in=spans).select_related("worksite__building")
        places += [_step(step, *spans[step.pk], day) for step in steps]
    return sorted(places, key=lambda place: place.order)
