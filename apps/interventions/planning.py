"""Planning (US3) : chevauchements, semaines du bureau et de l'intervenant, résumé d'accueil.

Les jours sont ceux de Zurich (TIME_ZONE). Une semaine va du lundi au dimanche (FR-032, D-034).
Les règles du rendez-vous sont dans ``appointments`` (D-032).
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Case, Count, F, IntegerField, Q, Value, When
from django.db.models.functions import ExtractHour, ExtractMinute
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.search import fold
from apps.core.working_hours import company_hours

from . import closures, extensions, meetings, schedules, sites
from .access import interventions_assigned_to, worker_note
from .appointments import (
    MONTHS,
    NOON,
    SHORT,
    WEEKDAYS,
    Appointment,
    AppointmentSlot,
    long_date,
    overlapping_days,
    split,
)
from .availability import DayHours
from .away import first_off, off_periods, on_day
from .colors import markers
from .models import (
    FIELD_OPEN,
    IN_PLANNING,
    Absence,
    AbsenceReason,
    Assignment,
    Intervention,
    Meeting,
    Priority,
    Status,
)
from .text import headline

__all__ = ["Appointment", "overlapping_days"]

# Un chevauchement ne compte qu'avec une intervention planifiée ou en cours (FR-033).
BUSY = (Status.PLANIFIEE, Status.EN_COURS)
# Urgentes qui restent à traiter : ni terminées, ni facturées, ni annulées (D-034).
OPEN = (Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE)
# Semaines demandées dans l'adresse : hors de ces années, la semaine en cours.
YEARS = range(2000, 2101)
# « Mon planning » : les prochaines interventions montrées (D-035).
UPCOMING = 20


def today() -> date:
    """Jour en cours à Zurich (et non en UTC)."""
    return timezone.localdate()


# Les fonctions ci-dessous acceptent un paramètre « today » qui masque ce nom.
_current_day = today


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_from(value, *, today: date | None = None) -> date:
    """Lundi de la semaine demandée (``?semaine=AAAA-MM-JJ``), sinon de la semaine en cours."""
    try:
        day = date.fromisoformat(value) if value else None
    except TypeError, ValueError:
        day = None
    if day is None or day.year not in YEARS:
        day = today or _current_day()
    return monday_of(day)


def week_label(monday: date) -> str:
    return f"Semaine du {monday:%d.%m.%Y} au {monday + timedelta(days=6):%d.%m.%Y}"


def _day_of_month(day: date) -> str:
    return "1er" if day.day == 1 else str(day.day)


TITLE_LEAD = "Semaine du "


def week_title(monday: date) -> str:
    """« Semaine du 14 au 20 décembre 2026 », titre du planning des équipes (M4, D-130)."""
    sunday = monday + timedelta(days=6)
    start = _day_of_month(monday)
    if monday.month != sunday.month:
        start += f" {MONTHS[monday.month - 1]}"
    if monday.year != sunday.year:
        start += f" {monday.year}"
    end = f"{_day_of_month(sunday)} {MONTHS[sunday.month - 1]} {sunday.year}"
    return f"{TITLE_LEAD}{start} au {end}"


# Du lundi au vendredi, tant que les horaires de l'entreprise ne sont pas saisis (D-076).
WORKWEEK = frozenset(range(5))


def _weekday_hours(rows) -> dict[int, DayHours]:
    """Horaires de chaque jour de la semaine ; vide tant qu'ils ne sont pas saisis."""
    if len(rows) != 7:
        return {}
    return {row.weekday: DayHours.of(row) for row in rows}


def _opened(hours: dict[int, DayHours]) -> frozenset[int]:
    if not hours:
        return WORKWEEK
    return frozenset(weekday for weekday, day in hours.items() if not day.closed)


def open_weekdays() -> frozenset[int]:
    """Jours de la semaine ouverts selon les horaires de l'entreprise (0 pour lundi)."""
    return _opened(_weekday_hours(company_hours()))


# Jours occupés par une étape de chantier (lot F5, D-271) ----------------------------------


def working_days(first: date, last: date, opened, closed) -> frozenset[date]:
    """Jours ouvrés entre ``first`` et ``last`` : jours de la semaine ouverts (``opened``) moins
    les jours fériés observés et les fermetures (``closed``)."""
    found = []
    day = first
    while day <= last:
        if day.weekday() in opened and day not in closed:
            found.append(day)
        day += timedelta(days=1)
    return frozenset(found)


@dataclass(frozen=True)
class Opening:
    """Jours ouvrés d'une période et horaires de chaque jour de la semaine, d'une seule lecture
    (spec 024, R4, revue technique RV8) : les jours qu'occupe une étape selon son moment."""

    days: frozenset[date]
    hours: dict[int, DayHours] = field(default_factory=dict)

    def hours_of(self, day: date) -> DayHours | None:
        """Horaires de ce jour de la semaine ; None tant qu'ils ne sont pas saisis."""
        return self.hours.get(day.weekday()) if self.hours else None

    def site_days(self, start: date, end: date, moment=None) -> list[date]:
        """Jours qu'une étape occupe parmi ceux de la période (D-271), selon son moment (R4)."""
        days = site_days(start, end, self.days)
        if moment is None or moment.all_day or not self.hours:
            return days
        return [day for day in days if moment.occupies(self.hours_of(day))]


def opening(first: date, last: date, closed: frozenset[date] | None = None) -> Opening:
    """Jours ouvrés d'une période et horaires de la semaine, lus une fois par page : horaires de
    l'entreprise, puis jours fériés et fermetures (``closures``, lot F4), sauf s'ils sont déjà
    lus (``closed``)."""
    hours = _weekday_hours(company_hours())
    if closed is None:
        closed = closures.closed_days(first, last).days
    return Opening(working_days(first, last, _opened(hours), closed), hours)


def open_days(first: date, last: date) -> frozenset[date]:
    """Jours ouvrés d'une période, lus une fois par page (``opening``)."""
    return opening(first, last).days


def next_planned_day(intervention, today: date) -> date | None:
    """Jour où continue un travail prévu sur plusieurs jours (recette R14-1) : le premier jour
    ouvré après ``today`` jusqu'au dernier jour du rendez-vous ; None le dernier jour, sans
    rendez-vous, ou sans jour ouvré restant (fériés et fermetures compris)."""
    start = intervention.appointment_start_date
    end = intervention.appointment_end_date or start
    if start is None or end <= today:
        return None
    days = open_days(max(start, today + timedelta(days=1)), end)
    return min(days) if days else None


def working_day(day: date) -> bool:
    """Jour d'ouverture de l'entreprise, hors jour férié observé et fermeture (D-223). Déplacée
    des notifications par le lot F12 (revue D5), même corps : retards des chantiers, alertes des
    véhicules et positions des traceurs suivent la même règle."""
    if day.weekday() not in open_weekdays():
        return False
    return day not in closures.closed_days(day, day).days


def stranded_keys(spans, hours: dict[int, DayHours]) -> frozenset:
    """Étapes dont aucun jour n'est ouvré : toutes leurs dates fermées (jours fériés, fermetures,
    jours sans horaires). Elles restent au planning, marquées « Fermé », pour être déplacées
    (recette R28-2, D-629) ; une lecture des fermetures sur toute leur période."""
    if not spans:
        return frozenset()
    first, last = min(span.start for span in spans), max(span.end for span in spans)
    closed = closures.closed_days(first, last).days
    whole = Opening(working_days(first, last, _opened(hours), closed), hours)
    return frozenset(
        span.key for span in spans if not whole.site_days(span.start, span.end, span.moment)
    )


def _day_runs(pieces) -> list[tuple[date, date, int, int]]:
    """Barres d'une étape d'une partie du jour (``(jour, début, fin)`` en colonnes) : une par jour,
    sauf des jours qui se suivent dans la semaine montrée et dont chaque barre prend le jour entier
    (ses deux moitiés), réunis en une seule (recette R23-11, D-634)."""
    runs: list[list] = []
    for day, start, end in pieces:
        whole = start % 2 == 0 and end == start + 1
        if runs and whole and runs[-1][4] and start == runs[-1][3] + 1:
            runs[-1][1], runs[-1][3] = day, end
            continue
        runs.append([day, day, start, end, whole])
    return [(first, last, start, end) for first, last, start, end, _whole in runs]


def site_days(start: date, end: date, days: frozenset[date]) -> list[date]:
    """Jours qu'une étape occupe (D-271) : ses jours ouvrés, parmi ceux lus pour la page. Un
    jour fermé n'est jamais occupé ; une étape posée sur des jours fermés n'en occupe aucun."""
    return sorted(day for day in days if start <= day <= end)


# Chevauchements -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Conflict:
    """Un intervenant a déjà une autre intervention qui chevauche ce rendez-vous."""

    worker: object
    other: Intervention
    day: date

    def __str__(self) -> str:
        # Affiché tel quel, il dit sa phrase, jamais le texte du programme (constat R16-1).
        return self.message()

    def message(self) -> str:
        return (
            f"Attention : {self.worker.display_name} a déjà l'intervention {self.other.number} "
            f"le {long_date(self.day)} ({Appointment.of(self.other).when()})."
        )


def find_conflicts(intervention) -> list[Conflict]:
    """Une alerte par intervenant et par autre intervention, au premier jour commun."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return []
    others = (
        Assignment.objects.filter(
            worker__in=Assignment.objects.filter(intervention=intervention).values("worker"),
            intervention__status__in=BUSY,
            intervention__appointment_start_date__lte=appointment.end_date,
            intervention__appointment_end_date__gte=appointment.start_date,
        )
        .exclude(intervention=intervention)
        .select_related("worker", "intervention")
        .order_by("worker__last_name", "worker__first_name", "intervention__number")
    )
    conflicts = []
    # « Toute la journée » : les heures de travail de ce jour-là (recette R26-9, D-628).
    hours = _weekday_hours(company_hours())
    for other in others:
        days = overlapping_days(appointment, Appointment.of(other.intervention), hours)
        if days:
            conflicts.append(Conflict(other.worker, other.intervention, days[0]))
    return conflicts


# Semaines -----------------------------------------------------------------------------------


def away_from(intervention) -> list[str]:
    """Fiche d'une intervention au planning (recette R46-3, D-626) : chaque intervenant absent
    pendant le rendez-vous, ou qui ne travaille pas ce moment-là, en une phrase datée ; trois
    lectures (intervenants, absences, jours de travail)."""
    span = Appointment.of(intervention)
    if not span or intervention.status not in IN_PLANNING:
        return []
    workers = sorted(
        (assignment.worker for assignment in intervention.assignments.select_related("worker")),
        key=name_order,
    )
    if not workers:
        return []
    ids = [worker.pk for worker in workers]
    mine: dict[int, list] = {pk: [] for pk in ids}
    for absence in Absence.objects.filter(
        removed_at__isnull=True,
        worker_id__in=ids,
        start_date__lte=span.end_date,
        end_date__gte=span.start_date,
    ):
        mine[absence.worker_id].append(absence)
    halves = schedules.half_days(ids, span.start_date, span.end_date)
    found = []
    for worker in workers:
        off = first_off(span, mine[worker.pk], halves, worker.pk)
        if off:
            found.append(off.sentence(worker.display_name, year=True))
    return found


def short_date(day: date) -> str:
    """« lundi 14.12 » : jour de la semaine en français et date sans l'année."""
    return f"{WEEKDAYS[day.weekday()]} {day:%d.%m}"


