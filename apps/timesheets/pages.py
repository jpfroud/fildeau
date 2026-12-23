"""Ce que montrent « Mes heures » et la fiche des heures d'une personne (lot F6, spec 015,
FR-008, FR-009, FR-011, research.md R10).

Une lecture groupée (``days.read``) couvre la semaine montrée et le mois : un nombre fixe de
requêtes. Une semaine validée se lit dans son relevé ; le calcul du moment reste à côté pour
l'écart, que seule la fiche du bureau signale (FR-016).
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core.templatetags.texts import de
from apps.core.working_hours import CHIPS
from apps.interventions import fieldwork
from apps.interventions.access import interventions_visible_to
from apps.interventions.appointments import MONTHS, WEEKDAYS, long_date
from apps.interventions.availability import DayHours
from apps.interventions.models import Intervention, duration_label
from apps.interventions.planning import TITLE_LEAD, week_title
from apps.staff import schedules as staff_schedules
from apps.worksites.access import worksites_visible_to

from . import days, overtime, rules, sites
from .models import CorrectionRequest, RequestStatus

# État d'une semaine (FR-009) : libellé, ton de la pastille (research.md R10).
FUTURE = ("À venir", "off")
ONGOING = ("En cours", "live")
TO_VALIDATE = ("À valider", "warn")
# « Mes heures » dit qui valide (liste t1 n° 23, T-A18) ; le bureau garde « À valider ».
TO_VALIDATE_MINE = ("À valider par la Direction", "warn")
VALIDATED = ("Validée", "ok")
OUTSIDE = "off"  # « Avant l'entrée », « Après le départ » (D-611)
HALVES = {
    (True, True): "matin et après-midi",
    (True, False): "matin",
    (False, True): "après-midi",
    (False, False): "ne travaille pas",
}


def plus_text(minutes: int) -> str:
    """« + 3 h » d'heures supplémentaires comme s1-14, ou « 0 h »."""
    text = rules.hours_text(minutes)
    return f"+ {text}" if minutes > 0 else text


@dataclass(frozen=True)
class WeekState:
    """``due`` : faux quand la semaine n'a rien à valider, avant l'entrée ou après le départ."""

    label: str
    tone: str
    detail: str = ""
    due: bool = True


def week_state(
    monday: date, today: date, validation, employment: days.Employment, *, mine: bool = False
) -> WeekState:
    """« En cours », « À valider », « Validée le 21.12.2026 à 08:15 par … », « À venir » ; « Avant
    l'entrée » ou « Après le départ » pour une semaine entièrement hors de l'entreprise. ``mine`` :
    la semaine de qui la lit, « À valider par la Direction »."""
    if validation is not None:
        when = timezone.localtime(validation.validated_at)
        detail = (
            f"Validée le {when:%d.%m.%Y} à {when:%H:%M} par {validation.validated_by.display_name}"
        )
        return WeekState(*VALIDATED, detail)
    if outside := employment.outside(monday):
        return WeekState(outside, OUTSIDE, due=False)
    if monday > today:
        return WeekState(*FUTURE)
    if not employment.finished(monday, today):
        return WeekState(*ONGOING)
    return WeekState(*(TO_VALIDATE_MINE if mine else TO_VALIDATE))


@dataclass(frozen=True)
class ItemView:
    """Une intervention d'un jour (son numéro mène à ses heures, son travail à côté) ou des
    heures notées."""

    number: str
    text: str
    url: str = ""
    work: str = ""


@dataclass(frozen=True)
class SiteLine:
    """Un chantier du jour et sa part de la journée (recette R17-1, D-789) ; ``url`` : sa fiche,
    pour qui peut l'ouvrir."""

    name: str
    hours: str
    url: str = ""


@dataclass(frozen=True)
class DayView:
    """Un jour de la semaine montrée."""

    count: rules.DayCount
    today: bool
    future: bool
    links: dict[str, str] = field(default_factory=dict)
    works: dict[str, str] = field(default_factory=dict)
    sites: tuple[SiteLine, ...] = ()
    # Sa demande de correction en attente pour ce jour (constat R42-5, D-841) ; 0 sinon.
    asked: int = 0

    @property
    def day(self) -> date:
        return self.count.day

    @property
    def items(self) -> list[ItemView]:
        return [
            ItemView(
                item.number,
                item.text,
                self.links.get(item.number, ""),
                self.works.get(item.number, ""),
            )
            for item in self.count.items
        ]

    @property
    def base_text(self) -> str:
        return rules.hours_text(self.count.base)

    @property
    def extra_text(self) -> str:
        """« + 1 h 30 » d'heures supplémentaires, ou rien."""
        return plus_text(self.count.extra) if self.count.extra > 0 else ""

    @property
    def outside_text(self) -> str:
        return rules.hours_text(self.count.outside)

    @property
    def surplus_text(self) -> str:
        return rules.hours_text(self.count.surplus)

    @property
    def name(self) -> str:
        """« Lundi 21.12 »."""
        return f"{WEEKDAYS[self.day.weekday()].capitalize()} {self.day:%d.%m}"

    @property
    def full_name(self) -> str:
        """« lundi 21.12.2026 », lu par les lecteurs d'écran dans la grille."""
        return f"{WEEKDAYS[self.day.weekday()]} {self.day:%d.%m.%Y}"

    @property
    def short_name(self) -> str:
        return CHIPS[self.day.weekday()]

    @property
    def anchor(self) -> str:
        return f"j-{self.day:%Y-%m-%d}"


