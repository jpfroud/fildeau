"""Travaux prévus d'une personne entre deux dates (recette R46-1, R28-7, R46-4 ; D-648, D-649).

``planned_work`` lit en une fois, pour plusieurs personnes, leurs interventions planifiées ou en
cours, leurs rendez-vous simples et les étapes de chantier de leur équipe (par ``sites.provider``,
sans importer les chantiers : tests/test_boundaries.py) ; ``Planned.during`` garde les jours d'un
créneau (un congé, une absence, à la demi-journée près). Servent à la demande de congé avant
« Accepter » et tant que le travail reste à redonner (apps/staff), et à l'avertissement d'une
absence ou d'un congé (``absences``) ; le planning, les alertes et le départ d'un employé peuvent
s'en servir aussi.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from django.urls import reverse
from django.utils import timezone

from . import planning, sites
from .appointments import Appointment, AppointmentSlot, long_date, overlapping_days
from .models import Assignment, Meeting, MeetingKind

# Sortes de travail (``Planned.key``, ``Work.kind``) : les compter, ou en laisser un de côté.
INTERVENTION, MEETING, STEP = "intervention", "meeting", "step"


@dataclass(frozen=True)
class Work:
    """Un travail prévu pendant un créneau : ce qu'il est (« l'intervention … »), ses jours dans
    le créneau, sa page."""

    label: str
    days: tuple[date, ...]
    url: str
    kind: str = ""

    @property
    def when(self) -> str:
        """« le lundi 11.01.2027 » ou « du lundi 11.01.2027 au mardi 12.01.2027 »."""
        if len(self.days) == 1:
            return f"le {long_date(self.days[0])}"
        return f"du {long_date(self.days[0])} au {long_date(self.days[-1])}"


@dataclass(frozen=True)
class Planned:
    """Un travail prévu d'une personne : ce qu'il est, son créneau, sa page, puis sa sorte et son
    identifiant."""

    label: str
    span: Appointment
    url: str
    key: tuple[str, int] = ("", 0)

    def during(self, span: Appointment) -> Work | None:
        """Ses jours pendant ce créneau ; rien s'il ne le touche pas (demi-journées comprises)."""
        days = overlapping_days(span, self.span)
        return Work(self.label, tuple(days), self.url, self.key[0]) if days else None


def _step(span: sites.SiteSpan) -> Planned:
    # Une étape compte toute la journée : un congé d'un matin la cite aussi.
    return Planned(
        f"l'étape « {span.step} » du chantier {span.number}",
        Appointment(span.start, span.end, AppointmentSlot.JOURNEE),
        span.url,
        (STEP, span.key),
    )


def planned_work(worker_ids: Iterable[int], start: date, end: date) -> dict[int, list[Planned]]:
    """Travaux prévus de ces personnes qui touchent ces jours, par personne et dans l'ordre :
    interventions planifiées ou en cours, rendez-vous simples (sans les offres), étapes de
    chantier de leur équipe. Trois lectures, quel que soit le nombre de personnes."""
    ids = set(worker_ids)
    if not ids or start > end:
        return {}
    found: dict[int, list[Planned]] = defaultdict(list)
    assignments = (
        Assignment.objects.filter(
            worker_id__in=ids,
            intervention__status__in=planning.BUSY,
            intervention__appointment_start_date__lte=end,
            intervention__appointment_end_date__gte=start,
        )
        .select_related("intervention")
        .order_by("intervention__appointment_start_date", "intervention__number")
    )
    for assignment in assignments:
        intervention = assignment.intervention
        found[assignment.worker_id].append(
            Planned(
                f"l'intervention {intervention.number}",
                Appointment.of(intervention),
                reverse("interventions:detail", args=[intervention.number]),
                (INTERVENTION, intervention.pk),
            )
        )
    links = (
        Meeting.people.through.objects.filter(
            user_id__in=ids,
            meeting__removed_at__isnull=True,
            meeting__start_date__lte=end,
            meeting__end_date__gte=start,
        )
        .exclude(meeting__kind=MeetingKind.OFFRE)
        .select_related("meeting")
        .order_by("meeting__start_date", "meeting_id")
    )
    for link in links:
        found[link.user_id].append(
            Planned(
                f"le rendez-vous « {link.meeting.title} »",
                link.meeting.span(),
                reverse("planning:meeting", args=[link.meeting_id]),
                (MEETING, link.meeting_id),
            )
        )
    for span in sites.provider().spans(start, end, today=timezone.localdate()):
        if span.worker_id in ids:
            found[span.worker_id].append(_step(span))
    return dict(found)


def work_during(worker, span: Appointment) -> list[Work]:
    """Travaux prévus d'une personne pendant ce créneau (un congé, une absence), par premier
    jour : interventions, rendez-vous puis étapes de chantier d'un même jour."""
    if not span:
        return []
    found = planned_work([worker.pk], span.start_date, span.end_date).get(worker.pk, [])
    works = (work for item in found if (work := item.during(span)))
    return sorted(works, key=lambda work: work.days[0])


def site_steps(worker, start: date, end: date) -> list[Work]:
    """Ses étapes de chantier qui touchent la période, dans l'ordre des dates."""
    period = Appointment(start, end, AppointmentSlot.JOURNEE)
    spans = sites.provider().spans(start, end, worker=worker, today=timezone.localdate())
    return [work for span in spans if (work := _step(span).during(period))]