@dataclass(frozen=True)
class Entry:
    intervention: Intervention
    when: str
    order: tuple

    @property
    def card_when(self) -> str:
        """Créneau d'une carte du téléphone, espaces autour du tiret des heures : « 08:00 – 09:30 »
        (s1-07, D-359) ; le planning du bureau garde « 08:00–09:30 », plus serré."""
        return Appointment.of(self.intervention).when(spaced=True)

    @property
    def days(self) -> str:
        """Jours du rendez-vous en abrégé : « lundi 14.12 » ou « du lundi 14.12 au mardi 15.12 »."""
        return span_days(Appointment.of(self.intervention))

    @property
    def time_parts(self) -> tuple[str, str]:
        """« 08:00 » et « –10:00 » : la deuxième ligne d'une barre de la semaine sur tablette
        (R-111 de la relecture sur le vrai iPad, D-527), dont une barre très étroite n'écrit que
        le début ; « matin », « après-midi » ou « journée » en entier, sans suite."""
        start, dash, end = self.when.partition("–")
        return (start, f"{dash}{end}") if dash else (self.when, "")


def span_days(span: Appointment) -> str:
    """« lundi 14.12 » ou « du lundi 14.12 au mardi 15.12 » : un rendez-vous ou une absence."""
    return days_text(span.start_date, span.end_date)


def days_text(first: date, last: date) -> str:
    """« lundi 14.12 », ou « du lundi 14.12 au mercredi 16.12 » de ``first`` à ``last``."""
    if first == last:
        return short_date(first)
    return f"du {short_date(first)} au {short_date(last)}"


# Absence à la semaine et au tableau de bord (rang 13 du plan des manques, D-481) : « Congé »
# pour un congé, « Absent » pour tout autre motif, comme au mois et au jour : la formation ou un
# autre motif ne sont jamais écrits (FR-012, D-462).
AWAY_LEAVE = "Congé"
AWAY_OTHER = "Absent"


@dataclass(frozen=True)
class Away:
    """Une absence sur la ligne d'un intervenant : son libellé, ses jours et son moment."""

    label: str
    span: Appointment

    @classmethod
    def of(cls, absence) -> Away:
        label = AWAY_LEAVE if absence.reason == AbsenceReason.CONGE else AWAY_OTHER
        return cls(label, absence.span())

    @property
    def days(self) -> str:
        return span_days(self.span)

    @property
    def when(self) -> str:
        """« journée », « matin » ou « après-midi »."""
        return self.span.when()


def _entry(intervention) -> Entry:
    appointment = Appointment.of(intervention)
    start, end = appointment.minutes()
    return Entry(intervention, appointment.when(), (start, end, intervention.number))


def _order(entry: Entry) -> tuple:
    return entry.order


def day_order(item) -> tuple:
    """Ordre de la journée du terrain (spec 024, R7) : la clé des rendez-vous (début, fin,
    numéro) pour une étape comme pour un dépannage ; une étape « Toute la journée » en tête ; à
    clé égale, l'étape avant le dépannage."""
    if isinstance(item, SiteCard):
        span = item.span
        if span.moment.all_day:
            # Entre elles, dans l'ordre d'avant la spec 024, celui du registre : début, fin, étape
            # (FR-004 ; revue GStack, passe 3).
            return (-1, -1, 0, span.start, span.end, span.key)
        start, end = span.moment.minutes()
        return (start, end, 0, span.number, span.position)
    start, end, number = item.order
    return (start, end, 1, number, 0)


def lead_entry(entries) -> Entry | None:
    """En tête d'aujourd'hui (s1-07, D-359) : l'intervention en cours, sinon la prochaine à
    démarrer, celle du bouton vert ; ``entries`` dans l'ordre des heures."""
    for status in (Status.EN_COURS, Status.PLANIFIEE):
        found = next((entry for entry in entries if entry.intervention.status == status), None)
        if found is not None:
            return found
    return None


def day_items(entries, cards, *, lead: bool, meetings=()) -> list:
    """Cartes d'un jour du terrain : avec ``lead`` (aujourd'hui), l'intervention en tête
    (``lead_entry``, D-359, comme s1-07) ; puis ses étapes de chantier et ses autres
    interventions dans l'ordre de la journée (``day_order``, spec 024, R7) : une étape « Toute
    la journée » d'abord, puis par heure (D-531). Les rendez-vous simples (spécification 025)
    s'y mêlent à leur heure, jamais en tête : ils n'ont pas de « Démarrer »."""
    first = lead_entry(entries) if lead else None
    rest = [entry for entry in entries if entry is not first]
    return [*([first] if first else []), *sorted([*cards, *rest, *meetings], key=_day_key)]


def _day_key(item) -> tuple:
    """Clé de ``day_items`` : ``day_order`` (spec 024) ; un rendez-vous simple (spécification
    025) à son heure, comme un dépannage du même moment, après lui à clé égale."""
    if isinstance(item, MeetingCard):
        first, last = item.meeting.span().minutes()
        return (first, last, 1, f"~{item.meeting.pk:09d}", 0)
    return day_order(item)


def slot_label(intervention, *, today: date | None = None) -> str:
    """Créneau d'une fiche du terrain : « 08:00 – 10:00 » le jour même, sinon avec ses jours ;
    espaces autour du tiret des heures, comme s1-08 et les cartes (T-E13)."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return ""
    entry = _entry(intervention)
    day = today or _current_day()
    if appointment.start_date == appointment.end_date == day:
        return entry.card_when
    return f"{entry.days} · {entry.card_when}"


class Cell(list):
    """Interventions d'un intervenant pour un jour du planning."""

    def __init__(self, day: date):
        super().__init__()
        self.day = day


# Type de voie et article qu'une barre étroite du planning n'écrit pas (G7, D-362) : « Rue de
# l'Exemple 42 » devient « Exemple 42 ». Formes entières et abréviations courantes à Genève.
_ROAD = re.compile(
    r"^(?:rue|ruelle|route|chemin|avenue|boulevard|place|quai|rampe|impasse|allée|promenade|"
    r"passage|sentier|esplanade|square|cours|clos|cité|pont|parc|port|voie|"
    r"ch|av|rte|bd|pl|imp|prom)\.?\s+"
    r"(?:de\s+la\s+|de\s+l['’]|du\s+|des\s+|de\s+|d['’]|la\s+|le\s+|les\s+|l['’]|à\s+la\s+|au\s+|aux\s+)?",
    re.IGNORECASE,
)


def short_street(line: str) -> str:
    """La rue sans son type de voie ni son article ; la ligne entière s'il ne resterait qu'un
    numéro, ou si elle ne commence pas par un type de voie (« Grand-Rue 12 »)."""
    rest = _ROAD.sub("", line, count=1)
    return rest if rest != line and any(char.isalpha() for char in rest) else line


