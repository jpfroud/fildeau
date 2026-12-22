"""Statistiques de la Direction (US5, FR-015 à FR-017, data-model.md « Séries des
statistiques », research.md R7, D-342, D-347).

Période : les douze derniers mois civils, le mois en cours compris (par défaut), ou une année
civile passée ou en cours ; un point par mois, en heure suisse ; un mois sans donnée vaut 0.
Aucun champ ne garde le premier « Démarrer » ni le premier passage à « Terminée » : les deux
se lisent au journal, une requête par action, rattachée en Python ; médianes en Python. Les
heures et la rentabilité viennent des mêmes fonctions que les tableaux, donc les mêmes
chiffres que la fiche.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from django.template.defaultfilters import floatformat
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Status
from apps.timesheets import days, rules
from apps.timesheets.pages import MONTHS
from apps.worksites import finance, hours, states
from apps.worksites.models import Worksite

from . import charts
from .columns import minutes_text, profit_text
from .sources import hours as month_hours

DEFAULT = "12-mois"
YEARS_BACK = 4  # l'année en cours et les quatre précédentes
NO_RATE = "Coût horaire pas encore réglé"
STARTED = "assignment.start"
STATUS = "intervention.status"
# Lot L7 (D-477) : une intervention importée n'a été ni demandée ni suivie dans Fildeau.
IMPORTED = "intervention.import"
TENTH = Decimal("0.1")
DAY_SECONDS = 86_400


@dataclass(frozen=True)
class Period:
    key: str  # « 12-mois » ou l'année, « 2025 »
    label: str
    months: tuple[date, ...]  # premier jour de chaque mois, dans l'ordre

    @property
    def first(self) -> date:
        return self.months[0]

    @property
    def last(self) -> date:
        return days.month_bounds(self.months[-1])[1]


def choices(today: date) -> list[tuple[str, str]]:
    years = range(today.year, today.year - YEARS_BACK - 1, -1)
    return [(DEFAULT, "12 derniers mois"), *((str(year), f"Année {year}") for year in years)]


def period(value: str, today: date) -> Period:
    """La période demandée ; mal écrite, future ou trop ancienne : les douze derniers mois.
    L'année en cours s'arrête au mois en cours (V-G12) : en janvier, ni onze mois à venir à zéro
    ni « Demandes – Décembre : 0 » dans les tuiles."""
    if value != DEFAULT and value in dict(choices(today)):
        year = int(value)
        last = today.month if year == today.year else 12
        months = tuple(date(year, month, 1) for month in range(1, last + 1))
        return Period(value, f"Année {year}", months)
    months = [today.replace(day=1)]
    while len(months) < 12:
        months.append((months[-1] - timedelta(days=1)).replace(day=1))
    return Period(DEFAULT, "12 derniers mois", tuple(reversed(months)))


def month_label(first: date) -> str:
    """« Novembre 2026 »."""
    return f"{MONTHS[first.month - 1].capitalize()} {first.year}"


def _month_of(moment: datetime) -> date:
    return timezone.localtime(moment).date().replace(day=1)


def _bounds(chosen: Period) -> tuple[datetime, datetime]:
    """Début et fin (exclue) de la période, en heure suisse."""
    start = timezone.make_aware(datetime.combine(chosen.first, time.min))
    end = timezone.make_aware(datetime.combine(chosen.last + timedelta(days=1), time.min))
    return start, end


def _firsts(action: str, **extra) -> dict[int, datetime]:
    """Première entrée du journal de cette action, par intervention (une requête)."""
    found: dict[int, datetime] = {}
    entries = (
        AuditEntry.objects.filter(action=action, object_type="intervention", **extra)
        .order_by("at", "pk")
        .values_list("object_id", "at")
    )
    for object_id, moment in entries:
        if object_id.isdigit():
            found.setdefault(int(object_id), moment)
    return found


@dataclass(frozen=True)
class Delay:
    median: Decimal | None  # jours, au dixième ; aucune intervention comptée : None
    count: int


def _delay(values: list[float]) -> Delay:
    if not values:
        return Delay(None, 0)
    return Delay(Decimal(str(median(values))).quantize(TENTH, ROUND_HALF_UP), len(values))


@dataclass(frozen=True)
class Month:
    first: date
    requested: int
    finished: int
    start_delay: Delay  # de la création de la demande au premier « Démarrer »
    end_delay: Delay  # de la création au premier passage à « Terminée »

    @property
    def label(self) -> str:
        return month_label(self.first)


def interventions(user, chosen: Period) -> list[Month]:
    """Demandées et terminées par mois ; délais par mois de création (D-342). Les interventions
    importées (journal « Importée ») ne sont ni demandées, ni terminées, ni dans les délais, même
    quand le bureau les remet à facturer après l'import (D-477)."""
    start, end = _bounds(chosen)
    imported = _firsts(IMPORTED)  # une requête de plus, quel que soit leur nombre (R14)
    created = {
        pk: moment
        for pk, moment in interventions_visible_to(user)
        .filter(created_at__gte=start, created_at__lt=end)
        .values_list("pk", "created_at")
        if pk not in imported
    }
    done = _firsts(STATUS, new_value=Status.TERMINEE.label)
    started = _firsts(STARTED)
    requested = Counter(_month_of(moment) for moment in created.values())
    finished = Counter(
        _month_of(moment)
        for pk, moment in done.items()
        if pk not in imported and start <= moment < end
    )
    to_start: dict[date, list[float]] = defaultdict(list)
    to_end: dict[date, list[float]] = defaultdict(list)
    for pk, moment in created.items():
        month = _month_of(moment)
        if pk in started and started[pk] >= moment:
            to_start[month].append((started[pk] - moment).total_seconds() / DAY_SECONDS)
        if pk in done and done[pk] >= moment:
            to_end[month].append((done[pk] - moment).total_seconds() / DAY_SECONDS)
    return [
        Month(
            month, requested[month], finished[month], _delay(to_start[month]), _delay(to_end[month])
        )
        for month in chosen.months
    ]


