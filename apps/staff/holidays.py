"""Jours fériés officiels des cantons suisses et fermetures de l'entreprise (lot F4, D-185).

Catalogue et listes par canton : research.md R1 (Genève vérifiée aux sources officielles ;
autres cantons de seconde main). Pâques : algorithme grégorien anonyme (R2). Un jour férié
« observé » est un jour férié du canton choisi que l'entreprise ne travaille pas ; avec les
fermetures, ce sont les jours fermés du planning et des soldes. Sans canton choisi, aucun jour
férié n'est connu (``known`` faux) : le planning ne dit alors « Disponible » pour personne.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.audit import record
from apps.core.dates import YEARS
from apps.interventions.closures import ClosedDays

from .employees import check_direction
from .models import Closure, StaffSettings

THURSDAY, SUNDAY = 3, 6
CHOOSE_CANTON = "Choisissez un canton."


def easter(year: int) -> date:
    """Dimanche de Pâques du calendrier grégorien (Meeus/Jones/Butcher, entiers seulement)."""
    golden = year % 19
    century, rest = divmod(year, 100)
    leap_centuries, century_rest = divmod(century, 4)
    correction = (century + 8) // 25
    moon = (century - correction + 1) // 3
    epact = (19 * golden + century - leap_centuries - moon + 15) % 30
    quarter, quarter_rest = divmod(rest, 4)
    weekday = (32 + 2 * century_rest + 2 * quarter - epact - quarter_rest) % 7
    shift = (golden + 11 * epact + 22 * weekday) // 451
    month, day = divmod(epact + weekday - 7 * shift + 114, 31)
    return date(year, month, day + 1)


def _fixed(month: int, day: int) -> Callable[[int], date | None]:
    return lambda year: date(year, month, day)


def _from_easter(offset: int) -> Callable[[int], date | None]:
    return lambda year: easter(year) + timedelta(days=offset)


def _first_sunday_of_september(year: int) -> date:
    first = date(year, 9, 1)
    return first + timedelta(days=(SUNDAY - first.weekday()) % 7)


def _jeune_genevois(year: int) -> date:
    """Jeudi qui suit le premier dimanche de septembre (loi genevoise, J 1 45, art. 1)."""
    return _first_sunday_of_september(year) + timedelta(days=4)


def _lundi_jeune(year: int) -> date:
    """Lundi qui suit le troisième dimanche de septembre (Jeûne fédéral)."""
    return _first_sunday_of_september(year) + timedelta(days=15)


def _naefelser_fahrt(year: int) -> date:
    """Premier jeudi d'avril ; dans la Semaine sainte, le jeudi qui suit Pâques (R1)."""
    first = date(year, 4, 1)
    thursday = first + timedelta(days=(THURSDAY - first.weekday()) % 7)
    if thursday == easter(year) - timedelta(days=3):
        return easter(year) + timedelta(days=4)
    return thursday


def _next_day_if_sunday(month: int, day: int) -> Callable[[int], date | None]:
    """Neuchâtel : le lendemain d'un 1er janvier ou d'un 25 décembre qui tombe un dimanche."""

    def rule(year: int) -> date | None:
        if date(year, month, day).weekday() == SUNDAY:
            return date(year, month, day) + timedelta(days=1)
        return None

    return rule


@dataclass(frozen=True)
class Holiday:
    code: str
    name: str
    rule: Callable[[int], date | None]

    def on(self, year: int) -> date | None:
        return self.rule(year)