@dataclass(frozen=True)
class Bar:
    """Une intervention sur la ligne d'un intervenant (M4, D-130, D-137). Colonnes en
    demi-journées, comptées à partir de 1 : la barre commence à la demi-journée où commence son
    rendez-vous et couvre au moins tout son créneau jusqu'à son dernier jour montré ; elle
    s'allonge pour montrer son libellé entier, comme sur la maquette, sans dépasser la semaine.
    Le créneau exact reste écrit dans la barre pour les lecteurs d'écran et dans son infobulle.
    ``fill`` : la vraie durée quand la barre est rallongée (décision 28) ; la vraie durée en plein,
    la rallonge sans cadre ni fond, où seul le texte déborde (recette R25-1, D-633) ; 0 quand la
    barre a sa vraie longueur."""

    entry: Entry | None
    start: int
    span: int
    before: bool  # le rendez-vous commence avant le premier jour montré
    after: bool  # il continue après le dernier jour montré
    place: str = ""  # la rue et le numéro
    # Étape de chantier (lot F5, D-225) : barre verte, sans intervention.
    site: sites.SiteSpan | None = None
    # Absence (rang 13, D-481) : barre grise en pointillé, sans lien ni motif.
    away: Away | None = None
    # Jours d'une étape de chantier dans la semaine montrée (R-12 de la relecture sur iPhone) :
    # « du lundi 14.12 au mercredi 16.12 », écrits au téléphone comme les jours d'un rendez-vous.
    days: str = ""
    # Rendez-vous simple (spécification 025, R4) : ses demi-journées exactes en plein (rallonge
    # pour son libellé, décision 28, D-633) ; icône et bord propres, un lien vers sa fiche ;
    # ``place`` : son lieu.
    meeting: Meeting | None = None
    fill: int = 0  # vraie durée d'une barre rallongée (décision 28)
    # Spec 024 (revue GStack, design) : le jour d'une barre d'une partie du jour, une par jour
    # occupé ; écrit pour qu'au téléphone, où les barres sont l'une sous l'autre, elles diffèrent.
    day: date | None = None
    # Travail posé sur une absence de la personne de la ligne (recette R28-6, R46-3, D-626) :
    # « Noé Exemple est absent le matin du lundi 05.01 » ; la barre en rouge, avec l'alerte.
    absent: str = ""
    # Étape dont tous les jours sont fermés (recette R28-2, D-629) : sur ses jours montrés,
    # « Fermé », à déplacer.
    closed: bool = False
    # Libellé trop long pour la place, même rallongée : sur deux lignes (recette R25-1, D-633) ;
    # ``roomy`` : sur une seule, à sa taille, dès 1440 px de large (D-726).
    tight: bool = False
    roomy: bool = False
    # Étape d'une partie du jour : les jours montrés de sa barre, un seul ou une suite de jours
    # entiers (recette R23-11, D-634) ; vide pour toute autre barre.
    run: tuple = ()

    @property
    def kind(self) -> str:
        """Nature de la barre : « Chantier » pour une étape (F5), « Congé » ou « Absent » pour
        une absence (rang 13), la sorte d'un rendez-vous simple (« Séance », spécification 025),
        sinon celle de sa demande, « Dépannage » ou « Entretien » (F14, revue technique R2)."""
        if self.away:
            return self.away.label
        if self.meeting:
            return self.meeting.get_kind_display()
        return SITE_LABEL if self.site else self.entry.intervention.kind_label

    @property
    def length(self) -> int:
        """Vraie durée en demi-journées, rallonge non comprise (décision 28)."""
        return self.fill or self.span

    @property
    def meeting_days(self) -> str:
        return span_days(self.meeting.span()) if self.meeting else ""

    @property
    def meeting_when(self) -> str:
        return self.meeting.span().when() if self.meeting else ""

    @property
    def meeting_time(self) -> tuple[str, str]:
        """« 10:00 » et « –11:30 » : la deuxième ligne d'une barre sur tablette, comme
        ``Entry.time_parts``."""
        start, dash, end = self.meeting_when.partition("–")
        return (start, f"{dash}{end}") if dash else (self.meeting_when, "")

    @property
    def label(self) -> str:
        """« Dépannage – Rue de l'Exemple 42 » : la nature, puis la rue (M4) ; pour une étape,
        « Chantier Villa Les Pins – Gros œuvre » (FR-020) ; pour une absence, « Congé » ou
        « Absent »."""
        if self.away:
            return self.away.label
        if self.meeting:
            return f"{self.kind} – {self.meeting.title}"
        if self.site:
            return self.site.title
        return f"{self.kind} – {self.place}"

    @property
    def short_place(self) -> str:
        """« Exemple 42 » : ce qu'écrit une barre trop courte pour la rue entière, où « Rue de l' »
        prenait la place du nom (G7, D-362, D-452) ; le libellé entier reste lu et dans
        l'infobulle."""
        return short_street(self.place)

    @property
    def is_long_place(self) -> bool:
        """Une rue de plus de ``LONG_STREET`` caractères : elle s'abrège plus tôt que les autres,
        pour que son numéro ne se perde jamais derrière « … » (D-452)."""
        return len(self.place) > LONG_STREET

    @property
    def halves(self) -> int:
        """Vraie durée de la barre en demi-journées, sans sa rallonge (décision 28, D-633) : une
        étape du matin rallongée pour son nom reste une demi-barre (spec 024)."""
        return self.fill or self.span

    @property
    def day_start(self) -> int:
        """Colonne de départ sous 1024 px (recette R24-8, D-634) : une demi-journée prend toute la
        largeur de son jour, son moment écrit ; la demi-case n'est dessinée que dès 1024 px."""
        return self.start if self.start % 2 else self.start - 1

    @property
    def day_span(self) -> int:
        """Nombre de colonnes sous 1024 px : ses jours entiers, sans rallonge (D-634)."""
        end = self.start + self.halves - 1
        return (end if end % 2 == 0 else end + 1) - self.day_start + 1

    @property
    def order(self) -> tuple:
        """Ordre des barres qui commencent ensemble : une absence d'abord, puis les étapes (sans
        heure)."""
        if self.away:
            return (-2, -2, "")
        if self.meeting:
            first, last = self.meeting.span().minutes()
            return (first, last, f"~{self.meeting.pk:09d}")
        if self.site:
            return (-1, -1, f"{self.site.number}-{self.site.key:012d}")
        return self.entry.order


# Une étape de chantier est un « Chantier » (F5) ; une intervention porte sa propre nature (F14).
SITE_LABEL = "Chantier"
# Largeur d'un libellé de barre dans la police de l'application (« Fildeau Sans » resserrée,
# D-451), la même sur tous les ordinateurs : marges, bord, icône et espace (48 px), puis 6 px par
# caractère ; 5,3 px en moyenne, 5,8 pour les libellés les plus larges, vérifiés dans le navigateur
# (tests/e2e/test_dashboard.py). Trop petit, le numéro de la rue se perd derrière « … » ; trop
# grand, la barre s'allonge pour rien.
BAR_CHROME_PX = 48
BAR_CHAR_PX = 6.0
# Largeur des jours (sans la colonne des noms) sur un écran de 1280 px : tableau de bord et page
# de la semaine. Plus large, la barre garde de la place ; plus étroit, le libellé s'abrège.
DASHBOARD_LANE_PX = 600
WEEK_LANE_PX = 840
# Dès 1440 px de large, les jours s'élargissent plus vite que le texte (D-726) : à taille de texte
# égale, 1,22 fois ces largeurs dans le navigateur, puis jusqu'à 1,4 à 1920 px ; 1,2 par prudence.
LARGE_SCREEN_LANE = 1.2
# Une rue de 20 caractères tient dans une barre de 9,75 rem (site.css, « @container ») ; plus
# longue, elle s'abrège dès 14 rem.
LONG_STREET = 20


def label_halves(label: str, days: int, lane_px: float) -> int:
    """Demi-journées qu'il faut pour écrire ce libellé en entier dans une semaine de ``days``."""
    half = lane_px / (2 * days)
    return math.ceil((BAR_CHROME_PX + BAR_CHAR_PX * len(label)) / half)


def _bars(
    cells: list[Cell],
    shown: list[date],
    lane_px: int,
    spans=(),
    occupied: Opening | None = None,
    absences=(),
    meetings=(),
    stranded: frozenset = frozenset(),
) -> list[Bar]:
    """Barres d'une ligne. Une barre s'allonge seulement dans la place libre, jusqu'à la barre
    suivante ou au bout de la semaine : seules des interventions qui se croisent vraiment
    passent l'une sous l'autre, et la ligne reste serrée (M4). Faute de place, le libellé
    s'abrège (la rue seule, puis « … ») ; il reste entier dans l'infobulle.

    ``spans`` : étapes de chantier de la ligne (lot F5) ; « Toute la journée » va, continue, de
    son premier à son dernier jour occupé montré (``occupied`` : jours ouvrés et horaires de la
    semaine, D-271) ; une étape d'une partie du jour (spec 024, R5) a une barre par jour occupé,
    en plein sur les seules moitiés que couvre son moment (revue technique RV1 : son temps n'est
    jamais allongé), sauf des jours qui se suivent où ses heures prennent le matin et
    l'après-midi : une seule barre pour eux (recette R23-11, D-634). Le nom du chantier d'abord,
    ses heures ensuite, dans la rallonge sur les demi-journées libres d'à côté (décision 28,
    D-633, comme un rendez-vous), les flèches sur la première et la dernière.
    Toutes sont placées avec les interventions pour que les libellés tiennent compte de toutes.

    ``absences`` : absences de la ligne (rang 13) ; chacune couvre exactement ses demi-journées
    montrées, sans s'allonger pour son libellé : la demi-journée libre à côté reste libre (et sa
    case vide ouvre « Nouvelle intervention », rang 3). Aucune autre barre ne passe dessus.

    ``meetings`` : rendez-vous simples de la ligne (spécification 025, R4), placés comme les
    absences : une visite d'une heure le matin ne prend que le matin."""
    occupied = occupied or Opening(frozenset())
    columns = {day: index for index, day in enumerate(shown)}
    found: dict[int, list] = {}
    for cell in cells:
        column = columns.get(cell.day)
        if column is None:
            continue
        for entry in cell:
            found.setdefault(entry.intervention.pk, [entry, column, column])[2] = column
    halves = 2 * len(shown)
    placed = []
    for entry, first, last in found.values():
        appointment = Appointment.of(entry.intervention)
        before = appointment.start_date < shown[first]
        after = appointment.end_date > shown[last]
        begin, finish = appointment.minutes()
        start = 2 * first + (1 if begin >= NOON and not before else 0)
        end = 2 * last + (0 if finish <= NOON and not after else 1)
        place = entry.intervention.location.building.street_line
        placed.append(
            (
                entry,
                None,
                None,
                start,
                end,
                before,
                after,
                f"{entry.intervention.kind_label} – {place}",
                "",
                None,
                None,
            )
        )
    for span in spans:
        days = [
            day for day in occupied.site_days(span.start, span.end, span.moment) if day in columns
        ]
        if not days and span.key in stranded:
            # Tous ses jours fermés (R28-2, D-629) : une barre « Fermé » sur ses jours montrés.
            covered = [day for day in shown if span.start <= day <= span.end]
            if covered:
                placed.append(
                    (
                        None,
                        span,
                        None,
                        2 * columns[covered[0]],
                        2 * columns[covered[-1]] + 1,
                        span.start < shown[0],
                        span.end > shown[-1],
                        f"Fermé – {span.title}",
                        days_text(covered[0], covered[-1]),
                        None,
                        None,
                    )
                )
            continue
        if not days:
            continue
        # Flèches : l'étape a commencé avant la semaine montrée, ou continue après.
        before, after = span.start < shown[0], span.end > shown[-1]
        if span.moment.all_day:
            start, end = 2 * columns[days[0]], 2 * columns[days[-1]] + 1
            placed.append(
                (
                    None,
                    span,
                    None,
                    start,
                    end,
                    before,
                    after,
                    span.title,
                    days_text(days[0], days[-1]),
                    None,
                    None,
                )
            )
            continue
        pieces = []
        for day in days:
            hours = occupied.hours_of(day)
            begin, finish = span.moment.window(hours)
            middle = split(hours)
            start = 2 * columns[day] + (1 if begin >= middle else 0)
            end = 2 * columns[day] + (0 if finish <= middle else 1)
            pieces.append((day, start, end))
        # Le chantier d'abord, ses heures ensuite (recette R23-11, D-634) : le libellé à écrire.
        label = f"{span.title} · {span.moment.when}"
        for first, last, start, end in _day_runs(pieces):
            first_bar = before and first == days[0]
            last_bar = after and last == days[-1]
            # Une suite de jours entiers (des heures qui prennent le matin et l'après-midi) fait une
            # seule barre, comme une étape de toute la journée (recette R23-11, D-634).
            run = tuple(day for day in days if first <= day <= last)
            shown_days = "" if len(run) == 1 else days_text(first, last)
            placed.append(
                (None, span, None, start, end, first_bar, last_bar, label, shown_days, None, run)
            )
    for absence in absences:
        away = Away.of(absence)
        days = [day for day in shown if away.span.covers(day)]
        if not days:
            continue
        before, after = away.span.start_date < days[0], away.span.end_date > days[-1]
        begin, finish = away.span.minutes()
        start = 2 * columns[days[0]] + (1 if begin >= NOON and not before else 0)
        end = 2 * columns[days[-1]] + (0 if finish <= NOON and not after else 1)
        placed.append((None, None, away, start, end, before, after, away.label, "", None, ()))
    for meeting in meetings:
        span = meeting.span()
        days = [day for day in shown if span.covers(day)]
        if not days:
            continue
        before, after = span.start_date < days[0], span.end_date > days[-1]
        begin, finish = span.minutes()
        start = 2 * columns[days[0]] + (1 if begin >= NOON and not before else 0)
        end = 2 * columns[days[-1]] + (0 if finish <= NOON and not after else 1)
        placed.append((None, None, None, start, end, before, after, "", "", meeting, ()))
    starts = [item[3] for item in placed]
    bars = []
    for entry, span, away, start, end, before, after, label, shown_days, meeting, run in placed:
        run = run or ()  # les jours d'une barre d'étape d'une partie du jour seulement
        if away:
            bars.append(Bar(None, start + 1, end - start + 1, before, after, away=away))
            continue
        # La barre s'allonge pour son libellé jusqu'à la barre suivante ; la rallonge n'est pas
        # du temps pris : la vraie durée reste pleine, la rallonge sans cadre ni fond, seul le
        # texte y déborde (décision 28, D-633). Une étape d'une partie du jour aussi.
        length = end - start + 1
        room = min((other for other in starts if other > end), default=halves) - start
        if meeting:  # « Séance – Point avec l'architecte » (``meetings.label``)
            label = f"{meeting.get_kind_display()} – {meeting.title}"
        wanted = label_halves(label, len(shown), lane_px)
        width = max(length, min(wanted, room))
        fill = length if width > length else 0
        # Faute de place, le libellé passe sur deux lignes dans la même hauteur (R25-1, D-633) :
        # seulement si son texte le plus court (sans la sorte, que la barre étroite cache) ne
        # tient pas sur une ligne ; sinon il garde sa taille. ``roomy`` : il y tient dès 1440 px de
        # large (D-726).
        if entry is not None:
            short = entry.intervention.location.building.street_line
        else:
            short = meeting.title if meeting else label
        tight = label_halves(short, len(shown), lane_px) > width
        roomy = tight and label_halves(short, len(shown), lane_px * LARGE_SCREEN_LANE) <= width
        if meeting:
            bars.append(
                Bar(
                    None,
                    start + 1,
                    width,
                    before,
                    after,
                    meeting.place,
                    meeting=meeting,
                    fill=fill,
                    tight=tight,
                    roomy=roomy,
                )
            )
            continue
        place = entry.intervention.location.building.street_line if entry else span.place
        bars.append(
            Bar(
                entry,
                start + 1,
                width,
                before,
                after,
                place,
                site=span,
                days=shown_days,
                fill=fill,
                day=run[0] if len(run) == 1 else None,
                closed=span is not None and span.key in stranded,
                tight=tight,
                roomy=roomy,
                run=run,
            )
        )
    return sorted(bars, key=lambda bar: (bar.start, bar.order))