@dataclass(frozen=True)
class MonthView:
    """Totaux d'un mois : « Heures – Décembre 2026 » (s1-14, FR-036)."""

    first: date
    totals: rules.Totals

    @property
    def title(self) -> str:
        return f"{MONTHS[self.first.month - 1].capitalize()} {self.first.year}"

    @property
    def worked(self) -> str:
        return rules.hours_text(self.totals.total)

    @property
    def extra(self) -> str:
        """« + 6 h » comme s1-14, ou « 0 h » ; en vert au-dessus de zéro seulement (E-F3)."""
        return plus_text(self.totals.extra)

    @property
    def previous(self) -> date:
        return (self.first - timedelta(days=1)).replace(day=1)

    @property
    def next(self) -> date:
        return days.month_bounds(self.first)[1] + timedelta(days=1)


@dataclass(frozen=True)
class ScheduleLine:
    weekday: str
    text: str


@dataclass(frozen=True)
class Schedule:
    """Jours de travail en vigueur (FR-009, D-268) : sans ligne, chaque jour ouvert."""

    since: date | None
    lines: tuple[ScheduleLine, ...]


def schedule(worker_id: int, day: date, hours: dict[int, DayHours]) -> Schedule:
    """Les demi-journées travaillées de la ligne en vigueur ce jour-là, limitées aux plages de
    l'entreprise quand ses horaires sont saisis."""
    read = staff_schedules.half_days([worker_id], day, day)
    row = read.row(worker_id, day)
    lines = []
    for weekday, name in enumerate(WEEKDAYS):
        morning, afternoon = row.half_days(weekday) if row is not None else (True, True)
        company = hours.get(weekday)
        if company is not None:
            morning = morning and company.morning is not None
            afternoon = afternoon and company.afternoon is not None
        lines.append(ScheduleLine(name.capitalize(), HALVES[morning, afternoon]))
    return Schedule(row.valid_from if row is not None else None, tuple(lines))


@dataclass(frozen=True)
class PersonWeek:
    """La semaine d'une personne, son état, le mois en cours, ses jours de travail."""

    person: object
    monday: date
    today: date
    days: tuple[DayView, ...]
    totals: rules.Totals
    state: WeekState
    validation: object
    month: MonthView
    schedule: Schedule
    notices: tuple[str, ...]
    hours_set: bool = True
    holidays_known: bool = True

    @property
    def title(self) -> str:
        return week_title(self.monday)

    @property
    def dates(self) -> str:
        return self.title.removeprefix(TITLE_LEAD)

    @property
    def previous(self) -> date:
        return self.monday - timedelta(days=7)

    @property
    def next(self) -> date:
        return self.monday + timedelta(days=7)

    @property
    def total(self) -> str:
        return rules.hours_text(self.totals.total)

    @property
    def base(self) -> str:
        return rules.hours_text(self.totals.base)

    @property
    def extra(self) -> str:
        return plus_text(self.totals.extra)

    @property
    def surplus(self) -> str:
        return rules.hours_text(self.totals.surplus) if self.totals.surplus else ""

    @property
    def differs(self) -> bool:
        """Écart entre le relevé et le calcul du moment (fiche du bureau seulement, FR-016)."""
        return any(day.count.differs for day in self.days)


def item_links(viewer, people, start: date, end: date) -> dict[str, str]:
    """Où mène le numéro de chaque intervention de ces journées (E-G3, D-425) : au bureau, ses
    heures, où elles se corrigent ; à l'intervenant, sa fiche, seulement s'il la voit encore. Une
    requête, avec ou sans heures."""
    name = "interventions:hours" if viewer.allows("office") else "field:detail"
    numbers = (
        interventions_visible_to(viewer)
        .filter(
            time_entries__worker__in=people,
            time_entries__day__gte=start,
            time_entries__day__lte=end,
            time_entries__removed_at__isnull=True,
        )
        .values_list("number", flat=True)
        .distinct()
    )
    return {number: reverse(name, args=[number]) for number in numbers}