CATALOG = {
    holiday.code: holiday
    for holiday in (
        Holiday("new_year", "Nouvel An", _fixed(1, 1)),
        Holiday("berchtold", "Saint-Berthold", _fixed(1, 2)),
        Holiday("ne_jan_2", "Lendemain du Nouvel An", _next_day_if_sunday(1, 1)),
        Holiday("epiphany", "Épiphanie", _fixed(1, 6)),
        Holiday("republic_ne", "Instauration de la République", _fixed(3, 1)),
        Holiday("st_joseph", "Saint-Joseph", _fixed(3, 19)),
        Holiday("naefelser_fahrt", "Näfelser Fahrt", _naefelser_fahrt),
        Holiday("good_friday", "Vendredi saint", _from_easter(-2)),
        Holiday("easter_monday", "Lundi de Pâques", _from_easter(1)),
        Holiday("labour_day", "Fête du travail", _fixed(5, 1)),
        Holiday("ascension", "Ascension", _from_easter(39)),
        Holiday("whit_monday", "Lundi de Pentecôte", _from_easter(50)),
        Holiday("corpus_christi", "Fête-Dieu", _from_easter(60)),
        Holiday("jura_independence", "Commémoration du plébiscite jurassien", _fixed(6, 23)),
        Holiday("national_day", "Fête nationale", _fixed(8, 1)),
        Holiday("assumption", "Assomption", _fixed(8, 15)),
        Holiday("jeune_genevois", "Jeûne genevois", _jeune_genevois),
        Holiday("lundi_jeune", "Lundi du Jeûne", _lundi_jeune),
        Holiday("bruder_klaus", "Saint-Nicolas de Flüe", _fixed(9, 25)),
        Holiday("all_saints", "Toussaint", _fixed(11, 1)),
        Holiday("immaculate_conception", "Immaculée Conception", _fixed(12, 8)),
        Holiday("christmas", "Noël", _fixed(12, 25)),
        Holiday("st_stephen", "Saint-Étienne", _fixed(12, 26)),
        Holiday("ne_dec_26", "Lendemain de Noël", _next_day_if_sunday(12, 25)),
        Holiday("restoration_ge", "Restauration de la République", _fixed(12, 31)),
    )
}

_EASTER_FOUR = ("good_friday", "easter_monday", "ascension", "whit_monday")
_BASEL_ZURICH = ("new_year", *_EASTER_FOUR, "labour_day", "national_day", "christmas", "st_stephen")

