"""Planning d'une seule personne (rang 15 du plan des manques, D-483 ; spécification 002, FR-028).

``?personne=<numéro>`` sur le mois, la semaine et le jour du planning du bureau : seules restent
les interventions, les étapes de chantier et les absences de cette personne, avec sa couleur et
ses initiales, celles qu'elle a dans le planning de toute l'équipe (sa légende). Une valeur fausse
ou un compte inconnu est ignoré : toute l'équipe est montrée. La tuile « Planning » de la fiche
d'un employé ouvre son mois.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse

from . import meetings, planning, sites
from .appointments import NOON, Appointment, AppointmentSlot
from .models import IN_PLANNING, Absence, Assignment

PARAM = "personne"
# Un numéro de compte : des chiffres ASCII (« ² » passe ``isdigit`` mais pas ``int``), assez
# courts pour la colonne de la base.
MAX_DIGITS = 9
# Les vues du planning du bureau : ce qui est noté depuis l'une d'elles y ramène (R25-4).
VIEWS = ("planning:month", "planning:week", "planning:day", "planning:person_list")


def person_from(value):
    """Le compte désigné par ``value``, sinon ``None`` (valeur fausse ou compte inconnu)."""
    if not isinstance(value, str) or not value.isascii() or not value.isdigit():
        return None
    if len(value) > MAX_DIGITS:
        return None
    return get_user_model().objects.filter(pk=int(value)).first()


def keep(person) -> str:
    """Le morceau d'adresse qui garde la personne d'une vue à l'autre (« personne=12 »)."""
    return f"{PARAM}={person.pk}" if person is not None else ""


def _mine(markers, person) -> list:
    return [marker for marker in markers if marker.worker.pk == person.pk]


def only_week(week, person) -> None:
    """La semaine (``planning.OfficeWeek``) réduite à la ligne de la personne ; les offres à
    rendre, qui n'ont personne, n'y sont pas (recette R26-4)."""
    week.rows = [row for row in week.rows if row.worker.pk == person.pk]
    week.offers = {}


def only_month(month, person) -> None:
    """Le mois (``agenda.Month``) : dans chaque case, ce que fait la personne (R29-1, D-832), et
    la légende réduite au sien ; les offres à rendre, qui n'ont personne, n'y sont pas
    (spécification 025)."""
    for days in month.weeks:
        for day in days:
            day.busy = _mine(day.busy, person)
            day.meeting = _mine(day.meeting, person)
            day.on_site = _mine(day.on_site, person)
            day.absent = _mine(day.absent, person)
            day.offers = 0
    first, last = month.weeks[0][0].day, month.weeks[-1][-1].day
    by_day: dict[date, list[Work]] = {}
    for work in works(person, first, last, today=month.today):
        for each in work.days:
            by_day.setdefault(each, []).append(work)
    for days in month.weeks:
        for day in days:
            day.works = by_day.get(day.day, [])
    month.legend = _mine(month.legend, person)


def is_empty(month) -> bool:
    """Rien du tout ce mois-ci : ni travail, ni rendez-vous, ni absence (recette R29-7)."""
    return not any(day.works for days in month.weeks for day in days if day.in_month)


def only_day(view, person) -> None:
    """Le jour (``agenda.DayView``) : les rendez-vous où la personne est (avec ceux qui y vont
    avec elle), rendez-vous simples compris, et sa seule ligne d'état ; jamais les offres à
    rendre, qui n'ont personne (spécification 025)."""
    view.visits = [visit for visit in view.visits if _mine(visit.people, person)]
    view.offers = []
    view.workers = [worker for worker in view.workers if worker.marker.worker.pk == person.pk]


# Ce que fait la personne ----------------------------------------------------------------------

# « Liste » lit une année devant elle : au-delà, rien n'est encore au planning.
LIST_DAYS = 366