def hours_by_person(chosen: Period, now: datetime) -> list[tuple[str, int]]:
    """Heures effectuées de la période par personne, comme le tableau « Heures par mois »."""
    found = month_hours.people(chosen.first, chosen.last)
    sheet = days.read(found, chosen.first, chosen.last, now=now)
    totals = [
        (person.display_name, rules.totals(sheet.span(person.pk, chosen.first, chosen.last)).total)
        for person in found
    ]
    return sorted(
        ((name, minutes) for name, minutes in totals if minutes > 0),
        key=lambda item: item[0].casefold(),
    )


@dataclass(frozen=True)
class SiteProfit:
    number: str
    name: str
    amount: Decimal


@dataclass(frozen=True)
class Profits:
    sites: list[SiteProfit]
    missing: int  # chantiers terminés sans devis ou sans heures : pas de chiffre


def profitability(chosen: Period, today: date, now: datetime) -> Profits | None:
    """Rentabilité des chantiers terminés dans la période (règle du lot F7, D-334) : terminé
    le jour où sa dernière étape l'a été. Sans coût horaire réglé : ``None``."""
    rate = finance.current_rate()
    if rate is None:
        return None
    finished = []
    for site in Worksite.objects.with_progress(today).filter(cancelled_at__isnull=True):
        state = states.summary(site, today).state
        if state not in (states.FINISHED, states.INVOICED) or site.last_done_at is None:
            continue
        if chosen.first <= timezone.localdate(site.last_done_at) <= chosen.last:
            finished.append(site)
    recorded = hours.many(finished, now)
    found, missing = [], 0
    for site in sorted(finished, key=lambda site: site.number):
        minutes = getattr(recorded.get(site.pk), "minutes", None)
        profit = finance.profitability(site.quote_amount, minutes, rate)
        if profit.amount is None:
            missing += 1
        else:
            found.append(SiteProfit(site.number, site.name, profit.amount))
    return Profits(found, missing)