@dataclass
class Row:
    worker: object
    cells: list[Cell]
    marker: object = None  # couleur et initiales en tête de ligne (FR-022 de 002)
    bars: list[Bar] = field(default_factory=list)
    presence: object = None  # état du jour (D-181), lu pour le tableau de bord seulement
    absences: tuple = ()  # ses absences de la semaine (D-626), pour la semaine au téléphone
    # Ses demi-journées non travaillées des jours montrés (D-831), à partir de 1 : hachurées.
    off_halves: tuple = ()
    off_days: str = ""  # les mêmes, lues : « vendredi », « mercredi après-midi »

    @property
    def lines(self) -> int:
        """Lignes de barres : une, ou autant que de barres qui se croisent, l'une sous l'autre."""
        halves = (half for bar in self.bars for half in range(bar.start, bar.start + bar.span))
        return max(Counter(halves).values(), default=1)

    @property
    def note(self) -> str:
        return worker_note(self.worker)

    @property
    def is_present(self) -> bool:
        """« En poste » ou « En intervention » aujourd'hui : le point vert de s1-13 (lot L8)."""
        return self.presence is not None and self.presence.tone in ("ok", "live")

    @property
    def away(self) -> str:
        """« En congé jusqu'au 24.12 » ou « Absent aujourd'hui » (spec 010, FR-026, lot L6), sous le
        nom au tableau de bord ; vide sinon."""
        if self.presence is None or self.presence.tone != "warn":
            return ""
        return self.presence.label


def _day_part(entry: Entry) -> tuple:
    """Ordre d'un jour, comme la page du jour (R-32, ``agenda._day_order``) : le matin et ses
    heures, puis « journée », puis l'après-midi et ses heures ; par début, fin et numéro."""
    start = entry.order[0]
    whole = Appointment.of(entry.intervention).slot == AppointmentSlot.JOURNEE
    return (1 if whole else 0 if start < NOON else 2, *entry.order)


@dataclass(frozen=True)
class DayVisit:
    """Une intervention d'un jour de la semaine au téléphone (R-135) : une seule fois, avec le
    repère de chacun de ses intervenants."""

    entry: Entry
    people: tuple
    away: tuple = ()  # « Noé Exemple est absent ce matin-là » (recette R28-6, D-626)


@dataclass(frozen=True)
class DaySite:
    """Une étape de chantier d'un jour de la semaine au téléphone : une seule fois, avec le
    repère de toute son équipe ce jour-là."""

    span: sites.SiteSpan
    people: tuple
    closed: bool = False  # tous ses jours fermés : « Fermé », à déplacer (R28-2, D-629)
    away: tuple = ()  # « Noé Exemple ne travaille pas ce jour-là » (R28-21, D-831)


@dataclass(frozen=True)
class DayMeeting:
    """Un rendez-vous simple d'un jour de la semaine au téléphone (spécification 025, R13) : une
    seule fois, avec le repère de chacune de ses personnes, à son heure parmi les interventions."""

    meeting: Meeting
    people: tuple
    away: tuple = ()  # « Noé Exemple est absent ce matin-là » (recette R28-6, D-626)

    @property
    def when(self) -> str:
        return self.meeting.span().when(spaced=True)

    @property
    def order(self) -> tuple:
        return (*meetings.day_order(self.meeting)[:3], f"~{self.meeting.pk:09d}")


def _bar_days(bar, occupied: Opening, shown=()) -> list[date]:
    """Jours d'une barre d'étape dans la semaine au téléphone (R-135) : une étape d'une partie
    du jour a une barre par jour ou par suite de jours entiers (spec 024, R23-11), qui ne compte
    que pour les siens ; une étape dont tous les jours sont fermés, ses jours montrés (R28-2) ;
    sinon, les jours que l'étape occupe."""
    if bar.closed:
        return [day for day in shown if bar.site.start <= day <= bar.site.end]
    if bar.run:
        return list(bar.run)
    return occupied.site_days(bar.site.start, bar.site.end, bar.site.moment)


@dataclass(frozen=True)
class DayAway:
    """Un absent d'un jour de la semaine au téléphone : son repère et son absence."""

    marker: object
    away: Away

    @property
    def what(self) -> str:
        """« congé », « absent, matin » : jamais le motif (FR-012, D-462)."""
        what = self.away.label.lower()
        if self.away.span.slot != AppointmentSlot.JOURNEE:
            what = f"{what}, {self.away.when}"
        return what

    @property
    def text(self) -> str:
        """« Tom T. (congé) » à l'écran ; le nom entier est lu par les lecteurs d'écran."""
        return f"{self.marker.short_name} ({self.what})"


@dataclass(frozen=True)
class WeekDay:
    """Un jour de la semaine au téléphone (R-135 de la relecture de l'iPhone, B-G2) : son titre,
    « Fermé » s'il l'est, ses interventions par heure, ses étapes de chantier et ses absents ;
    ``folded`` : jour passé de la semaine en cours, replié."""

    day: date
    closed: str
    today: bool
    folded: bool
    visits: tuple = ()
    sites: tuple = ()
    absent: tuple = ()
    offers: tuple = ()  # offres à rendre ce jour, en tête (recette R26-4)

    @property
    def title(self) -> str:
        """« Lundi 21.12 »."""
        return short_date(self.day).capitalize()

    @property
    def summary(self) -> str:
        """Ce que le titre d'un jour replié annonce : « 2 interventions, 1 étape de chantier »."""
        held = sum(1 for visit in self.visits if isinstance(visit, DayMeeting))
        parts = [
            f"{count} {word}{'s' if count > 1 and word[-1] != 's' else ''}{rest}"
            for count, word, rest in (
                (len(self.offers), "offre", " à rendre"),
                (len(self.visits) - held, "intervention", ""),
                (held, "rendez-vous", ""),
                (len(self.sites), "étape", " de chantier"),
                (len(self.absent), "absent", ""),
            )
            if count
        ]
        return ", ".join(parts) or "Rien de planifié"