@dataclass(frozen=True)
class Work:
    """Une intervention, une étape de chantier, un rendez-vous ou une absence d'une personne, avec
    les jours où elle y est (recette R29-1, R29-2, D-832) ; jamais un autre motif que « Congé »."""

    kind: str
    icon: str
    lead: str  # « Dépannage », « Chantier »
    name: str  # « Rue de l'Exemple 3 », « Villa Les Pins – Gros œuvre »
    when: str
    days: tuple[date, ...]
    order: tuple
    url: str = ""
    meta: str = ""

    @property
    def start(self) -> date:
        return self.days[0]

    @property
    def end(self) -> date:
        return self.days[-1]

    @property
    def text(self) -> str:
        """« Dépannage – Rue de l'Exemple 3 », « Chantier Villa Les Pins – Gros œuvre »."""
        if not self.name:
            return self.lead
        return f"{self.lead}{' ' if self.lead == 'Chantier' else ' – '}{self.name}"

    @property
    def sentence(self) -> str:
        return f"{self.text} ({self.when})" if self.when else self.text


def _days(span, first: date, last: date) -> tuple[date, ...]:
    start, end = max(span.start_date, first), min(span.end_date, last)
    return tuple(start + timedelta(days=n) for n in range((end - start).days + 1))


def _order(span) -> tuple:
    start, end = span.minutes()
    whole = span.slot == AppointmentSlot.JOURNEE
    return (1 if whole else 0 if start < NOON else 2, start, end)


def works(person, first: date, last: date, *, today: date) -> list[Work]:
    """Tout ce que la personne a entre ces jours, par jour puis dans l'ordre de la journée ; une
    absence d'abord. Cinq lectures au plus, quel que soit le nombre de jours."""
    found = _absences(person, first, last)
    assignments = Assignment.objects.filter(
        worker=person,
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=last,
        intervention__appointment_end_date__gte=first,
    ).select_related("intervention__location__building")
    for assignment in assignments:
        job = assignment.intervention
        span = Appointment.of(job)
        kind, icon = ("maintenance", "i-refresh") if job.is_maintenance else ("job", "i-wrench")
        if job.is_urgent:
            kind, icon = "urgent", "i-alert"
        found.append(
            Work(
                kind,
                icon,
                job.kind_label,
                job.location.building.street_line,
                span.when(),
                _days(span, first, last),
                _order(span),
                reverse("interventions:detail", args=[job.number]),
                job.number,
            )
        )
    for meeting in meetings.for_person(person, first, last):
        span = meeting.span()
        found.append(
            Work(
                "meeting",
                "i-meeting",
                meeting.get_kind_display(),
                meeting.title,
                span.when(),
                _days(span, first, last),
                _order(span),
                reverse("planning:meeting", args=[meeting.pk]),
                meeting.place,
            )
        )
    found += _steps(person, first, last, today)
    return sorted(found, key=lambda work: (work.start, *work.order))


def _absences(person, first: date, last: date) -> list[Work]:
    rows = list(
        Absence.objects.filter(
            worker=person, removed_at__isnull=True, start_date__lte=last, end_date__gte=first
        )
    )
    if not person.is_field_worker:
        rows += meetings.office_absences([person.pk], first, last)
    found = []
    for absence in rows:
        away = planning.Away.of(absence)
        days = _days(away.span, first, last)
        found.append(Work("away", "i-calendar", away.label, "", away.when, days, (-2,)))
    return found


def _steps(person, first: date, last: date, today: date) -> list[Work]:
    spans = sites.provider().spans(first, last, worker=person, today=today)
    if not spans:
        return []
    occupied = planning.opening(first, last)
    stranded = planning.stranded_keys(spans, occupied.hours)
    found = []
    for span in spans:
        moment = span.moment
        days = tuple(occupied.site_days(span.start, span.end, moment))
        if span.key in stranded:
            days = _days(Appointment(span.start, span.end), first, last)
        if not days:
            continue
        start, end = moment.minutes()
        part = -1 if moment.all_day else 0 if start < NOON else 2
        icon = "i-alert" if span.late else "i-check-circle" if span.done else "i-helmet"
        found.append(
            Work(
                "late" if span.late else "site",
                icon,
                "Chantier",
                span.label,
                moment.when,
                days,
                (part, start, end),
                span.url,
                f"{span.number} · {span.rank}",
            )
        )
    return found


def coming(person, *, today: date) -> list[tuple[date, list[Work]]]:
    """« Liste » (recette R29-2, D-832) : tout ce qui l'attend, chaque chose une fois, à son premier
    jour qui vient."""
    by_day: dict[date, list[Work]] = {}
    for work in works(person, today, today + timedelta(days=LIST_DAYS), today=today):
        by_day.setdefault(work.start, []).append(work)
    return sorted(by_day.items())