def item_works(people, start: date, end: date) -> dict[str, str]:
    """Le travail de chaque intervention de ces journées, à côté de son numéro (liste t1 n° 23,
    T-A18) : celles où ces personnes ont des heures, même quand la fiche n'est plus à elles."""
    found = (
        Intervention.objects.filter(
            time_entries__worker__in=people,
            time_entries__day__gte=start,
            time_entries__day__lte=end,
            time_entries__removed_at__isnull=True,
        )
        .only("number", "subject", "description")
        .distinct()
    )
    return {intervention.number: intervention.title for intervention in found}


def site_lines(person, sheet, monday: date, *, viewer, now) -> dict[date, tuple[SiteLine, ...]]:
    """Recette R17-1 (D-789) : chaque jour, les chantiers de la personne avec leur part de sa
    journée, lue dans ``sites.worker_days`` : le calcul de la fiche du chantier (D-683), jamais
    recopié. Le nom mène à la fiche pour qui peut l'ouvrir ; le total du jour ne change pas."""
    found = sites.worker_days(person, monday, monday + timedelta(days=6), now=now, sheet=sheet)
    numbers = {line.number for lines in found.values() for line in lines}
    if not numbers:
        return {}
    visible = set(
        worksites_visible_to(viewer).filter(number__in=numbers).values_list("number", flat=True)
    )
    return {
        day: tuple(
            SiteLine(line.name, line.text, line.url if line.number in visible else "")
            for line in lines
        )
        for day, lines in found.items()
    }


def month_shown(monday: date, today: date) -> date:
    """Un jour du mois de la carte quand ``?mois=`` manque (recette R44-6, D-653) : aujourd'hui
    pour la semaine en cours, sinon le jeudi de la semaine montrée, le mois qui en a le plus de
    jours. En janvier, la semaine du 14 au 20 décembre montre et exporte décembre."""
    return today if monday <= today <= monday + timedelta(days=6) else monday + timedelta(days=3)


@dataclass(frozen=True)
class RunningTimer:
    """Un chronomètre oublié : la phrase, et la page du travail pour qui peut l'ouvrir."""

    text: str
    url: str = ""
    number: str = ""
    started: datetime | None = None

    @property
    def reference(self) -> str:
        """Pour l'arrêter depuis la réponse à une demande (constat T2c-1) ; une lecture."""
        timer = fieldwork.timer_at(self.number, self.started)
        return timer.reference if timer else ""


# Au-delà, un chronomètre oublié se lit dans « Suivi » : la recherche reste bornée.
TIMER_WINDOW = timedelta(days=366)


def running_timer(person, *, viewer, now: datetime) -> RunningTimer | None:
    """Le chronomètre démarré un autre jour qui tourne encore sur un travail de la personne
    (constat R42-1, D-841) : dans la semaine, « Mes heures », la demande de correction et sa
    réponse. Rien pour celui d'aujourd'hui : il se voit sur l'accueil."""
    today = timezone.localtime(now).date()
    found = fieldwork.running_starts(
        [person.pk], today - TIMER_WINDOW, today - timedelta(days=1)
    ).get(person.pk)
    if found is None:
        return None
    started, number = found
    when = timezone.localtime(started)
    name = "interventions:detail" if viewer.allows("office") else "field:detail"
    visible = interventions_visible_to(viewer).filter(number=number).exists()
    return RunningTimer(
        f"Un chronomètre démarré le {long_date(when.date())} à {when:%H:%M} tourne encore : ses "
        "heures ne sont pas comptées tant qu'il n'est pas arrêté.",
        reverse(name, args=[number]) if visible else "",
        number,
        started,
    )


def person_week(
    person, monday: date, *, viewer, now: datetime, month: date | None = None
) -> PersonWeek:
    """La semaine du ``monday`` et le mois de ``month`` (le mois en cours sans valeur), en une
    lecture groupée ; ``viewer`` : qui la lit, pour les liens des interventions."""
    now = timezone.localtime(now)
    today = now.date()
    first, last = days.month_bounds(month or today)
    sunday = monday + timedelta(days=6)
    sheet = days.read([person], min(monday, first), max(sunday, last), now=now)
    week = sheet.week(person.pk, monday)
    validation = sheet.validation(person.pk, monday)
    links = item_links(viewer, [person], monday, sunday)
    works = item_works([person], monday, sunday)
    on_sites = site_lines(person, sheet, monday, viewer=viewer, now=now)
    asked = dict(
        CorrectionRequest.objects.filter(
            worker=person, status=RequestStatus.PENDING, day__range=(monday, sunday)
        ).values_list("day", "pk")
    )
    return PersonWeek(
        person=person,
        monday=monday,
        today=today,
        days=tuple(
            DayView(
                count,
                count.day == today,
                count.day > today,
                links,
                works,
                on_sites.get(count.day, ()),
                asked.get(count.day, 0),
            )
            for count in week
        ),
        totals=rules.totals(week),
        state=week_state(
            monday, today, validation, sheet.employments[person.pk], mine=viewer.pk == person.pk
        ),
        validation=validation,
        month=MonthView(first, rules.totals(sheet.span(person.pk, first, last))),
        schedule=schedule(person.pk, today, days.company_hours_by_weekday()),
        notices=tuple(sheet.notices),
        hours_set=sheet.hours_set,
        holidays_known=sheet.holidays_known,
    )