@dataclass
class OfficeWeek:
    monday: date
    rows: list[Row]
    today: date
    days: list[date] = field(init=False)
    # Jours en colonnes : ceux où l'entreprise est ouverte, et tout jour avec un rendez-vous.
    shown: list[date] = field(init=False)
    # Jours fériés observés et fermetures de la semaine (lot F4) ; connus si le canton est choisi.
    holidays: dict[date, str] = field(default_factory=dict)
    holidays_known: bool = True
    # Jours ouvrés et horaires de la semaine (D-271, spec 024) : ceux qu'une étape de chantier
    # occupe vraiment, selon son moment.
    occupied: Opening = field(default_factory=lambda: Opening(frozenset()))
    # Demi-journées travaillées de chacun (lot F6, D-268), lues une fois (D-626).
    worked: object = None
    # Étapes dont tous les jours sont fermés (R28-2, D-629).
    stranded: frozenset = frozenset()
    # Offres à rendre de la semaine, par jour (recette R26-4) : elles n'ont personne, donc une
    # rangée à elles en tête de la grille et en tête de chaque jour au téléphone.
    offers: dict = field(default_factory=dict)

    def __post_init__(self):
        self.days = [self.monday + timedelta(days=n) for n in range(7)]
        self.shown = list(self.days)

    @property
    def offer_bars(self) -> list[tuple[int, object]]:
        """Les offres des jours montrés, chacune avec sa première demi-journée : une case d'un jour
        dans la rangée « Offres à rendre », à la même place sur tablette (``dat-``) qu'au bureau
        (``at-``) (R26-4)."""
        return [
            (2 * column + 1, offer)
            for column, day in enumerate(self.shown)
            for offer in self.offers.get(day, ())
        ]

    @property
    def lines(self) -> int:
        """Lignes de barres des intervenants : au bureau, elles se partagent la hauteur de la carte
        ou de l'écran (« lines-N » de site.css, D-726)."""
        return sum(row.lines for row in self.rows)

    @property
    def offer_lines(self) -> int:
        """Celles de la rangée « Offres à rendre » : les offres d'un même jour, l'une sous
        l'autre ; aucune sans offre."""
        return max(Counter(start for start, _offer in self.offer_bars).values(), default=0)

    @property
    def headers(self) -> list[tuple[date, str]]:
        """Colonnes : chaque jour montré et, s'il est fermé, le nom du jour férié ou de la
        fermeture (en-tête « Fermé · nom »)."""
        return [(day, self.holidays.get(day, "")) for day in self.shown]

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def label(self) -> str:
        return week_label(self.monday)

    @property
    def title(self) -> str:
        return week_title(self.monday)

    @property
    def is_current(self) -> bool:
        return self.today in self.days

    @property
    def dates(self) -> str:
        """Le titre sans « Semaine du » (« 14 au 20 décembre 2026 »), quand la place manque."""
        return self.title.removeprefix(TITLE_LEAD)

    @property
    def two_years(self) -> bool:
        """Semaine à cheval sur deux années : son titre, le plus long, dit deux fois l'année."""
        return self.monday.year != (self.monday + timedelta(days=6)).year

    @property
    def today_column(self) -> int:
        """Colonne du jour en cours parmi les jours montrés (à partir de 1), sinon 0."""
        return self.shown.index(self.today) + 1 if self.today in self.shown else 0

    @property
    def has_entries(self) -> bool:
        """Un travail, un chantier, un rendez-vous ou une absence cette semaine (R29-7)."""
        return bool(self.offers) or any(row.bars for row in self.rows)

    @property
    def by_day(self) -> list[WeekDay]:
        """La semaine au téléphone (R-135, B-G2), un jour montré après l'autre : ses
        interventions par heure, chacune une fois avec les repères de ses intervenants ; ses
        étapes de chantier, chacune une fois avec toute son équipe ; ses absents. Lue sur les
        lignes : le planning d'une personne n'y garde que les siens."""
        found = []
        for day in self.shown:
            index = self.days.index(day)
            visits: dict[int, tuple] = {}
            held: dict[int, tuple] = {}
            steps: dict[int, tuple] = {}
            absent = []
            for row in self.rows:
                for entry in row.cells[index]:
                    found_visit = visits.setdefault(entry.intervention.pk, (entry, [], []))
                    found_visit[1].append(row.marker)
                    sentence = _away_on(row, Appointment.of(entry.intervention), day, self.worked)
                    if sentence:
                        found_visit[2].append(sentence)
                for bar in row.bars:
                    if bar.meeting and bar.meeting.span().covers(day):
                        found_meeting = held.setdefault(bar.meeting.pk, (bar.meeting, [], []))
                        found_meeting[1].append(row.marker)
                        sentence = _away_on(row, bar.meeting.span(), day, self.worked)
                        if sentence:
                            found_meeting[2].append(sentence)
                    elif bar.site and day in _bar_days(bar, self.occupied, self.shown):
                        found_step = steps.setdefault(bar.site.key, (bar.site, [], []))
                        found_step[1].append(row.marker)
                        if self.worked and self.worked.of(row.worker.pk, day).none:
                            found_step[2].append(f"{row.marker.name} ne travaille pas ce jour-là")
                    elif bar.away and bar.away.span.covers(day) and day not in self.holidays:
                        # Un jour fermé ne dit pas qui est absent : personne n'y travaille.
                        absent.append(DayAway(row.marker, bar.away))
            found.append(
                WeekDay(
                    day=day,
                    closed=self.holidays.get(day, ""),
                    today=day == self.today,
                    folded=self.is_current and day < self.today,
                    # Interventions et rendez-vous simples mêlés, dans l'ordre de la vue du jour.
                    visits=tuple(
                        sorted(
                            [
                                *(
                                    DayVisit(entry, tuple(people), tuple(gone))
                                    for entry, people, gone in visits.values()
                                ),
                                *(
                                    DayMeeting(meeting, tuple(people), tuple(gone))
                                    for meeting, people, gone in held.values()
                                ),
                            ],
                            key=_visit_order,
                        )
                    ),
                    # Les étapes d'un même chantier ensemble, dans leur ordre.
                    sites=tuple(
                        sorted(
                            (
                                DaySite(span, tuple(people), span.key in self.stranded, tuple(gone))
                                for span, people, gone in steps.values()
                            ),
                            key=lambda found: (found.span.number, found.span.position),
                        )
                    ),
                    absent=tuple(absent),
                    offers=tuple(self.offers.get(day, ())),
                )
            )
        return found


def _visit_order(visit) -> tuple:
    if isinstance(visit, DayMeeting):
        return visit.order
    return _day_part(visit.entry)


def _week_assignments(monday: date):
    """Affectations des interventions au planning qui touchent cette semaine."""
    return Assignment.objects.filter(
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=monday + timedelta(days=6),
        intervention__appointment_end_date__gte=monday,
    ).select_related("worker", "intervention__location__building")


def name_order(worker) -> tuple:
    """Ordre alphabétique des intervenants : nom, puis prénom, sans accents ni majuscules, comme
    la base range la page « Employés » : « Écrou » avec les E, pas après le Z (constat R44-12)."""
    return (fold(worker.last_name), fold(worker.first_name), worker.username)


def office_week(
    monday: date, *, today: date | None = None, lane_px: int = DASHBOARD_LANE_PX, extra=()
) -> OfficeWeek:
    """Une ligne par intervenant actif du terrain, plus ceux encore affectés cette semaine,
    puis une par sous-traitant qui a une étape dans la semaine (lot F11, R8).

    ``lane_px`` : largeur des jours à l'écran de référence, pour la longueur des barres."""
    week = OfficeWeek(monday=monday, rows=[], today=today or _current_day())
    assignments = list(_week_assignments(monday))
    workers = {
        worker.pk: worker
        for worker in get_user_model().objects.reachable().filter(is_field_worker=True)
    }
    # La personne dont on regarde le planning a sa ligne, le bureau compris (R29-4, D-832).
    workers |= {person.pk: person for person in extra if person.pk not in workers}
    for assignment in assignments:
        workers.setdefault(assignment.worker_id, assignment.worker)
    # Rendez-vous simples (spécification 025, R3) : leurs personnes ont une ligne cette semaine,
    # comme une personne affectée à une intervention (le bureau et la Direction compris).
    found_meetings = list(meetings.in_period(week.days[0], week.days[-1]))
    held = [meeting for meeting in found_meetings if not meeting.is_offer]
    # Offres à rendre (recette R26-4) : au jour où elles sont à rendre, sans personne.
    for meeting in found_meetings:
        if meeting.is_offer:
            week.offers.setdefault(meeting.start_date, []).append(meeting)
    taken: dict[int, list] = {}
    for meeting in held:
        for person in meeting.people.all():
            workers.setdefault(person.pk, person)
            taken.setdefault(person.pk, []).append(meeting)
    # Étapes de chantier (lot F5, D-225) : sur la ligne de chaque intervenant de leur équipe,
    # aux jours qu'elles occupent (D-271) ; jamais une colonne de plus pour elles.
    spans: dict[int, list] = {}
    for span in sites.provider().spans(week.days[0], week.days[-1], today=week.today):
        spans.setdefault(span.worker_id, []).append(span)
    # Sous-traitants (lot F11, R8) : après les employés, par nom ; leur compte et leur
    # entreprise viennent avec l'étape (aucune lecture de plus).
    outside = sorted(
        {
            span.worker_id: span.worker
            for found in spans.values()
            for span in found
            if span.worker_id not in workers and span.worker.is_subcontractor
        }.values(),
        key=name_order,
    )
    people = [*sorted(workers.values(), key=name_order), *outside]
    cells = {worker.pk: [Cell(day) for day in week.days] for worker in people}
    marks = markers(people)
    for assignment in assignments:
        appointment = Appointment.of(assignment.intervention)
        for cell in cells[assignment.worker_id]:
            if appointment.covers(cell.day):
                cell.append(_entry(assignment.intervention))
    for worker in people:
        for cell in cells[worker.pk]:
            cell.sort(key=_order)
        week.rows.append(Row(worker=worker, cells=cells[worker.pk], marker=marks[worker.pk]))
    # Horaires de la semaine, lus une fois (spec 024, RV8) : jours ouverts et moitiés du jour.
    hours = _weekday_hours(company_hours())
    opened = _opened(hours)
    busy = {cell.day for row in week.rows for cell in row.cells if cell}
    busy |= {day for meeting in held for day in week.days if meeting.span().covers(day)}
    busy |= set(week.offers)  # une offre à rendre un samedi montre ce samedi (R26-4)
    # Étape dont tous les jours sont fermés (recette R28-2, D-629) : ses jours restent montrés,
    # même un samedi, avec sa barre « Fermé ».
    stranded = stranded_keys([span for found in spans.values() for span in found], hours)
    busy |= {
        day
        for found in spans.values()
        for span in found
        if span.key in stranded
        for day in week.days
        if span.start <= day <= span.end
    }
    week.shown = [day for day in week.days if day.weekday() in opened or day in busy]
    closed = closures.closed_days(week.days[0], week.days[-1])
    week.holidays, week.holidays_known = closed.days, closed.known
    occupied = Opening(working_days(week.days[0], week.days[-1], opened, closed.days), hours)
    week.occupied = occupied
    # Absences (rang 13, D-481) : sur la ligne de chacun, comme au mois et au jour ; une lecture.
    away: dict[int, list] = {}
    for absence in Absence.objects.filter(
        removed_at__isnull=True, start_date__lte=week.days[-1], end_date__gte=week.days[0]
    ):
        away.setdefault(absence.worker_id, []).append(absence)
    # Le bureau et la Direction, sur la ligne de leurs rendez-vous : leur congé accepté aussi
    # (relecture de f4 n° 7) ; une lecture, seulement quand la semaine montre l'un d'eux.
    office = [row.worker.pk for row in week.rows if not row.worker.is_field_worker]
    for absence in meetings.office_absences(office, week.days[0], week.days[-1]):
        away.setdefault(absence.worker_id, []).append(absence)
    week.worked = schedules.half_days(
        [row.worker.pk for row in week.rows], week.days[0], week.days[-1]
    )
    week.stranded = stranded
    for row in week.rows:
        mine = spans.get(row.worker.pk, ())
        row.absences = tuple(away.get(row.worker.pk, ()))
        row.off_halves, row.off_days = _off_halves(row.worker.pk, week)
        row.bars = [
            _with_absence(bar, row, week)
            for bar in _bars(
                row.cells,
                week.shown,
                lane_px,
                mine,
                occupied,
                row.absences,
                taken.get(row.worker.pk, ()),
                stranded,
            )
        ]
    # Sous-traitant (lot F11, R8) : une ligne seulement si une de ses étapes occupe un jour
    # montré ; une étape sur des jours cachés seulement (samedi, jour férié) n'en donne aucune.
    week.rows = [row for row in week.rows if row.bars or row.worker.pk in workers]
    return week


