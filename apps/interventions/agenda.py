"""Planning du bureau par mois et par jour (US1, US2, FR-001 à FR-008, FR-017, D-072).

Lectures en nombre fixe, comme la semaine : intervenants actifs du terrain, affectations des
interventions au planning qui touchent la période, absences en vigueur, couleurs, horaires,
confirmation des absences, jours fermés (``closures``, lot F4) et étapes de chantier
(``sites``, lot F5 : sur leurs jours occupés, D-271) ; les jours sont parcourus en mémoire.
Les jours sont ceux de Zurich.
Les règles de disponibilité sont dans ``availability`` (fonctions pures).
"""

import re
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from itertools import combinations

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.text import capfirst

from apps.core.working_hours import SHORT_DAYS, absences_tracked, company_hours

from . import away, closures, meetings, planning, schedules, sites
from .absences import in_force
from .appointments import (
    MONTHS,
    NOON,
    SHORT,
    WEEKDAYS,
    Appointment,
    AppointmentSlot,
    long_date,
)
from .availability import (
    UNSPECIFIED,
    DayAbsence,
    DayHours,
    DaySite,
    DayWork,
    Line,
    clash,
    lines_for,
)
from .colors import Marker, markers
from .models import IN_PLANNING, AbsenceReason, Assignment, Intervention, Meeting, Status

# Repères montrés dans une case du mois ; au-delà, « +N » (FR-003). Quatre au bureau (un nom par
# ligne) et au planning d'une personne ; deux rangées de quatre à la tablette, où la case a la
# place (TAB-F12, look-c n° 10) : les quatre de plus sont marqués ``extra``, et le gabarit écrit
# les deux « +N », que la feuille de style choisit selon la largeur.
MAX_CHIPS = 4
WIDE_CHIPS = 8
# Au planning d'une personne, ce qu'elle fait ce jour-là : trois lignes, puis « +N » (D-832).
MAX_WORKS = 3


def month_from(value, *, today: date | None = None) -> date:
    """Premier jour du mois demandé (``?mois=AAAA-MM``), sinon du mois en cours (FR-024)."""
    first = None
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        try:
            first = date(int(value[:4]), int(value[5:]), 1)
        except ValueError:
            first = None
    if first is None or first.year not in planning.YEARS:
        first = (today or planning.today()).replace(day=1)
    return first


def parse_day(value) -> date | None:
    """Jour écrit ``AAAA-MM-JJ`` dans les années du planning ; None s'il est faux ou absent.

    Commun à la vue du jour et à la partie « Rendez-vous » (spéc. 023) : une valeur fausse est
    ignorée, jamais une erreur (R6).
    """
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.year in planning.YEARS else None


def day_from(value, *, today: date | None = None) -> date:
    """Jour demandé (``?jour=AAAA-MM-JJ``), sinon aujourd'hui (FR-024)."""
    return parse_day(value) or today or planning.today()