@dataclass(frozen=True)
class OvertimeRow:
    """Des heures supplémentaires notées de la semaine : texte, auteur, retrait permis ;
    ``removed`` : qui les a retirées et quand (elles restent lisibles, barrées, sans compter)."""

    text: str
    author: str
    remove_url: str = ""
    removed: str = ""


def overtime_rows(person, monday: date, *, validated: bool, remove_url) -> list[OvertimeRow]:
    """Les heures supplémentaires de la semaine, retirées comprises (constat R43-2, D-841) ;
    ``remove_url(entry)`` donne l'adresse du retrait, ou "" s'il n'est pas permis. Semaine
    validée : aucun retrait (FR-014)."""
    rows = []
    for entry in overtime.week_entries(person, monday, removed=True):
        text = f"{long_date(entry.day)}, {duration_label(entry.minutes)}"
        if entry.worksite_id:
            text += f", chantier {entry.worksite.number}"
        if entry.note:
            text += f" : {entry.note}"
        removed = ""
        if entry.removed_at is not None:
            when = timezone.localtime(entry.removed_at)
            removed = f"retirées par {entry.removed_by.display_name} le {when:%d.%m.%Y}"
        url = "" if validated or removed else remove_url(entry)
        rows.append(OvertimeRow(text, entry.entered_by.display_name, url, removed))
    return rows


# Demandes de correction (US5) : pastille de l'état, comme les états de s1-16.
REQUEST_TONES = {
    RequestStatus.PENDING: "warn",
    RequestStatus.ANSWERED: "ok",
    RequestStatus.WITHDRAWN: "off",
}


def _moment(value) -> str:
    return f"{timezone.localtime(value):%d.%m.%Y à %H:%M}"


@dataclass(frozen=True)
class RequestRow:
    """Une demande de correction : la personne, le jour, l'état, le message et la réponse."""

    pk: int
    person: str
    day: str
    sent: str
    status: str
    tone: str
    message: str
    answer: str = ""
    answered: str = ""
    week_url: str = ""
    answer_url: str = ""
    withdraw_url: str = ""
    counted: DayView | None = None


def request_days(items, *, viewer, now: datetime) -> dict[tuple[int, date], DayView]:
    """La journée de chaque demande en attente (E-G3, D-429) : ce qui y est compté se lit à côté
    du message. Une lecture groupée pour toutes, rien pour les demandes traitées ou retirées."""
    waiting = [item for item in items if item.is_pending]
    if not waiting:
        return {}
    people = {item.worker_id: item.worker for item in waiting}
    first, last = min(item.day for item in waiting), max(item.day for item in waiting)
    sheet = days.read(people.values(), first, last, now=now)
    links = item_links(viewer, list(people), first, last)
    works = item_works(list(people), first, last)
    return {
        (item.worker_id, item.day): DayView(
            sheet.day(item.worker_id, item.day), item.day == sheet.today, False, links, works
        )
        for item in waiting
    }


def day_view(person, day: date, *, viewer, now: datetime) -> DayView:
    """La journée d'une personne, à côté d'un formulaire de ses heures (décision 14)."""
    sheet = days.read([person], day, day, now=now)
    links, works = item_links(viewer, [person], day, day), item_works([person], day, day)
    return DayView(sheet.day(person.pk, day), day == sheet.today, day > sheet.today, links, works)


def request_row(
    item: CorrectionRequest, *, week_url="", answer_url="", withdraw_url="", counted=None
):
    """« mardi 22.12.2026 », envoyée le…, « En attente » ; la réponse et qui l'a donnée ;
    ``counted`` : la journée concernée."""
    answered = ""
    if item.status == RequestStatus.ANSWERED:
        answered = f"Réponse {de(item.answered_by.display_name)} le {_moment(item.answered_at)}"
    elif item.status == RequestStatus.WITHDRAWN:
        answered = f"Retirée le {_moment(item.withdrawn_at)}"
    return RequestRow(
        pk=item.pk,
        person=item.worker.display_name,
        day=long_date(item.day),
        sent=f"Envoyée le {_moment(item.created_at)}",
        status=item.get_status_display(),
        tone=REQUEST_TONES.get(item.status, "off"),
        message=item.message,
        answer=item.answer,
        answered=answered,
        week_url=week_url,
        answer_url=answer_url if item.is_pending else "",
        withdraw_url=withdraw_url if item.is_pending else "",
        counted=counted,
    )