# Page « Statistiques » : tuiles du dernier mois, puis une carte par graphique (maquette 03) --

SHORT_MONTHS = (
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
)  # fmt: skip
NO_HOURS = "Aucune heure dans cette période."
NO_SITE = "Aucun chantier terminé dans cette période."


def days_text(value: Decimal) -> str:
    """« 2,5 » ou « 1 » jour, comme dans les tuiles."""
    return floatformat(value, -1)


@dataclass(frozen=True)
class Tile:
    count: str
    label: str
    icon: str  # classe de l'icône de la tuile (tbl-tile--…, comme les tuiles du tableau de bord)
    unit: str = ""  # après le nombre, plus petit : « jours », ou « le jour même » seul


@dataclass(frozen=True)
class Card:
    title: str
    chart: charts.Chart | None = None
    figures: charts.Figures | None = None
    note: str = ""
    reserve: str = ""  # ce que le chiffre ne compte pas, sous le graphique (décision 20)


def _delay_parts(delay: Delay) -> tuple[str, str]:
    """Un délai et son unité (relecture du 22.12.2026) : (« », « le jour même »), (« 1 »,
    « jour »), (« 2,5 », « jours ») ; (« — », « ») sans intervention comptée."""
    if delay.median is None:
        return charts.ABSENT, ""
    if delay.median == 0:
        return "", "le jour même"
    return days_text(delay.median), "jour" if delay.median < 2 else "jours"


def _delay_words(delay: Delay) -> str:
    """Le délai écrit en entier, dans le tableau des chiffres : « 2,5 jours »."""
    return " ".join(part for part in _delay_parts(delay) if part)


def _delay_tile(delay: Delay, label: str, icon: str) -> Tile:
    """Tuile d'un délai avec son unité, plus petite que le nombre ; le mois est écrit une fois,
    au-dessus des tuiles."""
    count, unit = _delay_parts(delay)
    return Tile(count, label, icon, unit)


# Sans aucun délai sur la période, une phrase à la place d'un graphique vide (G11).
NO_DELAY = (
    "Aucune intervention démarrée ou terminée sur la période : pas encore de délai à montrer."
)


def _interventions_cards(months: list[Month], span: str) -> list[Card]:
    labels = [f"{SHORT_MONTHS[month.first.month - 1]} {month.first:%y}" for month in months]
    counts = "Interventions par mois"
    delays = "Délais par mois"
    cards = [
        Card(
            counts,
            charts.columns(
                "stat-interventions",
                counts,
                f"Barres par mois, {span} : demandes reçues, et en hachures les interventions "
                "terminées. Les chiffres suivent dans le tableau.",
                labels,
                [
                    charts.Series("Demandées", tuple(month.requested for month in months)),
                    charts.Series("Terminées", tuple(month.finished for month in months)),
                ],
            ),
            charts.Figures(
                f"{counts}, {span}",
                ("Mois", "Demandées", "Terminées"),
                tuple((month.label, str(month.requested), str(month.finished)) for month in months),
            ),
        ),
        Card(
            delays,
            charts.columns(
                "stat-delais",
                delays,
                f"Barres par mois de la demande, {span} : délai en général (la valeur du "
                "milieu), en jours, avant le début, et en hachures jusqu'à la fin ; un délai le "
                "jour même, une barre très courte. Les chiffres suivent dans le tableau.",
                labels,
                [
                    charts.Series(
                        "Délai avant le début",
                        tuple(month.start_delay.median for month in months),
                        days_text,
                        zero_is_value=True,
                    ),
                    charts.Series(
                        "Délai jusqu'à la fin",
                        tuple(month.end_delay.median for month in months),
                        days_text,
                        zero_is_value=True,
                    ),
                ],
            ),
            charts.Figures(
                f"{delays}, en général, {span}",
                (
                    "Mois de la demande",
                    "Délai avant le début",
                    "Interventions démarrées",
                    "Délai jusqu'à la fin",
                    "Interventions terminées",
                ),
                tuple(
                    (
                        month.label,
                        _delay_words(month.start_delay),
                        str(month.start_delay.count),
                        _delay_words(month.end_delay),
                        str(month.end_delay.count),
                    )
                    for month in months
                ),
            ),
        ),
    ]
    if all(month.start_delay.median is None and month.end_delay.median is None for month in months):
        cards[-1] = Card(delays, note=NO_DELAY)
    return cards


