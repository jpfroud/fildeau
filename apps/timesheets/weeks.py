"""Semaine de tous, validation et réouverture des semaines (lot F6, spec 015, FR-010 à
FR-017, D-261, D-266, research.md R3).

**Verrous.** Valider ou rouvrir verrouille d'abord, d'un coup et par clé croissante, les comptes
de toutes les personnes concernées (``guard.lock_accounts``), comme chaque écriture d'heures :
une saisie et une validation simultanées passent l'une après l'autre (la saisie est dans le
relevé, ou elle est refusée), deux validations simultanées n'en enregistrent qu'une (la
seconde voit la première). Aucune ``IntegrityError`` n'est attrapée (revue technique, 1.3).

**Refus** (FR-013) : semaine pas terminée, horaires non saisis, canton non choisi, semaine
entièrement avant l'entrée ou après le départ de la personne (D-611), compte désactivé ou qui
n'intervient plus, chronomètre démarré un jour de la semaine qui tourne encore sur une
intervention de la personne (revue technique, R1). Une demande de correction en attente
n'empêche rien.

La validation ne notifie personne (FR-009) ; la réouverture prévient la personne, dont les heures
peuvent de nouveau changer (lot L6, D-543, FR-041) ; les deux vont au journal.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.audit import record
from apps.core.templatetags.texts import de
from apps.interventions import fieldwork
from apps.interventions.appointments import WEEKDAYS
from apps.interventions.planning import TITLE_LEAD, monday_of, name_order, week_title
from apps.staff.employees import check_direction

from . import days, guard, notify, rules
from .models import CorrectionRequest, RequestStatus, WeekValidation
from .pages import DayView, WeekState, plus_text, week_state

# Codes des refus : la page y ajoute le lien qui règle la cause.
ONGOING = "ongoing"
HOURS = "hours"
CANTON = "canton"
ACCOUNT = "account"
TIMER = "timer"
ALREADY = "already"
NOT_VALIDATED = "not_validated"
NOT_DUE = "not_due"
# Recette R41-3 (D-651) : les heures ont changé depuis que la page les montrait.
CHANGED = "changed"


@dataclass(frozen=True)
class Refusal:
    """Pourquoi une semaine ne se valide pas (ou ne se rouvre pas) ; ``number`` : l'intervention
    dont le chronomètre tourne."""

    code: str
    text: str
    number: str = ""


@dataclass(frozen=True)
class Outcome:
    """Résultat pour une personne : validée, ou la raison du refus."""

    person: object
    validated: bool
    refusal: Refusal | None = None


def finished(monday: date, today: date) -> bool:
    """Une semaine se valide une fois son dimanche passé."""
    return monday + timedelta(days=6) < today


def tracked_people():
    """Personnes suivies de la semaine de tous : comptes actifs qui interviennent."""
    people = get_user_model().objects.reachable().filter(is_field_worker=True)
    return sorted(people, key=name_order)


def _departed():
    """Comptes fermés et employés partis qui intervenaient : leurs semaines jusqu'au départ se
    valident encore."""
    people = get_user_model().objects.filter(~here_q(), is_field_worker=True)
    return [person for person in people if not person.is_subcontractor]


def people_of(monday: date, *, today: date) -> list:
    """L'équipe de cette semaine : les personnes suivies et celles parties depuis, tant que la
    semaine n'est pas entièrement après leur départ ou avant leur entrée (constat T2c-2, D-848)."""
    left = _departed()
    if not left:
        return tracked_people()
    employments = days.employments(left, today=today)
    there = [person for person in left if not employments[person.pk].outside(monday)]
    return sorted([*tracked_people(), *there], key=name_order)


# Refus ---------------------------------------------------------------------------------------


def _ongoing(monday: date) -> Refusal:
    sunday = monday + timedelta(days=6)
    return Refusal(
        ONGOING,
        f"Seule une semaine terminée se valide : celle-ci finit le dimanche {sunday:%d.%m.%Y}.",
    )


HOURS_REFUSAL = Refusal(
    HOURS, "Les horaires de l'entreprise ne sont pas saisis : saisissez-les d'abord."
)
CANTON_REFUSAL = Refusal(
    CANTON,
    "Le canton n'est pas choisi : les jours fériés ne sont pas déduits. Choisissez-le d'abord.",
)