# Jours fériés officiels de chaque canton (research.md R1) : nom et codes du catalogue.
CANTONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "AG": (
        "Argovie",
        (
            "new_year",
            "berchtold",
            *_EASTER_FOUR,
            "corpus_christi",
            "national_day",
            "assumption",
            "christmas",
            "st_stephen",
        ),
    ),
    "AI": (
        "Appenzell Rhodes-Intérieures",
        (
            "new_year",
            *_EASTER_FOUR,
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "christmas",
            "st_stephen",
        ),
    ),
    "AR": (
        "Appenzell Rhodes-Extérieures",
        ("new_year", *_EASTER_FOUR, "national_day", "christmas", "st_stephen"),
    ),
    "BE": (
        "Berne",
        ("new_year", "berchtold", *_EASTER_FOUR, "national_day", "christmas", "st_stephen"),
    ),
    "BL": ("Bâle-Campagne", _BASEL_ZURICH),
    "BS": ("Bâle-Ville", _BASEL_ZURICH),
    "FR": (
        "Fribourg",
        (
            "new_year",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
        ),
    ),
    "GE": (
        "Genève",
        (
            "new_year",
            *_EASTER_FOUR,
            "national_day",
            "jeune_genevois",
            "christmas",
            "restoration_ge",
        ),
    ),
    "GL": (
        "Glaris",
        (
            "new_year",
            "naefelser_fahrt",
            *_EASTER_FOUR,
            "national_day",
            "all_saints",
            "christmas",
            "st_stephen",
        ),
    ),
    "GR": (
        "Grisons",
        ("new_year", *_EASTER_FOUR, "national_day", "assumption", "christmas", "st_stephen"),
    ),
    "JU": (
        "Jura",
        (
            "new_year",
            "berchtold",
            "good_friday",
            "easter_monday",
            "labour_day",
            "ascension",
            "whit_monday",
            "corpus_christi",
            "jura_independence",
            "national_day",
            "assumption",
            "all_saints",
            "christmas",
        ),
    ),
    "LU": (
        "Lucerne",
        (
            "new_year",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
            "st_stephen",
        ),
    ),
    "NE": (
        "Neuchâtel",
        (
            "new_year",
            "ne_jan_2",
            "republic_ne",
            "good_friday",
            "labour_day",
            "ascension",
            "national_day",
            "christmas",
            "ne_dec_26",
        ),
    ),
    "NW": (
        "Nidwald",
        (
            "new_year",
            "st_joseph",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
        ),
    ),
    "OW": (
        "Obwald",
        (
            "new_year",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "bruder_klaus",
            "all_saints",
            "immaculate_conception",
            "christmas",
        ),
    ),
    "SG": (
        "Saint-Gall",
        ("new_year", *_EASTER_FOUR, "national_day", "all_saints", "christmas", "st_stephen"),
    ),
    "SH": ("Schaffhouse", _BASEL_ZURICH),
    "SO": (
        "Soleure",
        (
            "new_year",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "christmas",
        ),
    ),
    "SZ": (
        "Schwytz",
        (
            "new_year",
            "epiphany",
            "st_joseph",
            *_EASTER_FOUR,
            "corpus_christi",
            "national_day",
            "assumption",
            "christmas",
            "st_stephen",
        ),
    ),
    "TG": (
        "Thurgovie",
        ("new_year", *_EASTER_FOUR, "national_day", "christmas", "st_stephen"),
    ),
    "TI": (
        "Tessin",
        (
            "new_year",
            "epiphany",
            "easter_monday",
            "ascension",
            "national_day",
            "assumption",
            "all_saints",
            "christmas",
            "st_stephen",
        ),
    ),
    "UR": (
        "Uri",
        (
            "new_year",
            "epiphany",
            "st_joseph",
            *_EASTER_FOUR,
            "labour_day",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
            "st_stephen",
        ),
    ),
    "VD": (
        "Vaud",
        ("new_year", "berchtold", *_EASTER_FOUR, "lundi_jeune", "national_day", "christmas"),
    ),
    "VS": (
        "Valais",
        (
            "new_year",
            "st_joseph",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
        ),
    ),
    "ZG": (
        "Zoug",
        (
            "new_year",
            "berchtold",
            "good_friday",
            "ascension",
            "corpus_christi",
            "national_day",
            "assumption",
            "all_saints",
            "immaculate_conception",
            "christmas",
        ),
    ),
    "ZH": ("Zurich", _BASEL_ZURICH),
}

# Choix de la page des réglages : par nom, en français.
CANTON_CHOICES = sorted(((code, name) for code, (name, _) in CANTONS.items()), key=lambda c: c[1])


def canton_holidays(canton: str) -> list[Holiday]:
    """Jours fériés officiels du canton (vide si le canton est inconnu)."""
    _, codes = CANTONS.get(canton, ("", ()))
    return [CATALOG[code] for code in codes]


def year_list(canton: str, year: int) -> list[tuple[date, Holiday]]:
    """Jours fériés du canton pour l'année, par date (page des réglages)."""
    found = [(holiday.on(year), holiday) for holiday in canton_holidays(canton)]
    return sorted(((day, holiday) for day, holiday in found if day), key=lambda pair: pair[0])


def current_settings() -> StaffSettings:
    """Réglages des employés, lus sans écrire : une ligne vide si la Direction n'a rien choisi."""
    return StaffSettings.objects.filter(pk=1).first() or StaffSettings(pk=1)


def observed_holidays(staff_settings: StaffSettings, start: date, end: date) -> dict[date, str]:
    """Jours fériés du canton choisi que l'entreprise ne travaille pas, entre deux dates."""
    worked = set(staff_settings.worked_holidays or ())
    days: dict[date, str] = {}
    first, last = max(start.year, YEARS[0]), min(end.year, YEARS[1])
    for year in range(first, last + 1):
        for day, holiday in year_list(staff_settings.canton, year):
            if start <= day <= end and holiday.code not in worked:
                days.setdefault(day, holiday.name)
    return days