def _hours_card(found: list[tuple[str, int]], span: str) -> Card:
    title = "Heures par personne"
    if not found:
        return Card(title, note=NO_HOURS)
    names = [name for name, _minutes in found]
    series = charts.Series("Heures effectuées", tuple(m for _n, m in found), minutes_text)
    return Card(
        title,
        charts.rows(
            "stat-heures",
            title,
            f"Une barre par personne : heures effectuées {span}. Les chiffres suivent dans le "
            "tableau.",
            names,
            series,
        ),
        charts.Figures(
            f"{title}, {span}",
            ("Personne", "Heures effectuées"),
            tuple((name, minutes_text(minutes)) for name, minutes in found),
        ),
    )


def _profit_card(found: Profits | None, span: str) -> Card:
    title = "Rentabilité des chantiers terminés"
    if found is None:
        return Card(title, note=NO_RATE)
    missing = ""
    if found.missing:
        sites_word = "chantier terminé" if found.missing == 1 else "chantiers terminés"
        missing = f"{found.missing} {sites_word} sans chiffre : il manque le devis ou les heures."
    if not found.sites:
        return Card(title, note=missing or NO_SITE)
    # R-15 et R-66 : le nom du chantier d'abord, coupé au téléphone ; le numéro le suit.
    labels = [f"{site.name} · {site.number}" for site in found.sites]
    series = charts.Series("Rentabilité", tuple(site.amount for site in found.sites), profit_text)
    return Card(
        title,
        charts.rows(
            "stat-rentabilite",
            title,
            f"Une barre par chantier terminé {span} : devis moins les heures au coût horaire "
            "moyen ; une perte part à gauche de l'axe. Les chiffres suivent dans le tableau.",
            labels,
            series,
        ),
        charts.Figures(
            f"{title}, {span}",
            ("Chantier", "Rentabilité"),
            tuple(
                (label, profit_text(site.amount))
                for label, site in zip(labels, found.sites, strict=True)
            ),
        ),
        missing,
        finance.PROFIT_RESERVE,
    )


def page(user, chosen: Period, today: date, now: datetime) -> dict:
    """Ce que montre l'onglet « Statistiques » pour cette période."""
    months = interventions(user, chosen)
    first, last = months[0].first, months[-1].first
    if first == last:
        span = f"en {MONTHS[first.month - 1]} {first.year}"
    else:
        span = f"de {MONTHS[first.month - 1]} {first.year} à {MONTHS[last.month - 1]} {last.year}"
    latest = months[-1]
    # Relecture du 22.12.2026 : le mois une fois, au-dessus des tuiles ; des titres courts.
    tiles = [
        Tile(str(latest.requested), "Demandes", "tbl-tile--requested"),
        Tile(str(latest.finished), "Terminées", "tbl-tile--finished"),
        _delay_tile(latest.start_delay, "Délai avant le début", "tbl-tile--start"),
        _delay_tile(latest.end_delay, "Délai jusqu'à la fin", "tbl-tile--end"),
    ]
    counts, delays = _interventions_cards(months, span)
    # « Rentabilité », le plus attendu, en deuxième (F14).
    cards = [
        counts,
        _profit_card(profitability(chosen, today, now), span),
        delays,
        _hours_card(hours_by_person(chosen, now), span),
    ]
    return {
        "period": chosen,
        "periods": choices(today),
        "month": latest.label,
        "tiles": tiles,
        "cards": cards,
    }