def _off_halves(worker_id: int, week: OfficeWeek) -> tuple[tuple, str]:
    """Les demi-journées que la personne ne travaille pas (temps partiel, recette R44-1, D-831),
    parmi les jours montrés où l'entreprise est ouverte : leurs places dans la grille, puis les
    mots lus."""
    places, words = [], []
    for column, day in enumerate(week.shown):
        if day not in week.occupied.days:
            continue
        for period in off_periods(week.worked.of(worker_id, day)):
            first = 2 * column + 1
            if period != AppointmentSlot.APRES_MIDI:
                places.append(first)
            if period != AppointmentSlot.MATIN:
                places.append(first + 1)
            when = "" if period == AppointmentSlot.JOURNEE else f" {SHORT[period]}"
            words.append(f"{WEEKDAYS[day.weekday()].lower()}{when}")
    return tuple(places), ", ".join(words)


def _bar_span(bar: Bar) -> Appointment:
    """Les jours et le moment d'une barre de travail : intervention, rendez-vous ou étape (les
    jours de sa barre pour une étape d'une partie du jour, spec 024, R23-11)."""
    if bar.entry:
        return Appointment.of(bar.entry.intervention)
    if bar.meeting:
        return bar.meeting.span()
    moment = bar.site.moment
    first, last = (bar.run[0], bar.run[-1]) if bar.run else (bar.site.start, bar.site.end)
    return Appointment(first, last, moment.slot, moment.start_time, moment.end_time)


def _with_absence(bar: Bar, row: Row, week: OfficeWeek) -> Bar:
    """Recette R28-6, R46-3 (D-626) : une intervention, un rendez-vous ou une étape posés sur une
    absence de la personne de la ligne, ou (sauf une étape, que l'équipe fait sans elle) sur une
    demi-journée qu'elle ne travaille pas, aux jours montrés : la barre le dit, comme deux
    rendez-vous à la même heure."""
    if bar.away or not (bar.entry or bar.meeting or bar.site):
        return bar
    span = _bar_span(bar)
    first, last = max(span.start_date, week.shown[0]), min(span.end_date, week.shown[-1])
    if first > last:
        return bar
    seen = Appointment(first, last, span.slot, span.start_time, span.end_time)
    halves = None if bar.site else week.worked
    off = first_off(seen, row.absences, halves, row.worker.pk)
    if off is None:
        return bar
    return replace(bar, absent=off.sentence(row.marker.name if row.marker else str(row.worker)))


def _away_on(row: Row, span: Appointment, day: date, worked) -> str:
    """« Noé Exemple est absent ce matin-là » pour un jour de la semaine au téléphone (D-626)."""
    off = first_off(on_day(span, day), row.absences, worked, row.worker.pk)
    return off.sentence(row.marker.name, dated=False) if off else ""


def with_presences(week: OfficeWeek) -> OfficeWeek:
    """Ajoute à chaque ligne l'état du moment de l'employé (point vert du tableau de bord), lu en
    une fois pour toute la semaine : jamais une requête par personne. Le même qu'à « Employés » :
    plus de point vert quand la journée est finie (recette R23-16)."""
    workers = [row.worker for row in week.rows]
    states = extensions.presences(workers, week.today, at=timezone.localtime())
    for row in week.rows:
        row.presence = states.get(row.worker.pk)
    return week


@dataclass(frozen=True)
class SiteCard:
    """Carte verte d'une étape de chantier au terrain (s1-07, FR-023) : « Étape n sur N » et
    ses segments ; ``day`` : son prochain jour occupé, dans « À venir », d'où partent ses dates
    (« 29.12 – 31.12 », recette R30-2)."""

    span: sites.SiteSpan
    day: date | None = None

    @property
    def drawn(self) -> tuple[str, ...]:
        """Segments dessinés (T-A9, D-359) : allumés jusqu'à l'étape de la carte, comme
        « Étape 2 sur 3 » de s1-07 ; son étape en contour (``NEXT``) tant qu'elle n'a pas
        commencé ; les suivantes éteintes. Une étape en retard reste rouge. Les nombres lus
        restent les vrais états (``SiteSpan.segments_text``)."""
        drawn = []
        for index, state in enumerate(self.span.segments, start=1):
            if state == sites.LATE:
                drawn.append(state)
            elif index > self.span.position:
                drawn.append(sites.TODO)
            elif index == self.span.position and state == sites.TODO:
                drawn.append(NEXT)
            else:
                drawn.append(state)
        return tuple(drawn)


# Segment de l'étape d'une carte qui n'a pas encore commencé : dessiné en contour (T-A9).
NEXT = "next"


@dataclass(frozen=True)
class MeetingCard:
    """Carte d'un rendez-vous simple au terrain (spécification 025, FR-010) : sa sorte, son titre,
    son moment, son lieu et sa note ; jamais « Démarrer » ni rapport, jamais dans « Pas encore
    terminées ». ``day`` : son premier jour à venir, dans « À venir »."""

    meeting: Meeting
    day: date | None = None

    @property
    def when(self) -> str:
        """« 10:00 – 11:30 », « Matin » : le moment, comme une carte d'intervention."""
        return self.meeting.span().when(spaced=True)

    @property
    def days(self) -> str:
        return span_days(self.meeting.span())

    @property
    def order(self) -> tuple:
        return meetings.day_order(self.meeting)[:3]


@dataclass
class Day:
    day: date
    entries: list[Entry]
    # Étapes de chantier qui occupent ce jour (lot F5, D-271).
    sites: list[SiteCard] = field(default_factory=list)
    today: bool = False
    # Rendez-vous simples de ce jour (spécification 025, FR-010).
    meetings: list[MeetingCard] = field(default_factory=list)
    # Pourquoi ce jour n'a pas de travail (T-A20) : « Fermé · Noël », « Congé »,
    # « Formation le matin », « Non travaillé ».
    note: str = ""
    folded: bool = False  # jour passé de la semaine en cours, replié (R30-6, D-832)

    @property
    def count_words(self) -> str:
        """Ce que dit un jour replié : « 2 interventions, 1 étape de chantier »."""
        parts = [
            f"{count} {one if count == 1 else many}"
            for count, one, many in (
                (len(self.entries), "intervention", "interventions"),
                (len(self.meetings), "rendez-vous", "rendez-vous"),
                (len(self.sites), "étape de chantier", "étapes de chantier"),
            )
            if count
        ]
        return ", ".join(parts)

    @property
    def name(self) -> str:
        """« Lundi 21.12.2026 » : la forme longue des dates (D-393), majuscule en début de ligne."""
        text = long_date(self.day)
        return text[:1].upper() + text[1:]

    @property
    def items(self) -> list:
        """Cartes du jour : aujourd'hui, l'intervention en tête (D-359) ; puis ses étapes et
        ses interventions dans l'ordre de la journée (spec 024, R7 ; D-531), les rendez-vous
        simples à leur heure."""
        return day_items(self.entries, self.sites, lead=self.today, meetings=self.meetings)


@dataclass
class WorkerWeek:
    monday: date
    days: list[Day]  # les jours qui ont une carte
    # Chaque jour ouvré, et tout jour qui a une carte, dans l'ordre (T-A20).
    calendar: list[Day] = field(default_factory=list)

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def label(self) -> str:
        return week_label(self.monday)

    @property
    def dates(self) -> str:
        """« 14 au 20 décembre 2026 » : la barre de « Mes heures » (T-A7)."""
        return week_title(self.monday).removeprefix(TITLE_LEAD)


def shown_interventions(*, week=None, lists=None, worker_week=None, visits=()) -> list:
    """Interventions affichées par une page du planning : de quoi lire, en une fois, l'état
    de leurs urgences ouvertes (spec 004, FR-023 ; ``extensions.urgent_states``)."""
    found = list(visits)
    if week is not None:
        found += [bar.entry.intervention for row in week.rows for bar in row.bars if bar.entry]
    if lists is not None:
        found += [entry.intervention for entry in (*lists.today, *lists.upcoming, *lists.late)]
    if worker_week is not None:
        found += [entry.intervention for day in worker_week.days for entry in day.entries]
    return list({item.pk: item for item in found}.values())


def worker_week(worker, monday: date, *, today: date | None = None) -> WorkerWeek:
    """Les jours de la semaine où cet intervenant a une intervention ou une étape de chantier
    (aux jours qu'elle occupe, D-271), dans l'ordre ; et son calendrier : chaque jour ouvré,
    avec la raison d'un jour sans travail (T-A20)."""
    interventions = [
        assignment.intervention for assignment in _week_assignments(monday).filter(worker=worker)
    ]
    sunday = monday + timedelta(days=6)
    current = today or _current_day()
    spans = sites.provider().spans(monday, sunday, worker=worker, today=current)
    closed = closures.closed_days(monday, sunday)
    # Jours qu'occupe chaque étape selon son moment, ceux du bureau (spec 024, FR-008, R4) ;
    # horaires et fermetures lus une fois pour la page.
    occupied = opening(monday, sunday, closed.days)
    opened = _opened(occupied.hours)
    taken = [(span, set(occupied.site_days(span.start, span.end, span.moment))) for span in spans]
    notes = _day_notes(worker, monday, sunday, closed)
    held = meetings.for_person(worker, monday, sunday)
    days, calendar = [], []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        entries = [_entry(i) for i in interventions if Appointment.of(i).covers(day)]
        cards = [SiteCard(span) for span, its_days in taken if day in its_days]
        entries.sort(key=_order)
        found = Day(entries=entries, sites=cards, today=day == current, day=day)
        # Rendez-vous simples (spécification 025, FR-010), à leur heure parmi les interventions.
        found.meetings = [MeetingCard(m) for m in held if m.span().covers(day)]
        found.note = notes.get(day, "")
        if entries or cards or found.meetings:
            days.append(found)
        if entries or cards or found.meetings or day.weekday() in opened:
            calendar.append(found)
    for found in calendar:
        past = monday <= current <= sunday and found.day < current
        found.folded = past and bool(found.items)  # rien ce jour-là : une ligne suffit
    return WorkerWeek(monday=monday, days=days, calendar=calendar)