def closure_days(start: date, end: date, closures=None) -> dict[date, str]:
    """Jours des fermetures entre deux dates, avec leur libellé (la première saisie l'emporte)."""
    if closures is None:
        closures = Closure.objects.filter(start_date__lte=end, end_date__gte=start)
    days: dict[date, str] = {}
    for closure in sorted(closures, key=lambda item: (item.start_date, item.pk or 0)):
        day = max(closure.start_date, start)
        while day <= min(closure.end_date, end):
            days.setdefault(day, closure.label)
            day += timedelta(days=1)
    return days


@transaction.atomic
def save_settings(
    *, canton: str, observed: list[str], actor, shown: list[str] | None = None
) -> str:
    """Canton et jours fériés travaillés (FR-013, FR-014), au journal.

    Canton changé : les cases envoyées étaient celles de l'ancien canton, elles sont ignorées ;
    les jours travaillés que le nouveau canton a aussi gardent leur choix. ``shown`` : codes que
    la page montrait (tous par défaut) ; un jour férié absent de l'année montrée (Neuchâtel) garde
    aussi le sien. Rend « canton », « jours » ou « » (rien n'a changé). Un canton choisi se
    change, il ne s'efface pas (I-11) : sans lui, aucun jour férié n'est connu ; ValidationError
    sur le champ, rien ne change."""
    check_direction(actor)
    if canton and canton not in CANTONS:
        raise ValueError(canton)
    row, _ = StaffSettings.objects.select_for_update().get_or_create(pk=1)
    if row.canton and not canton:
        raise ValidationError({"canton": CHOOSE_CANTON})
    codes = [holiday.code for holiday in canton_holidays(canton)]
    old_canton, old_worked = row.canton, list(row.worked_holidays or ())
    if canton != old_canton:
        shown = []
    elif shown is None:
        shown = codes
    worked = [
        code for code in codes if (code not in observed if code in shown else code in old_worked)
    ]
    if canton == old_canton and worked == old_worked:
        return ""
    row.canton, row.worked_holidays = canton, worked
    row.save(update_fields=["canton", "worked_holidays"])
    if canton != old_canton:
        record(
            "holidays.canton",
            actor=actor,
            object_type="staff_settings",
            object_id=1,
            field="canton",
            old_value=old_canton,
            new_value=canton,
        )
    if worked != old_worked:
        record(
            "holidays.worked",
            actor=actor,
            object_type="staff_settings",
            object_id=1,
            field="worked_holidays",
            old_value=",".join(old_worked),
            new_value=",".join(worked),
        )
    return "canton" if canton != old_canton else "jours"


@transaction.atomic
def add_closure(*, start_date: date, end_date: date, label: str, actor) -> Closure:
    check_direction(actor)
    closure = Closure(start_date=start_date, end_date=end_date, label=label, created_by=actor)
    closure.full_clean()
    closure.save()
    record(
        "closure.add",
        actor=actor,
        object_type="closure",
        object_id=closure.pk,
        new_value=f"{start_date:%Y-%m-%d}..{end_date:%Y-%m-%d} {label}",
    )
    return closure


@transaction.atomic
def remove_closure(closure_id: int, *, actor) -> bool:
    """Efface la fermeture (donnée de l'entreprise) ; faux si elle n'existe plus."""
    check_direction(actor)
    closure = Closure.objects.select_for_update().filter(pk=closure_id).first()
    if closure is None:
        return False
    described = f"{closure.start_date:%Y-%m-%d}..{closure.end_date:%Y-%m-%d} {closure.label}"
    closure.delete()
    record(
        "closure.remove",
        actor=actor,
        object_type="closure",
        object_id=closure_id,
        old_value=described,
    )
    return True


def closed_days(start: date, end: date) -> ClosedDays:
    """Lecteur inscrit au planning (``apps.interventions.closures``) : jours fériés observés et
    fermetures, et si les jours fériés sont connus (canton choisi). Deux requêtes."""
    staff_settings = current_settings()
    days = observed_holidays(staff_settings, start, end)
    for day, label in closure_days(start, end).items():
        days.setdefault(day, label)
    return ClosedDays(days=days, known=bool(staff_settings.canton))