def common_refusals(
    monday: date,
    today: date,
    *,
    hours_set: bool,
    holidays_known: bool,
    employment: days.Employment | None = None,
) -> list[Refusal]:
    """Ce qui empêche de valider cette semaine pour tout le monde ; avec ``employment``, pour cette
    personne (la dernière semaine d'un compte fermé se valide dès son départ, D-647)."""
    found = []
    if not (employment.finished(monday, today) if employment else finished(monday, today)):
        found.append(_ongoing(monday))
    if not hours_set:
        found.append(HOURS_REFUSAL)
    if not holidays_known:
        found.append(CANTON_REFUSAL)
    return found


def _sheet_refusals(monday: date, sheet: days.Sheet) -> list[Refusal]:
    return common_refusals(
        monday, sheet.today, hours_set=sheet.hours_set, holidays_known=sheet.holidays_known
    )


def _account_refusal(person) -> Refusal:
    return Refusal(
        ACCOUNT,
        f"Le compte {de(person.display_name)} est désactivé ou n'intervient plus sur le terrain : "
        "réactivez-le d'abord.",
    )


def _not_due_refusal(person, outside: str) -> Refusal:
    return Refusal(
        NOT_DUE,
        f"La semaine {de(person.display_name)} est {outside.lower()} : rien à valider.",
    )


def _timer_refusal(started: datetime, number: str) -> Refusal:
    when = timezone.localtime(started)
    return Refusal(
        TIMER,
        f"Un chronomètre démarré le {when:%d.%m.%Y} à {when:%H:%M} tourne encore sur "
        f"l'intervention n° {number} : terminez-le ou arrêtez-le d'abord.",
        number,
    )


def person_refusals(people, monday: date, employments=None) -> dict[int, Refusal]:
    """Ce qui empêche de valider la semaine de chacune de ces personnes (une requête, avec leurs
    ``employments`` déjà lus)."""
    found: dict[int, Refusal] = {}
    for person in people:
        known = employments.get(person.pk) if employments else None
        if not days.may_validate(person, monday, known):
            found[person.pk] = _account_refusal(person)
    running = fieldwork.running_starts(
        [person.pk for person in people if person.pk not in found],
        monday,
        monday + timedelta(days=6),
    )
    for worker_id, (started, number) in running.items():
        found.setdefault(worker_id, _timer_refusal(started, number))
    return found


# Validation et réouverture -------------------------------------------------------------------


def _changed(shown: int, total: int) -> Refusal:
    return Refusal(
        CHANGED,
        f"Les heures ont changé depuis l'affichage : {rules.hours_text(shown)}, maintenant "
        f"{rules.hours_text(total)}. Relisez-les.",
    )


def _summary(person, monday: date, week: list[rules.DayCount]) -> str:
    return rules.week_summary(person.display_name, monday, week)


@transaction.atomic
def validate(
    person_ids, monday: date, *, actor, now: datetime | None = None, seen=None
) -> list[Outcome]:
    """Valide la semaine du ``monday`` de chaque personne pas encore validée : relevé figé et
    journal. Un résultat par personne, dans l'ordre des noms. ``seen`` : le total affiché de
    chaque personne (minutes) quand la page s'est ouverte ; s'il a changé depuis, sa semaine
    n'est pas validée et le refus dit l'ancien et le nouveau total (recette R41-3, D-651)."""
    check_direction(actor)
    now = timezone.localtime(now or timezone.now())
    accounts = guard.lock_accounts(person_ids)
    people = sorted(accounts, key=name_order)
    sunday = monday + timedelta(days=6)
    sheet = days.read(people, monday, sunday, now=now)
    refusals = person_refusals(people, monday, sheet.employments)
    outcomes = []
    for person in people:
        if outside := sheet.employments[person.pk].outside(monday):
            outcomes.append(Outcome(person, False, _not_due_refusal(person, outside)))
            continue
        common = common_refusals(
            monday,
            sheet.today,
            hours_set=sheet.hours_set,
            holidays_known=sheet.holidays_known,
            employment=sheet.employments[person.pk],
        )
        if common:
            outcomes.append(Outcome(person, False, common[0]))
            continue
        if sheet.validation(person.pk, monday) is not None:
            already = f"La semaine {de(person.display_name)} est déjà validée."
            outcomes.append(Outcome(person, False, Refusal(ALREADY, already)))
            continue
        if person.pk in refusals:
            outcomes.append(Outcome(person, False, refusals[person.pk]))
            continue
        week = sheet.week(person.pk, monday)
        total = rules.totals(week).total
        if seen and person.pk in seen and seen[person.pk] != total:
            outcomes.append(Outcome(person, False, _changed(seen[person.pk], total)))
            continue
        WeekValidation.objects.create(
            worker=person,
            monday=monday,
            validated_by=actor,
            validated_at=now,
            snapshot=rules.snapshot(
                week, hours_set=sheet.hours_set, holidays_known=sheet.holidays_known
            ),
        )
        record(
            "timesheet.validate",
            actor=actor,
            object_type="account",
            object_id=person.pk,
            field=f"{monday:%Y-%m-%d}",
            new_value=_summary(person, monday, week),
        )
        outcomes.append(Outcome(person, True))
    return outcomes