# Motifs neutres (FR-012), mots de « Mes heures ».
ABSENT = {
    AbsenceReason.CONGE: "Congé",
    AbsenceReason.FORMATION: "Formation",
    AbsenceReason.AUTRE: "Absence",
}
HALF_DAY = {AppointmentSlot.MATIN: " le matin", AppointmentSlot.APRES_MIDI: " l'après-midi"}


def _day_notes(worker, first: date, last: date, closed: closures.ClosedDays) -> dict[date, str]:
    """Raison d'un jour sans travail (T-A20) : le jour fermé l'emporte (« Fermé · Noël »,
    comme le planning du bureau), puis ses absences, puis son horaire (« Non travaillé »,
    comme « Mes heures »). Une lecture des absences ; les horaires, une lecture au plus."""
    away: dict[date, list[str]] = {}
    found = Absence.objects.filter(
        worker=worker, removed_at__isnull=True, start_date__lte=last, end_date__gte=first
    ).order_by("start_date", "pk")
    for absence in found:
        text = ABSENT.get(absence.reason, "Absence") + HALF_DAY.get(absence.period, "")
        day = max(absence.start_date, first)
        while day <= min(absence.end_date, last):
            away.setdefault(day, []).append(text)
            day += timedelta(days=1)
    worked = schedules.half_days([worker.pk], first, last)
    notes = {}
    day = first
    while day <= last:
        if closed.name(day):
            notes[day] = f"Fermé · {closed.name(day)}"
        elif day in away:
            notes[day] = " · ".join(dict.fromkeys(away[day]))
        elif worked.of(worker.pk, day).none:
            notes[day] = "Non travaillé"
        day += timedelta(days=1)
    return notes


_AWAY_TODAY = {
    AbsenceReason.CONGE: "Vous êtes en congé",
    AbsenceReason.FORMATION: "Vous êtes en formation",
    AbsenceReason.AUTRE: "Votre absence est notée",
}
TODAY = "aujourd'hui"
_AWAY_WHEN = {AppointmentSlot.MATIN: "ce matin", AppointmentSlot.APRES_MIDI: "cet après-midi"}


def _away_today(worker, day: date) -> str:
    """En tête de l'accueil et de « Jour » de l'intervenant (recette R28-12, D-831)."""
    found = Absence.objects.filter(
        worker=worker, removed_at__isnull=True, start_date__lte=day, end_date__gte=day
    ).order_by("start_date", "pk")
    return ". ".join(
        f"{_AWAY_TODAY.get(absence.reason, _AWAY_TODAY[AbsenceReason.AUTRE])} "
        f"{_AWAY_WHEN.get(absence.period, TODAY)}"
        for absence in found
    )


# Minute de début de chaque jour du rendez-vous, calculée par la base (ordre de « À venir »).
START_MINUTE = Case(
    When(appointment_slot=AppointmentSlot.APRES_MIDI, then=Value(NOON)),
    When(
        appointment_slot=AppointmentSlot.HEURE,
        then=ExtractHour("start_time") * 60 + ExtractMinute("start_time"),
    ),
    default=Value(0),
    output_field=IntegerField(),
)


@dataclass
class WorkerLists:
    """« Mon planning » de l'intervenant (US4-1, FR-035, D-035), avec ses étapes de chantier
    (lot F5, FR-023, D-271, D-272)."""

    today: list[Entry]
    upcoming: list[Entry]
    late: list[Entry]
    sites_today: list[SiteCard] = field(default_factory=list)  # après celle en tête (D-359)
    sites_late: list[SiteCard] = field(default_factory=list)  # en tête de « Pas encore … »
    # « À venir » : étapes (par leur prochain jour occupé), interventions et rendez-vous simples,
    # dans l'ordre des dates, une étape avant le reste du même jour ; UPCOMING au plus.
    coming: list = field(default_factory=list)
    # Rendez-vous simples d'aujourd'hui (spécification 025, FR-010), à leur heure.
    meetings_today: list[MeetingCard] = field(default_factory=list)
    away_today: str = ""  # « Vous êtes en congé aujourd'hui » (recette R28-12, D-831)
    sites_url: str = ""  # liste de ses chantiers : tuile « Chantier » de l'accueil (T-A13)

    @property
    def lead(self) -> Entry | None:
        """En tête du jour (D-359) : l'intervention en cours, sinon la prochaine à démarrer."""
        return lead_entry(self.today)

    @property
    def today_items(self) -> list:
        """« Aujourd'hui » dans l'ordre de s1-07 (D-359) : l'intervention en tête, puis ses
        étapes de chantier, ses autres interventions et ses rendez-vous simples dans l'ordre de
        la journée (spec 024, R7 ; D-531)."""
        return day_items(self.today, self.sites_today, lead=True, meetings=self.meetings_today)

    @property
    def next_step(self) -> SiteCard | None:
        """« Votre prochaine étape », quand rien n'est prévu aujourd'hui (recette R39-3, R39-4 ;
        D-802) : seulement si aucune intervention ni aucun rendez-vous ne vient avant elle."""
        first = self.coming[0] if self.coming else None
        return first if isinstance(first, SiteCard) else None

    @property
    def site_count(self) -> int:
        """Compteur « Chantier » : chantiers distincts dont une de ses étapes occupe aujourd'hui."""
        return len({card.span.number for card in self.sites_today})

    @property
    def late_count(self) -> int:
        """Compteur « Pas terminées » : interventions passées et étapes en retard (D-272)."""
        return len(self.late) + len(self.sites_late)


def worker_lists(worker, *, today: date | None = None) -> WorkerLists:
    """Aujourd'hui (tout statut), les prochaines, et celles passées qui ne sont pas finies."""
    day = today or _current_day()
    mine = interventions_assigned_to(worker).select_related("location__building")
    current = mine.filter(appointment_start_date__lte=day, appointment_end_date__gte=day)
    later = mine.filter(appointment_start_date__gt=day)
    upcoming = later.annotate(start_minute=START_MINUTE).order_by(
        "appointment_start_date", "start_minute", "number"
    )[:UPCOMING]
    # « À poursuivre » sans nouvelle date (recette R12-4, D-758) : reste dans « Pas encore
    # terminées », compté sur la tuile, jusqu'à ce que le bureau lui donne une nouvelle date.
    late = (
        mine.filter(appointment_end_date__lt=day, status__in=(*FIELD_OPEN, Status.A_POURSUIVRE))
        .annotate(start_minute=START_MINUTE)
        .order_by("appointment_start_date", "start_minute", "number")
    )
    upcoming = [_entry(i) for i in upcoming]
    lists = WorkerLists(
        today=sorted((_entry(i) for i in current), key=_order),
        upcoming=upcoming,
        late=[_entry(i) for i in late],
        coming=list(upcoming),
    )
    _with_sites(lists, sites.provider().field(worker, day), day)
    _with_meetings(lists, worker, day)
    lists.away_today = _away_today(worker, day)
    return lists


def _coming_key(item) -> tuple:
    """Ordre de « À venir » : par date ; une étape avant le reste du même jour ; puis à l'heure."""
    if isinstance(item, SiteCard):
        return (item.day, 0)
    if isinstance(item, MeetingCard):
        return (item.day, 1, *item.order[1:])
    return (item.intervention.appointment_start_date, 1, *item.order[:2])


def _with_meetings(lists: WorkerLists, worker, day: date) -> None:
    """Ses rendez-vous simples (spécification 025, FR-010) : ceux d'aujourd'hui dans
    « Aujourd'hui », les suivants dans « À venir » ; jamais dans « Pas encore terminées »."""
    lists.meetings_today = [
        MeetingCard(meeting) for meeting in meetings.for_person(worker, day, day)
    ]
    coming = [
        MeetingCard(meeting, meeting.start_date)
        for meeting in meetings.coming_for(worker, day, UPCOMING)
    ]
    if coming:
        lists.coming = sorted([*lists.coming, *coming], key=_coming_key)[:UPCOMING]


def site_lists(worker, *, today: date | None = None) -> WorkerLists:
    """Les seules étapes de chantier de « Mon planning » (accueil du sous-traitant, lot F11,
    R9) : mêmes jours et même répartition que pour un technicien de la même équipe, sans
    aucune lecture des interventions."""
    day = today or _current_day()
    lists = WorkerLists(today=[], upcoming=[], late=[])
    _with_sites(lists, sites.provider().field(worker, day), day)
    return lists


def _with_sites(lists: WorkerLists, found: sites.FieldSites, day: date) -> None:
    """Ses étapes : celles qui occupent aujourd'hui, les suivantes par leur prochain jour
    occupé (D-271), et celles en retard (D-272). Horaires et jours fermés ne sont lus que s'il
    a une étape à venir."""
    lists.sites_late = [SiteCard(span) for span in found.late]
    lists.sites_url = found.list_url
    if not found.ahead:
        return
    occupied = opening(day, day + sites.AHEAD)
    coming = []
    for span in found.ahead:
        days = occupied.site_days(span.start, span.end, span.moment)
        if not days:
            continue  # posée sur des jours fermés : fiche, liste et échéances seulement
        if days[0] == day:
            lists.sites_today.append(SiteCard(span))
            # Déjà commencée, elle continue : aussi dans « À venir », à son prochain jour occupé,
            # « 24.12 – 28.12 » (recette R30-1, D-632).
            later = [found_day for found_day in days if found_day > day]
            if later:
                coming.append(SiteCard(span, later[0]))
        else:
            coming.append(SiteCard(span, days[0]))
    dated = [((card.day, 0), card) for card in coming]
    dated += [((entry.intervention.appointment_start_date, 1), entry) for entry in lists.upcoming]
    dated.sort(key=lambda pair: pair[0])
    lists.coming = [item for _, item in dated][:UPCOMING]