def _shift_month(first: date, months: int) -> date | None:
    """Premier jour d'un autre mois ; None hors des années admises (aucun lien au-delà)."""
    index = first.year * 12 + first.month - 1 + months
    shifted = date(index // 12, index % 12 + 1, 1)
    return shifted if shifted.year in planning.YEARS else None


def _within_years(day: date) -> date | None:
    return day if day.year in planning.YEARS else None


def _covered(appointment, start: date, end: date):
    """Jours d'un rendez-vous ou d'une absence compris entre ``start`` et ``end``."""
    day = max(start, appointment.start_date)
    last = min(end, appointment.end_date)
    while day <= last:
        yield day
        day += timedelta(days=1)


def _in_planning(start: date, end: date):
    """Affectations des interventions au planning qui touchent ces jours (statuts de la semaine)."""
    return Assignment.objects.filter(
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=end,
        intervention__appointment_end_date__gte=start,
    )


def working_on(day: date) -> set[int]:
    """Intervenants qui ont un rendez-vous au planning ce jour (état « En intervention » de la
    page « Employés », lot F4) ; une requête."""
    return set(_in_planning(day, day).values_list("worker_id", flat=True))


def busy_on(day: date) -> dict[int, list[DayWork]]:
    """Les rendez-vous de chacun ce jour, avec leurs heures, pour l'état du moment (B-G12 : liste
    « Employés », fiche, envoi d'une urgence) : interventions à faire ou en cours (la visite
    terminée ou « à poursuivre » est finie pour ce jour, comme dans « Interventions du jour ») et
    rendez-vous simples (spécification 025). Deux lectures."""
    found: dict[int, list[DayWork]] = defaultdict(list)
    left = _in_planning(day, day).filter(intervention__status__in=planning.BUSY)
    for assignment in left.select_related("intervention"):
        found[assignment.worker_id].append(_work(assignment.intervention))
    for meeting in meetings.occupying(day, day):
        span = meeting.span()
        start, end = span.minutes()
        work = DayWork("", span.slot, start, end, meeting.get_kind_display())
        for person in meeting.people.all():
            found[person.pk].append(work)
    return found


def _hours() -> dict[int, DayHours]:
    """Horaires de chaque jour de la semaine ; vide tant que la Direction ne les a pas saisis."""
    days = company_hours()
    if len(days) != 7:
        return {}
    return {day.weekday: DayHours.of(day) for day in days}


def closed_words(day: date) -> str:
    """« Attention : le vendredi 25.12.2026 est fermé (Noël). », « » un jour ouvert : dit dès le
    choix d'un rendez-vous, avec les mots des alertes d'après l'enregistrement (R60, D-828)."""
    name = closures.closed_days(day, day).name(day)
    hours = _hours().get(day.weekday())
    if not name and not (hours and hours.closed):
        return ""
    return f"Attention : le {long_date(day)} est fermé{f' ({name})' if name else ''}."


def _by_name(found) -> list[Marker]:
    """Par nom, les sous-traitants après les employés (lot F11, R8)."""
    return sorted(
        found,
        key=lambda marker: (marker.worker.is_subcontractor, planning.name_order(marker.worker)),
    )


def _occupied(start: date, end: date, hours: dict, closed: closures.ClosedDays) -> frozenset:
    """Jours qu'une étape peut occuper (D-271), des horaires et jours fermés déjà lus."""
    if hours:
        opened = frozenset(weekday for weekday, day in hours.items() if not day.closed)
    else:
        opened = planning.WORKWEEK
    return planning.working_days(start, end, opened, closed.days)


def _moments_text(moments, day_hours) -> str:
    """« matin », « matin, 14:00–16:00 » : les moments des étapes d'une personne ce jour-là, dans
    l'ordre de la journée (spec 024, FR-010) ; rien si l'une d'elles l'occupe toute la journée."""
    if not moments or any(moment.all_day for moment in moments):
        return ""
    words: list[str] = []
    for moment in sorted(moments, key=lambda moment: moment.window(day_hours)):
        if moment.short not in words:
            words.append(moment.short)
    return ", ".join(words)


# Mois ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Chip:
    """Repère d'une case du mois : plein (en intervention), avec un casque (sur chantier, lot F5 ;
    le vert seul se confondait avec la couleur d'une personne, D-521) ou en pointillé (absent)."""

    marker: Marker
    absent: bool = False
    site: bool = False
    extra: bool = False  # au-delà des quatre premiers : montré à la tablette seulement

    @property
    def color(self) -> str:
        return self.marker.color

    @property
    def initials(self) -> str:
        return self.marker.initials

    @property
    def short_name(self) -> str:
        return self.marker.short_name


@dataclass
class MonthDay:
    day: date
    in_month: bool
    today: bool
    closed: bool
    busy: list[Marker] = field(default_factory=list)
    absent: list[Marker] = field(default_factory=list)
    # Jour férié observé ou fermeture de l'entreprise (lot F4) : son nom, sinon vide.
    holiday: str = ""
    # Sur chantier ce jour (lot F5, FR-022), sans intervention ce jour-là.
    on_site: list[Marker] = field(default_factory=list)
    # En rendez-vous simple ce jour (spécification 025, FR-007), sans intervention ce jour-là :
    # un repère plein, comme une intervention ; « Offre » écrit sur la case d'une offre à rendre.
    meeting: list[Marker] = field(default_factory=list)
    offers: int = 0
    # Moments des étapes d'une partie du jour (spec 024, FR-010), par personne : « matin ».
    on_site_when: dict[int, str] = field(default_factory=dict)
    # Au planning d'une personne : ce qu'elle fait (``planning_person.Work``, D-832) ; None sinon.
    works: list | None = None

    @property
    def shown_works(self) -> list:
        return (self.works or [])[:MAX_WORKS]

    @property
    def more_works(self) -> int:
        return max(0, len(self.works or []) - MAX_WORKS)

    @property
    def dots(self) -> list[Chip]:
        """Au téléphone, sous le nombre (recette R24-3, D-832) : jusqu'à quatre points à la couleur
        de chaque personne, puis « +3 » (``more``)."""
        return self.chips[:MAX_CHIPS]

    @property
    def chips(self) -> list[Chip]:
        found = [Chip(marker) for marker in self.busy]
        found += [Chip(marker) for marker in self.meeting]
        found += [Chip(marker, site=True) for marker in self.on_site]
        found += [Chip(marker, absent=True) for marker in self.absent]
        return [
            replace(chip, extra=index >= MAX_CHIPS) for index, chip in enumerate(found[:WIDE_CHIPS])
        ]

    @property
    def _people(self) -> int:
        return len(self.busy) + len(self.meeting) + len(self.on_site) + len(self.absent)

    @property
    def more(self) -> int:
        """« +N » après quatre repères."""
        return max(0, self._people - MAX_CHIPS)

    @property
    def more_wide(self) -> int:
        """« +N » après deux rangées de quatre (tablette)."""
        return max(0, self._people - WIDE_CHIPS)

    @property
    def taken(self) -> int:
        """Personnes prises ce jour, en intervention, en rendez-vous ou sur chantier : le chiffre
        plein du téléphone, à la place des repères et de « +N » (R-13 de la relecture sur iPhone,
        D-521). Une personne n'a qu'un repère (``month``) : rien n'est compté deux fois."""
        return len(self.busy) + len(self.meeting) + len(self.on_site)

    @property
    def away(self) -> int:
        """Personnes absentes ce jour, sans autre repère : le chiffre en pointillé (D-521)."""
        return len(self.absent)

    def on_site_name(self, marker: Marker) -> str:
        """« Tom Terrain (matin) » ; le nom seul pour une étape de toute la journée."""
        when = self.on_site_when.get(marker.worker.pk, "")
        return f"{marker.name} ({when})" if when else marker.name

    @property
    def sentence(self) -> str:
        """Ce que lit un lecteur d'écran : le jour, puis chaque personne et son état (FR-002)."""
        head = long_date(self.day)
        if self.holiday:
            head += f", fermé : {self.holiday}"
        elif self.closed:
            head += ", jour fermé"
        if self.works is not None:
            found = [work.sentence for work in self.works]
            return f"{head} : {' ; '.join(found) if found else 'rien de prévu'}."
        details = []
        if self.busy:
            details.append("en intervention : " + ", ".join(m.name for m in self.busy))
        if self.meeting:
            details.append("en rendez-vous : " + ", ".join(m.name for m in self.meeting))
        if self.on_site:
            details.append("sur chantier : " + ", ".join(map(self.on_site_name, self.on_site)))
        if self.absent:
            label = "absences : " if len(self.absent) > 1 else "absence : "
            details.append(label + ", ".join(m.name for m in self.absent))
        if self.offers:
            details.append(
                "offre à rendre" if self.offers == 1 else f"{self.offers} offres à rendre"
            )
        if not details:
            return f"{head} : aucune intervention ni absence."  # ni chantier (lot F5)
        return f"{head} : {' ; '.join(details)}."


@dataclass
class Month:
    first: date
    today: date
    weeks: list[list[MonthDay]]
    legend: list[Marker]
    hours_set: bool
    # Faux tant que la Direction n'a pas choisi le canton (avis, lot F4).
    holidays_known: bool = True
    weekdays: list[tuple[str, str]] = field(
        default_factory=lambda: list(zip(SHORT_DAYS, WEEKDAYS, strict=True))
    )

    @property
    def label(self) -> str:
        return f"{MONTHS[self.first.month - 1]} {self.first.year}"

    @property
    def previous(self) -> date | None:
        return _shift_month(self.first, -1)

    @property
    def next(self) -> date | None:
        return _shift_month(self.first, 1)

    @property
    def is_current(self) -> bool:
        return self.first == self.today.replace(day=1)

    @property
    def tab_day(self) -> date:
        """Jour des onglets : aujourd'hui dans le mois en cours, sinon le premier du mois."""
        return self.today if self.is_current else self.first


def _site_when(day, pk, moments, closed_steps, hours) -> str:
    """Moment d'une personne sur chantier ce jour-là ; « fermé, à déplacer » quand sa seule étape
    a tous ses jours fermés (recette R28-2, D-629)."""
    if (day, pk) in closed_steps and not moments[day, pk]:
        return "fermé, à déplacer"
    return _moments_text(moments[day, pk], hours.get(day.weekday()) if hours else None)


def _month_marks(day, marks, away_all_day, busy, in_meeting, on_site, absent) -> dict:
    """Les repères d'un jour du mois, un par personne (recette R47-1, D-626) : qui est absent toute
    la journée l'est, même avec un travail à son nom ; sinon en intervention, en rendez-vous, sur
    chantier, puis absent une partie du jour sans autre repère."""
    working = busy - away_all_day
    meeting = in_meeting - busy - away_all_day
    site = on_site - busy - in_meeting - away_all_day
    return {
        "busy": _by_name(marks[pk] for pk in working),
        "meeting": _by_name(marks[pk] for pk in meeting),
        "on_site": _by_name(marks[pk] for pk in site),
        "absent": _by_name(marks[pk] for pk in (absent | away_all_day) - working - meeting - site),
    }


def month(first: date, *, today: date | None = None, extra=()) -> Month:
    """La grille du lundi au dimanche qui couvre le mois, avec les repères de chaque jour."""
    today = today or planning.today()
    last = first.replace(day=monthrange(first.year, first.month)[1])
    start = planning.monday_of(first)
    end = last + timedelta(days=6 - last.weekday())
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    busy = {day: set() for day in days}
    absent = {day: set() for day in days}
    # Absents toute la journée (recette R47-1, D-626) : comptés et montrés absents même avec un
    # travail à leur nom, qui est alors à redonner.
    away_all_day = {day: set() for day in days}
    people = {person.pk: person for person in extra}  # le planning d'une personne (D-832)
    for assignment in _in_planning(start, end).select_related("worker", "intervention"):
        people[assignment.worker_id] = assignment.worker
        for day in _covered(Appointment.of(assignment.intervention), start, end):
            busy[day].add(assignment.worker_id)
    for absence in in_force(start, end):
        people[absence.worker_id] = absence.worker
        for day in _covered(absence.span(), start, end):
            absent[day].add(absence.worker_id)
            if absence.period == AppointmentSlot.JOURNEE:
                away_all_day[day].add(absence.worker_id)
    # Rendez-vous simples (spécification 025, FR-007) : leurs personnes sont prises ces jours-là ;
    # une offre n'occupe personne et écrit « Offre » sur la case de son jour (D-526).
    in_meeting = {day: set() for day in days}
    offers = dict.fromkeys(days, 0)
    for meeting in meetings.in_period(start, end):
        if meeting.is_offer:
            if meeting.start_date in offers:
                offers[meeting.start_date] += 1
            continue
        for person in meeting.people.all():
            people.setdefault(person.pk, person)
            for day in _covered(meeting.span(), start, end):
                in_meeting[day].add(person.pk)
    hours = _hours()
    closed = closures.closed_days(start, end)
    on_site = {day: set() for day in days}
    # Moments des étapes d'une partie du jour (spec 024, FR-010) : par jour et par personne.
    moments: dict[tuple[date, int], list] = defaultdict(list)
    found = sites.provider().spans(start, end, today=today)
    # Étapes dont tous les jours sont fermés (recette R28-2, D-629) : sur leurs jours, « fermé ».
    closed_steps: set[tuple[date, int]] = set()
    if found:
        occupied = planning.Opening(_occupied(start, end, hours, closed), hours)
        stranded = planning.stranded_keys(found, hours)
        for span in found:
            people.setdefault(span.worker_id, span.worker)
            if span.key in stranded:
                for day in _covered(Appointment(span.start, span.end), start, end):
                    on_site[day].add(span.worker_id)
                    closed_steps.add((day, span.worker_id))
                continue
            for day in occupied.site_days(span.start, span.end, span.moment):
                on_site[day].add(span.worker_id)
                moments[day, span.worker_id].append(span.moment)
    # Jour non travaillé d'un temps partiel (lot F6, D-268) avec un travail à son nom : absent
    # ce jour-là, comme un congé (recette R47-1, D-626) ; une lecture pour tout le mois.
    worked = schedules.half_days(people, start, end)
    for day in days:
        for pk in busy[day] | in_meeting[day] | on_site[day]:
            if worked.of(pk, day).none:
                away_all_day[day].add(pk)
    marks = markers(people.values())
    weeks = [
        [
            MonthDay(
                day=day,
                in_month=day.month == first.month,
                today=day == today,
                closed=bool(hours) and hours[day.weekday()].closed,
                # Un seul repère par personne : absent toute la journée, sinon en intervention,
                # sinon en rendez-vous, sinon sur chantier, sinon absent (absent une demi-journée
                # et occupé l'autre : le repère plein).
                **_month_marks(
                    day,
                    marks,
                    away_all_day[day],
                    busy[day],
                    in_meeting[day],
                    on_site[day],
                    absent[day],
                ),
                on_site_when={
                    pk: _site_when(day, pk, moments, closed_steps, hours)
                    for pk in on_site[day] - busy[day] - in_meeting[day] - away_all_day[day]
                },
                holiday=closed.name(day),
                offers=offers[day],
            )
            for day in days[index : index + 7]
        ]
        for index in range(0, len(days), 7)
    ]
    return Month(
        first,
        today,
        weeks,
        _by_name(marks.values()),
        hours_set=bool(hours),
        holidays_known=closed.known,
    )


# Jour ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Visit:
    """Un rendez-vous du jour, avec ses intervenants (FR-007) ; une intervention, ou un rendez-vous
    simple (``meeting``, spécification 025, FR-008), mêlés dans l'ordre de la vue du jour."""

    intervention: Intervention | None
    when: str  # « Matin » ou « 08:00–10:00 », en gras (TAB-G9)
    people: list[Marker]
    order: tuple
    meeting: Meeting | None = None
    when_note: str = ""  # « heure non précisée », en petit sous le moment (TAB-G9)
    # Personnes prises ailleurs en même temps (N-G2) : le rendez-vous et elles en rouge, avec la
    # phrase écrite, jamais la couleur seule.
    clashes: frozenset = frozenset()
    # Personnes absentes (ou qui ne travaillent pas) à ce moment-là (recette R28-6, D-626) : la
    # rangée en rouge comme ``clashes``, avec « Noé Exemple est absent ce matin-là ».
    away: tuple = ()
    # Étape de chantier du jour (recette R25-2) : une rangée en vert, à son moment, avec toute
    # son équipe, comme à la semaine ; ``site_closed`` : tous ses jours fermés (R28-2, D-629).
    site: object = None
    site_closed: bool = False

    @property
    def away_ids(self) -> frozenset:
        return frozenset(pk for pk, _sentence in self.away)

    @property
    def away_lines(self) -> list[str]:
        return [sentence for _pk, sentence in self.away]

    @property
    def clash_names(self) -> str:
        """Les personnes prises ailleurs à la même heure, dans l'ordre du rendez-vous (N-G2)."""
        return ", ".join(marker.name for marker in self.people if marker.worker.pk in self.clashes)


@dataclass(frozen=True)
class WorkerDay:
    marker: Marker
    lines: list[Line]


@dataclass
class DayView:
    day: date
    today: date
    visits: list[Visit]
    workers: list[WorkerDay]
    hours_set: bool
    tracked: bool
    closed: bool
    # Jour férié observé ou fermeture (lot F4) : son nom ; jours fériés connus (canton choisi).
    holiday: str = ""
    holidays_known: bool = True
    # Offres à rendre de ce jour, en tête de la liste, sans heure (spécification 025, D-525).
    offers: list = field(default_factory=list)

    @property
    def label(self) -> str:
        return long_date(self.day)

    @property
    def previous(self) -> date | None:
        return _within_years(self.day - timedelta(days=1))

    @property
    def next(self) -> date | None:
        return _within_years(self.day + timedelta(days=1))

    @property
    def is_today(self) -> bool:
        return self.day == self.today

    @property
    def tab_day(self) -> date:
        return self.day


def _work(intervention) -> DayWork:
    appointment = Appointment.of(intervention)
    start, end = appointment.minutes()
    running = intervention.status == Status.EN_COURS
    return DayWork(intervention.number, appointment.slot, start, end, running=running)


def _moment(work: DayWork) -> tuple[str, str]:
    """« Matin » en gras et « heure non précisée » en petit dessous (TAB-G9) ; une heure précise
    seule ; un rendez-vous simple sans heure n'a que son moment (R6 de la spécification 025)."""
    if work.precise:
        return work.when, ""
    return capfirst(SHORT[work.slot]), "" if work.meeting else UNSPECIFIED


def _in_hours(work: DayWork, day_hours) -> DayWork:
    """« Toute la journée » : les heures de travail de l'entreprise ce jour-là, pas la nuit ; une
    visite à 20:30 ne la croise pas (recette R26-9, D-628). Les autres moments ne changent pas."""
    if work.slot != AppointmentSlot.JOURNEE or day_hours is None or day_hours.closed:
        return work
    ranges = day_hours.ranges()
    return replace(work, start=ranges[0][0], end=ranges[-1][1])


def _clashing(taken: dict[int, list[tuple[str, DayWork]]]) -> dict[str, frozenset]:
    """Par rendez-vous du jour, les personnes prises ailleurs en même temps (N-G2)."""
    found: dict[str, set[int]] = defaultdict(set)
    for person, items in taken.items():
        for (key, work), (other_key, other) in combinations(items, 2):
            if key != other_key and clash(work, other):
                found[key].add(person)
                found[other_key].add(person)
    return {key: frozenset(people) for key, people in found.items()}


def _day_order(work: DayWork) -> tuple:
    """Ordre des rendez-vous du jour (FR-007, R-32 de la relecture sur iPhone) : le matin, ses
    heures précises comprises (« 08:00–10:00 » ne vient plus après chaque « journée »), puis
    « journée », puis l'après-midi et ses heures ; dans chaque partie par début, fin et numéro."""
    part = 1 if work.slot == AppointmentSlot.JOURNEE else 0 if work.start < NOON else 2
    return (part, work.start, work.end, work.number)


@dataclass
class _DaySources:
    """Ce que la vue du jour et la journée de chacun lisent d'un jour : une lecture par source."""

    assignments: list
    absences: list
    day_hours: object
    hours_set: bool
    tracked: bool
    closed: object
    on_site: dict
    marks: dict
    worked: object
    # Rendez-vous simples du jour (spécification 025, R3) : ceux qui prennent leurs personnes,
    # puis les offres à rendre, qui n'en prennent aucune.
    held: list = field(default_factory=list)
    offers: list = field(default_factory=list)
    # Étapes de chantier qui occupent le jour, une par personne : ``(span, fermée)`` (R25-2).
    steps: list = field(default_factory=list)


def _sources(day: date, today: date, *, extra=(), leaving=None) -> _DaySources:
    """``extra`` : des personnes à montrer même sans rien ce jour-là, le bureau compris, avec leurs
    congés (rendez-vous, planning d'une personne) ; ``leaving`` : l'intervention ou le rendez-vous
    qu'on déplace, qui n'est pas un autre travail (recette R27-1)."""
    in_planning = _in_planning(day, day)
    if isinstance(leaving, Intervention):
        in_planning = in_planning.exclude(intervention=leaving)
    assignments = list(in_planning.select_related("worker", "intervention__location__building"))
    extra = {person.pk: person for person in extra if not person.is_subcontractor}
    office = [pk for pk, person in extra.items() if not person.is_field_worker]
    absences = [*in_force(day, day), *meetings.office_absences(office, day, day)]
    hours = _hours()
    day_hours = hours.get(day.weekday()) if hours else None
    closed = closures.closed_days(day, day)
    # Étapes de chantier : seulement un jour qu'elles peuvent occuper (D-271) ; un jour fermé,
    # celles dont tous les jours sont fermés, « Fermé » et à déplacer (recette R28-2, D-629).
    spans = sites.provider().spans(day, day, today=today)
    stranded = frozenset()
    if not _occupied(day, day, hours, closed):
        stranded = planning.stranded_keys(spans, hours)
        spans = [span for span in spans if span.key in stranded]
    people = {
        worker.pk: worker
        for worker in get_user_model().objects.filter(is_active=True, is_field_worker=True)
    }
    people |= extra
    for item in (*assignments, *absences):
        if item.worker_id not in people:
            people[item.worker_id] = item.worker
    # Rendez-vous simples (spécification 025, R3) : leurs personnes ont une ligne ce jour-là.
    found = list(meetings.in_period(day, day))
    held = [meeting for meeting in found if not meeting.is_offer and meeting != leaving]
    for meeting in held:
        for person in meeting.people.all():
            people.setdefault(person.pk, person)
    on_site: dict[int, list[DaySite]] = defaultdict(list)
    steps = []
    for span in spans:
        # Moment de l'étape (spec 024, R4, R6) : un jour sans la moitié qu'il couvre (un samedi
        # sans après-midi) n'est pas occupé ; sa fenêtre suit les horaires de l'entreprise.
        if span.key not in stranded and not span.moment.occupies(day_hours):
            continue
        people.setdefault(span.worker_id, span.worker)
        steps.append((span, span.key in stranded))
        on_site[span.worker_id].append(
            DaySite.of(
                span.label,
                span.number,
                span.url,
                span.moment,
                day_hours,
                closed=span.key in stranded,
            )
        )
    return _DaySources(
        assignments=assignments,
        absences=absences,
        day_hours=day_hours,
        hours_set=bool(hours),
        tracked=absences_tracked(),
        closed=closed,
        on_site=on_site,
        marks=markers(people.values()),
        # Jours de travail des temps partiels (lot F6, D-268) : une lecture pour tous ;
        # « Disponible » seulement dans les plages de leurs demi-journées travaillées (R3).
        worked=schedules.half_days(people, day, day),
        held=held,
        offers=[meeting for meeting in found if meeting.is_offer],
        steps=steps,
    )


def _meeting_work(meeting: Meeting) -> DayWork:
    """Un rendez-vous simple comme travail du jour (spécification 025, R3) : ses demi-journées ou
    ses heures, sa sorte, sa fiche ; il prend ses personnes comme une intervention."""
    span = meeting.span()
    start, end = span.minutes()
    url = reverse("planning:meeting", args=[meeting.pk])
    return DayWork("", span.slot, start, end, meeting.get_kind_display(), url)


def _worker_days(
    sources: _DaySources, day: date, *, reasons: bool, brief: bool = False
) -> list[WorkerDay]:
    """L'état de chaque intervenant pour le jour, dans l'ordre des noms (FR-017).

    ``reasons`` : le motif d'une absence, dans la vue du jour seulement (D-053, D-462) ;
    ``brief`` : mots courts de la liste des intervenants (D-468).
    """
    works: dict[int, list[DayWork]] = defaultdict(list)
    for assignment in sources.assignments:
        works[assignment.worker_id].append(_work(assignment.intervention))
    # Rendez-vous simples (spécification 025) : la journée de chacun les compte, ici et dans
    # le choix des intervenants (worker_lines).
    for meeting in sources.held:
        work = _meeting_work(meeting)
        for person in meeting.people.all():
            works[person.pk].append(work)
    offs: dict[int, list[DayAbsence]] = defaultdict(list)
    for absence in sources.absences:
        # « Absent » ou « Congé », jamais un autre motif au planning (recette R28-8, D-830).
        on_leave = reasons and absence.reason == AbsenceReason.CONGE
        reason = AbsenceReason.CONGE.label.lower() if on_leave else ""
        offs[absence.worker_id].append(DayAbsence(absence.period, reason))
    day_hours, closed = sources.day_hours, sources.closed
    workers = []
    for marker in _by_name(sources.marks.values()):
        half = sources.worked.of(marker.worker.pk, day)
        limited = day_hours.limited(half.morning, half.afternoon) if day_hours else None
        workers.append(
            WorkerDay(
                marker,
                lines_for(
                    absences=offs[marker.worker.pk],
                    works=works[marker.worker.pk],
                    hours=limited,
                    # « Disponible » exige aussi des jours fériés connus (D-077, D-185).
                    tracked=sources.tracked and closed.known,
                    note=marker.note,
                    closed_label=closed.name(day),
                    sites=sources.on_site[marker.worker.pk],
                    off=limited is not None and limited.closed and not day_hours.closed,
                    brief=brief,
                ),
            )
        )
    return workers


def worker_lines(
    day: date, *, reasons: bool = False, today: date | None = None, extra=(), leaving=None
) -> dict:
    """La journée de chaque intervenant (spéc. 023, D-460, D-462) : les lignes de la vue du jour
    en mots courts (« En intervention le matin », lignes identiques réunies, D-468), sans le
    motif des absences par défaut ; ``{identifiant du compte: [Line]}``. ``extra`` et ``leaving`` :
    voir ``_sources``."""
    sources = _sources(day, today or planning.today(), extra=extra, leaving=leaving)
    return {
        worker.marker.worker.pk: worker.lines
        for worker in _worker_days(sources, day, reasons=reasons, brief=True)
    }


def _step_visit(span, team: list, *, stranded: bool) -> Visit:
    """Une étape de chantier dans la liste du jour (recette R25-2) : « Journée », « Matin » ou
    « 10:00–15:30 », à sa place dans l'ordre du jour (``_day_order``), sans « heure non
    précisée »."""
    moment = span.moment
    start, end = moment.minutes()
    when = moment.when if moment.precise else capfirst(SHORT[moment.slot])
    part = 1 if moment.all_day else 0 if start < NOON else 2
    order = (part, start, end, f"~s{span.key:09d}")
    return Visit(None, when, _by_name(team), order, site=span, site_closed=stranded)


def _away(visit: Visit, sources: _DaySources, day: date) -> tuple:
    """Les personnes du rendez-vous absentes à ce moment-là, ou qui ne travaillent pas ce
    moment-là (recette R28-6, D-626) : ``(identifiant, phrase)``, dans l'ordre du rendez-vous."""
    if visit.site:
        # Une étape de son équipe : seulement un jour où il ne travaille pas du tout (R28-21).
        return tuple(
            (marker.worker.pk, f"{marker.name} ne travaille pas ce jour-là")
            for marker in visit.people
            if sources.worked.of(marker.worker.pk, day).none
        )
    span = visit.meeting.span() if visit.meeting else Appointment.of(visit.intervention)
    found = []
    for marker in visit.people:
        pk = marker.worker.pk
        mine = [absence for absence in sources.absences if absence.worker_id == pk]
        off = away.first_off(away.on_day(span, day), mine, sources.worked, pk)
        if off:
            found.append((pk, off.sentence(marker.name, dated=False)))
    return tuple(found)


def day(day: date, *, today: date | None = None, extra=()) -> DayView:
    """Les rendez-vous d'un jour dans l'ordre, puis l'état de chaque intervenant (FR-017)."""
    today = today or planning.today()
    sources = _sources(day, today, extra=extra)
    marks = sources.marks
    grouped: dict[int, tuple[Intervention, list[Marker]]] = {}
    # Les rendez-vous de chaque personne, pour voir qui est pris deux fois en même temps (N-G2).
    taken: dict[int, list[tuple[str, DayWork]]] = defaultdict(list)
    for assignment in sources.assignments:
        intervention = assignment.intervention
        grouped.setdefault(intervention.pk, (intervention, []))[1].append(
            marks[assignment.worker_id]
        )
        taken[assignment.worker_id].append(
            (f"i{intervention.pk}", _in_hours(_work(intervention), sources.day_hours))
        )
    keyed: list[tuple[str, Visit]] = []
    for intervention, people_of_visit in grouped.values():
        work = _work(intervention)
        when, note = _moment(work)
        keyed.append(
            (
                f"i{intervention.pk}",
                Visit(
                    intervention,
                    when,
                    _by_name(people_of_visit),
                    _day_order(work),
                    when_note=note,
                ),
            )
        )
    for meeting in sources.held:
        work = _meeting_work(meeting)
        keyed.append(
            (
                f"m{meeting.pk}",
                Visit(
                    None,
                    capfirst(meeting.span().when()),
                    _by_name([marks[person.pk] for person in meeting.people.all()]),
                    (*meetings.day_order(meeting)[:3], f"~{meeting.pk:09d}"),
                    meeting,
                ),
            )
        )
        for person in meeting.people.all():
            taken[person.pk].append((f"m{meeting.pk}", _in_hours(work, sources.day_hours)))
    # Étapes de chantier du jour (recette R25-2) : une rangée par étape, avec toute son équipe.
    teams: dict[int, tuple] = {}
    for span, stranded in sources.steps:
        teams.setdefault(span.key, (span, stranded, []))[2].append(marks[span.worker_id])
    for span, stranded, team in teams.values():
        keyed.append((f"s{span.key}", _step_visit(span, team, stranded=stranded)))
    clashing = _clashing(taken)
    visits = sorted(
        (
            replace(visit, clashes=clashing.get(key, frozenset()), away=_away(visit, sources, day))
            for key, visit in keyed
        ),
        key=lambda visit: visit.order,
    )
    day_hours, closed = sources.day_hours, sources.closed
    return DayView(
        day=day,
        today=today,
        visits=visits,
        workers=_worker_days(sources, day, reasons=True),
        hours_set=sources.hours_set,
        tracked=sources.tracked,
        closed=day_hours is not None and day_hours.closed,
        holiday=closed.name(day),
        holidays_known=closed.known,
        offers=sources.offers,
    )