@transaction.atomic
def reopen(person_id: int, monday: date, *, actor, now: datetime | None = None) -> Refusal | None:
    """Rouvre la semaine validée de cette personne (au journal) ; la raison d'un refus sinon."""
    check_direction(actor)
    now = now or timezone.now()
    accounts = guard.lock_accounts([person_id])
    if not accounts:
        return Refusal(NOT_VALIDATED, "Cette personne n'existe plus.")
    person = accounts[0]
    if not days.may_validate(person, monday):
        return _account_refusal(person)
    validation = WeekValidation.objects.filter(
        worker=person, monday=monday, reopened_at__isnull=True
    ).first()
    if validation is None:
        return Refusal(NOT_VALIDATED, f"La semaine {de(person.display_name)} n'est pas validée.")
    validation.reopened_at = now
    validation.reopened_by = actor
    validation.save(update_fields=["reopened_at", "reopened_by"])
    totals = validation.snapshot.get("totals", {})
    record(
        "timesheet.reopen",
        actor=actor,
        object_type="account",
        object_id=person.pk,
        field=f"{monday:%Y-%m-%d}",
        old_value=(
            f"{person.display_name}, semaine du {monday:%d.%m.%Y} : "
            f"{rules.hours_text(int(totals.get('total', 0)))}, "
            f"dont {rules.hours_text(int(totals.get('extra', 0)))} en plus"
        ),
    )
    notify.week_reopened(person.pk, monday, actor=actor)
    return None


# Pages ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Event:
    """Une ligne de l'historique de la semaine : « Validée le … par … »."""

    when: datetime
    text: str


def history(person, monday: date) -> list[Event]:
    """Validations gardées de la semaine, réouvertures comprises, dans l'ordre du temps."""
    events = []
    rows = WeekValidation.objects.filter(worker=person, monday=monday).select_related(
        "validated_by", "reopened_by"
    )
    for row in rows:
        validated = timezone.localtime(row.validated_at)
        events.append(
            Event(
                validated,
                f"Validée le {validated:%d.%m.%Y} à {validated:%H:%M} par "
                f"{row.validated_by.display_name}",
            )
        )
        if row.reopened_at is not None:
            reopened = timezone.localtime(row.reopened_at)
            events.append(
                Event(
                    reopened,
                    f"Rouverte le {reopened:%d.%m.%Y} à {reopened:%H:%M} par "
                    f"{row.reopened_by.display_name}",
                )
            )
    return sorted(events, key=lambda event: event.when)


def differing_days(week: list[rules.DayCount]) -> list[str]:
    """Jours dont le relevé diffère du calcul du moment (FR-016) : « mardi », « jeudi »."""
    return [WEEKDAYS[day.day.weekday()] for day in week if day.differs]


def pending_requests(person_ids, monday: date) -> dict[int, int]:
    """Demandes de correction en attente de chaque personne pour les jours de la semaine."""
    counts: dict[int, int] = {}
    rows = CorrectionRequest.objects.filter(
        worker_id__in=person_ids,
        status=RequestStatus.PENDING,
        day__gte=monday,
        day__lte=monday + timedelta(days=6),
    ).values_list("worker_id", flat=True)
    for worker_id in rows:
        counts[worker_id] = counts.get(worker_id, 0) + 1
    return counts


@dataclass(frozen=True)
class Row:
    """Une personne dans la semaine de tous (s1-16) : ses jours, ses totaux, son état."""

    person: object
    days: tuple
    totals: rules.Totals
    state: WeekState
    refusal: Refusal | None
    pending: int
    differs: tuple[str, ...] = field(default=())

    @property
    def total(self) -> str:
        return rules.hours_text(self.totals.total)

    @property
    def extra(self) -> str:
        """« 3 h » : « 27 h, dont 3 h supplémentaires » (téléphone et tablette)."""
        return rules.hours_text(self.totals.extra)

    @property
    def plus(self) -> str:
        """« + 3 h » : la colonne des heures supplémentaires du bureau."""
        return plus_text(self.totals.extra)

    @property
    def to_validate(self) -> bool:
        return self.state.tone == "warn" and self.refusal is None