# Résumé de l'accueil du bureau ------------------------------------------------------------


def summary(*, today: date | None = None, interventions=None) -> dict[str, int]:
    """Vrais comptages (D-034) ; « À reprogrammer » et « À facturer » viennent du terrain (L3).

    « Interventions du jour » compte, comme la maquette (M4, D-138), toutes celles du jour au
    planning, faites comprises : autant que de lignes dans le bloc du même nom.
    """
    day = today or _current_day()
    queryset = Intervention.objects.all() if interventions is None else interventions
    of_the_day = Q(
        status__in=IN_PLANNING, appointment_start_date__lte=day, appointment_end_date__gte=day
    )
    return queryset.aggregate(
        a_planifier=Count("pk", filter=Q(status=Status.A_PLANIFIER)),
        urgentes=Count("pk", filter=Q(priority=Priority.URGENT, status__in=OPEN)),
        aujourdhui=Count("pk", filter=of_the_day),
        # « Dont urgentes » de l'accueil du téléphone (D-119, FR-040).
        urgentes_du_jour=Count("pk", filter=of_the_day & Q(priority=Priority.URGENT)),
        a_reprogrammer=Count("pk", filter=Q(status=Status.A_POURSUIVRE)),
        a_facturer=Count("pk", filter=Q(status=Status.TERMINEE)),
    )


# Tableau de bord du bureau (M4, D-131) ------------------------------------------------------

# Lignes des cartes du tableau de bord ; « Voir tout » mène à la liste complète. Deux urgentes,
# comme s1-13 : à côté du planning, la colonne de droite tient sur 1280 × 720 (D-207, D-138).
URGENT_ROWS = 2
URGENT_SCAN = 200
# Au plus huit urgentes envoyées : la page en montre autant qu'il y a de place (R23-7, D-829).
URGENT_READ = 8
TODAY_ROWS = 5


def day_word(day: date, today: date) -> str:
    """« Aujourd'hui », « Demain », « Hier », sinon « Lundi 21.12 »."""
    words = {today: "Aujourd'hui", today + timedelta(days=1): "Demain"}
    words[today - timedelta(days=1)] = "Hier"
    return words.get(day) or short_date(day).capitalize()


def moment(intervention, today: date) -> str:
    """Rendez-vous en bref (M4 : « Aujourd'hui – 14:00 ») ; sans rendez-vous, l'état."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return intervention.get_status_display()
    day = today if appointment.covers(today) else appointment.start_date
    if appointment.slot == AppointmentSlot.HEURE:
        part = f"{appointment.start_time:%H:%M}"
    else:
        part = appointment.when()
    return f"{day_word(day, today)} – {part}"


# Libellés courts des cartes du tableau de bord (M4) : le titre, coupé par la règle commune.
HEADLINE_CHARS = 24


@dataclass(frozen=True)
class DashLine:
    """Ligne d'une carte du tableau de bord : l'intervention et son rendez-vous en bref."""

    intervention: Intervention
    moment: str
    when: str = ""
    tone: str = ""  # icône d'état des interventions du jour (M4) : coche, horloge, alerte
    label: str = ""  # début de la description, devant la rue (urgentes)
    urgent_state: object = None  # état de l'urgence ouverte (spec 004, FR-023), sinon rien
    extra: bool = False  # une des deux lignes de plus d'un écran assez haut (décision 30)
    rest: bool = False  # au-delà : montrée seulement quand la colonne a la place (D-829)


DONE = (Status.TERMINEE, Status.FACTUREE, Status.NON_FACTURABLE)


def day_tone(intervention) -> str:
    """Faite (coche verte), urgente à faire (alerte rouge), en cours, à poursuivre, à faire."""
    if intervention.status in DONE:
        return "done"
    if intervention.is_urgent and intervention.status in BUSY:
        return "urgent"
    return {Status.EN_COURS: "live", Status.A_POURSUIVRE: "later"}.get(intervention.status, "todo")


def urgent_open(interventions, *, today: date | None = None) -> list[DashLine]:
    """Urgentes à traiter (D-034, FR-024 de la spec 004) : sans réponse et refusées d'abord,
    puis en attente, puis urgentes sans envoi, puis prises (états lus par
    ``extensions.urgent_states``) ; à rang égal, sans rendez-vous d'abord, puis dans l'ordre
    des rendez-vous. Les urgentes ouvertes sont peu nombreuses : lues en entier (au plus
    ``URGENT_SCAN``) pour les ranger, puis coupées à ``URGENT_READ`` : ``URGENT_ROWS`` toujours
    montrées, deux de plus marquées pour un écran assez haut (``extensions.MORE_ROWS``, décision
    30), le reste montré par « core/dash_fill.js » quand la colonne a la place (D-829)."""
    day = today or _current_day()
    found = list(
        interventions.filter(priority=Priority.URGENT, status__in=OPEN)
        .select_related("location__building")
        .annotate(start_minute=START_MINUTE)
        .order_by(
            F("appointment_start_date").asc(nulls_first=True),
            "start_minute",
            "created_at",
            "pk",
        )[:URGENT_SCAN]
    )
    states = extensions.urgent_states(found)
    found.sort(key=lambda i: states[i.pk].rank if i.pk in states else extensions.NO_DISPATCH_RANK)
    return [
        DashLine(
            i,
            moment(i, day),
            label=headline(i.title, HEADLINE_CHARS),
            urgent_state=states.get(i.pk),
            extra=index >= URGENT_ROWS,
            rest=index >= URGENT_ROWS + extensions.MORE_ROWS,
        )
        for index, i in enumerate(found[:URGENT_READ])
    ]


def urgent_days(first: date, last: date, *, worker=None) -> dict[date, list]:
    """Jours du planning du mois où une urgence ouverte a son rendez-vous (spec 004, FR-023) :
    l'état de chacune, la plus pressante d'abord. Deux lectures, quel que soit le mois.
    ``worker`` : celles où cette personne est affectée seulement (rang 15, D-483)."""
    found = Intervention.objects.filter(
        priority=Priority.URGENT,
        status__in=OPEN,
        appointment_start_date__lte=last,
        appointment_end_date__gte=first,
    )
    if worker is not None:
        mine = Assignment.objects.filter(worker=worker).values("intervention_id")
        found = found.filter(pk__in=mine)
    found = list(found.order_by("pk")[:URGENT_SCAN])
    states = extensions.urgent_states(found)
    days: dict[date, list] = {}
    for item in found:
        if item.pk not in states:
            continue
        day = max(item.appointment_start_date, first)
        while day <= min(item.appointment_end_date, last):
            days.setdefault(day, []).append(states[item.pk])
            day += timedelta(days=1)
    for shown in days.values():
        shown.sort(key=lambda state: state.rank)
    return days


# « Interventions du jour » : à faire ou en cours d'abord, puis la visite du jour finie (N-G5).
LEFT_FIRST = Case(
    When(status__in=BUSY, then=Value(0)), default=Value(1), output_field=IntegerField()
)


def today_interventions(interventions, *, today: date | None = None) -> list[DashLine]:
    """Interventions du jour au planning : en cours et à venir d'abord, puis celles dont la
    visite du jour est finie (terminées, à poursuivre), chacune dans l'ordre des rendez-vous
    (N-G5, décision 30 de la recette finale : à 16 h, les cinq du matin, finies, remplissaient
    le bloc)."""
    day = today or _current_day()
    found = (
        interventions.filter(
            status__in=IN_PLANNING,
            appointment_start_date__lte=day,
            appointment_end_date__gte=day,
        )
        .select_related("location__building")
        .annotate(start_minute=START_MINUTE, done_today=LEFT_FIRST)
        .order_by("done_today", "start_minute", "number")[: TODAY_ROWS + extensions.MORE_ROWS]
    )
    return [
        DashLine(
            i, moment(i, day), Appointment.of(i).when(), day_tone(i), extra=index >= TODAY_ROWS
        )
        for index, i in enumerate(found)
    ]


# Planning d'un jour (lot F12, spec 019, research.md R6, D-313) ------------------------------


@dataclass(frozen=True)
class TeamDay:
    """Ce que le planning de l'équipe montre un jour donné : les affectations (intervention,
    lieu et immeuble lus avec) et les étapes de chantier, une par intervenant de leur équipe
    montré ce jour-là. La carte du jour en fait ses lieux (``apps.fleet.places``)."""

    day: date
    assignments: tuple[Assignment, ...]
    spans: tuple[sites.SiteSpan, ...]


def _shown_workers(monday: date) -> set[int]:
    """Intervenants qui ont une ligne dans la semaine du bureau : les actifs du terrain, plus
    ceux encore affectés cette semaine (``office_week``), en une lecture."""
    assigned = _week_assignments(monday).values("worker_id")
    shown = (here_q() & Q(is_field_worker=True)) | Q(pk__in=assigned)
    return set(get_user_model().objects.filter(shown).values_list("pk", flat=True))


def team_day(day: date, *, today: date | None = None) -> TeamDay:
    """Le planning de l'équipe pour un seul jour, mêmes règles que la semaine du bureau : chaque
    affectation d'une intervention du planning (``IN_PLANNING``, jamais une annulée) dont le
    rendez-vous couvre ce jour, même un jour fermé ; chaque étape de chantier qui occupe ce jour
    ouvré (D-271), sur la ligne d'un intervenant montré. Horaires, jours fermés et intervenants
    ne sont lus que s'il y a une étape ce jour-là. ``today`` : le jour des états des étapes."""
    assignments = Assignment.objects.filter(
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=day,
        intervention__appointment_end_date__gte=day,
    ).select_related("worker", "intervention__location__building")
    found = tuple(assignments)
    spans = sites.provider().spans(day, day, today=today or _current_day())
    if not spans:
        return TeamDay(day, found, ())
    # Moment des étapes (spec 024, FR-008) : un jour sans la moitié qu'il couvre n'est pas occupé.
    occupied = opening(day, day)
    spans = [span for span in spans if occupied.site_days(day, day, span.moment)]
    if not spans:
        return TeamDay(day, found, ())
    shown = _shown_workers(monday_of(day))
    return TeamDay(day, found, tuple(span for span in spans if span.worker_id in shown))