@dataclass(frozen=True)
class Week:
    monday: date
    today: date
    rows: tuple[Row, ...]
    common: tuple[Refusal, ...]
    notices: tuple[str, ...]

    def _to_validate(self) -> tuple[Row, ...]:
        return () if self.common else tuple(row for row in self.rows if row.to_validate)

    @property
    def to_validate(self) -> int:
        """« Valider la semaine pour tous (n) » : les semaines à valider qui le peuvent."""
        return len(self._to_validate())

    @property
    def at_zero(self) -> tuple[Row, ...]:
        """Confirmation (D-377) : parmi elles, les personnes sans aucune heure cette semaine."""
        return tuple(row for row in self._to_validate() if not row.totals.total)

    @property
    def with_requests(self) -> tuple[Row, ...]:
        """Confirmation (D-377) : parmi elles, une demande de correction encore en attente."""
        return tuple(row for row in self._to_validate() if row.pending)


@dataclass(frozen=True)
class LateWeek:
    """Une semaine finie où il reste des heures à valider, et pour combien de personnes."""

    monday: date
    count: int

    @property
    def dates(self) -> str:
        return week_title(self.monday).removeprefix(TITLE_LEAD)


# Au-delà, le nombre suffit : la plus ancienne se règle d'abord.
LATE_SHOWN = 8


@dataclass(frozen=True)
class Late:
    """Les semaines en retard, la plus ancienne d'abord ; ``more`` : celles qui suivent."""

    weeks: tuple[LateWeek, ...] = ()
    more: int = 0


def late_weeks(today: date, *, shown: date) -> Late:
    """Les semaines finies pas encore validées pour toute l'équipe, sauf celle que la page montre
    (constat R41-1, D-841) : une semaine oubliée peut encore changer et ne se voyait qu'en
    reculant. Depuis l'entrée de chacun et le début du suivi ; trois lectures."""
    people = [*tracked_people(), *_departed()]
    employments = days.employments(people, today=today)
    last = monday_of(today) - timedelta(days=7)
    done = set(
        WeekValidation.objects.filter(
            worker__in=people, reopened_at__isnull=True, monday__lte=last
        ).values_list("worker_id", "monday")
    )
    counts: dict[date, int] = {}
    for person in people:
        employment = employments[person.pk]
        if employment.since is None:
            return Late()  # rien n'est encore suivi
        monday = monday_of(max(employment.first, employment.since))
        while monday <= last:
            if employment.last is not None and monday > employment.last:
                break
            if monday != shown and (person.pk, monday) not in done:
                counts[monday] = counts.get(monday, 0) + 1
            monday += timedelta(days=7)
    found = tuple(LateWeek(monday, counts[monday]) for monday in sorted(counts))
    return Late(found[:LATE_SHOWN], max(len(found) - LATE_SHOWN, 0))


def week_rows(monday: date, *, now: datetime) -> Week:
    """La semaine de chaque personne suivie : un nombre fixe de requêtes."""
    now = timezone.localtime(now)
    today = now.date()
    people = people_of(monday, today=today)
    sheet = days.read(people, monday, monday + timedelta(days=6), now=now)
    refusals = person_refusals(people, monday, sheet.employments)
    pending = pending_requests([person.pk for person in people], monday)
    rows = []
    for person in people:
        week = sheet.week(person.pk, monday)
        validation = sheet.validation(person.pk, monday)
        state = week_state(monday, today, validation, sheet.employments[person.pk])
        asked = validation is None and state.due
        rows.append(
            Row(
                person=person,
                days=tuple(DayView(day, day.day == today, day.day > today) for day in week),
                totals=rules.totals(week),
                state=state,
                refusal=refusals.get(person.pk) if asked else None,
                pending=pending.get(person.pk, 0),
                differs=tuple(differing_days(week)),
            )
        )
    return Week(
        monday=monday,
        today=today,
        rows=tuple(rows),
        common=tuple(_sheet_refusals(monday, sheet)),
        notices=tuple(sheet.notices),
    )
