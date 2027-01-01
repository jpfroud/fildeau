"""Horaires de l'entreprise et confirmation des absences (FR-016, D-076, contracts/routes.md).

La Direction coche les jours ouverts et saisit une seule fois leurs horaires habituels ; un jour
ouvert peut avoir d'autres horaires (retour de JP du 14.12.2026 : ne plus répéter la saisie sept
fois). L'enregistrement ne change pas : une ligne ``WorkingDay`` par jour de la semaine, que le
planning lit comme avant.

Les sept lignes sont créées au premier enregistrement, jamais à la lecture : tant qu'elles
n'existent pas, les horaires ne sont pas renseignés et le planning n'affiche jamais
« Disponible ». Rien n'est prérempli ni inventé, sauf « Heures suivies depuis le », proposé au
premier du mois (recette P50-1). Chaque modification est journalisée.

La page et son message disent le total (« 8 h par jour, 41 h par semaine »), et une journée de plus
de 12 h est refusée : les horaires font la journée de base de chacun, et une faute de frappe
(« 23:59 » au lieu de « 16:30 ») changeait toutes les semaines pas encore validées (recette R57-2,
D-714). Le calcul des heures a son propre plafond, pour des horaires enregistrés avant
(``apps/timesheets/rules.py``).
"""

from collections import Counter
from collections.abc import Callable
from datetime import date, time

from django import forms
from django.db import transaction
from django.utils import timezone

from .audit import record
from .confirm import confirmed
from .durations import duration_label
from .models import SiteSettings, WorkingDay
from .seen import SeenMixin

DAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
CHIPS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")
SHORT_DAYS = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")
PARTS = ("morning_start", "morning_end", "afternoon_start", "afternoon_end")
LABELS = {
    "morning_start": "Début du matin",
    "morning_end": "Fin du matin",
    "afternoon_start": "Début de l'après-midi",
    "afternoon_end": "Fin de l'après-midi",
}
CLOSED = (None, None, None, None)
LONGEST_DAY = 12 * 60  # en minutes, sans la pause
NO_DAY = "Cochez au moins un jour ouvert."
NO_USUAL = "Indiquez les horaires habituels : une plage le matin, l'après-midi, ou les deux."
CLOSED_DAY = "Ce jour n'est pas coché : cochez-le dans « Jours ouverts », ou videz ses horaires."
END_AFTER_START = "La fin doit suivre le début."
AFTERNOON_AFTER_MORNING = "L'après-midi commence après la fin du matin."
TOO_LONG = "{length} {when}, {most} au plus\u00a0: vérifiez les heures."
NOT_SET = "non renseignés"
# À droite de chaque jour (E-F5, D-428) : ce qu'il suit quand il n'a pas ses propres horaires.
USUAL_DAY = "Horaires habituels"
DAY_OFF = "Fermé"
YES_NO = {True: "oui", False: "non"}


def company_hours() -> list[WorkingDay]:
    """Les sept jours, du lundi au dimanche ; liste vide tant que la Direction n'a rien saisi."""
    return list(WorkingDay.objects.order_by("weekday"))


def absences_tracked() -> bool:
    """Vrai quand la Direction a confirmé que les absences de l'équipe sont saisies."""
    return SiteSettings.objects.filter(pk=1, absences_tracked=True).exists()


# Recette P50-1 (D-788) : « Heures suivies depuis le ». L'application des heures donne au
# démarrage sa plus ancienne journée notée (``register_first_day``) : la date proposée ne la
# dépasse jamais, et le cœur ne lit pas ses tables (tests/test_boundaries.py).
_first_days: list[Callable[[], date | None]] = []


def register_first_day(reader: Callable[[], date | None]) -> None:
    if reader not in _first_days:
        _first_days.append(reader)


def hours_since() -> date | None:
    """Premier jour suivi, choisi dans « Horaires » ; vide sinon : tout compte dès l'entrée."""
    return SiteSettings.objects.filter(pk=1).values_list("hours_since", flat=True).first()


def proposed_since(today: date) -> date:
    """Proposé tant que rien n'est choisi : le premier du mois, ou celui de la plus ancienne
    journée déjà notée (rien ne disparaît)."""
    days = [found.replace(day=1) for reader in _first_days if (found := reader()) is not None]
    return min([today.replace(day=1), *days])


def _ranges(day) -> list[str]:
    pairs = ((day.morning_start, day.morning_end), (day.afternoon_start, day.afternoon_end))
    return [f"{start:%H:%M}-{end:%H:%M}" for start, end in pairs if start and end]


def compact(days) -> str:
    """Horaires en une ligne, pour le journal : « lun 07:30-12:00 13:00-17:00 | … | dim fermé »."""
    if not days:
        return NOT_SET
    return " | ".join(
        f"{SHORT_DAYS[day.weekday]} {' '.join(_ranges(day)) or 'fermé'}" for day in days
    )


def _hours_of(day) -> tuple:
    return tuple(getattr(day, part) for part in PARTS)


def day_minutes(hours) -> int:
    """Minutes ouvertes d'un jour, d'après ses quatre heures : la pause ne compte pas."""
    return sum(
        (end.hour - start.hour) * 60 + end.minute - start.minute
        for start, end in _pairs(hours)
        if start and end
    )


def _length(minutes: int) -> str:
    """« 8 h 30 », jamais coupé au bout d'une ligne."""
    return duration_label(minutes).replace(" ", "\u00a0")


def total_text(days) -> str:
    """« 8 h par jour, 41 h par semaine » : la journée la plus fréquente (à égalité, la première
    de la semaine) et la semaine entière ; vide sans jour ouvert."""
    lengths = [minutes for day in days if (minutes := day_minutes(_hours_of(day)))]
    if not lengths:
        return ""
    usual, _ = Counter(lengths).most_common(1)[0]
    return f"{_length(usual)} par jour, {_length(sum(lengths))} par semaine"


def initial_values() -> dict:
    """Le formulaire tiré des sept jours enregistrés.

    Les horaires les plus fréquents parmi les jours ouverts deviennent les horaires habituels (à
    égalité, ceux du premier de ces jours dans la semaine) ; les autres jours ouverts gardent
    les leurs. Enregistrer la page telle qu'elle s'affiche ne change donc rien, sinon la date
    proposée de « Heures suivies depuis le », enregistrée la première fois.
    """
    since = hours_since()
    initial = {
        "absences_tracked": absences_tracked(),
        # Recette P50-1 (D-788) : la date choisie, sinon celle qu'on propose.
        "hours_since": since or proposed_since(timezone.localdate()),
    }
    hours = {day.weekday: _hours_of(day) for day in company_hours()}
    open_days = [weekday for weekday in sorted(hours) if any(hours[weekday])]
    if not open_days:
        return initial
    counts = Counter(hours[weekday] for weekday in open_days)
    most = max(counts.values())
    usual = next(hours[weekday] for weekday in open_days if counts[hours[weekday]] == most)
    initial["days"] = open_days
    initial |= dict(zip(PARTS, usual, strict=True))
    for weekday in open_days:
        if hours[weekday] != usual:
            initial |= {
                f"{weekday}-{part}": value
                for part, value in zip(PARTS, hours[weekday], strict=True)
            }
    return initial


def _time_field(part: str) -> forms.TimeField:
    return forms.TimeField(
        label=LABELS[part],
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        error_messages={"invalid": "Indiquez une heure, par exemple 07:30."},
    )


def _pairs(four) -> list[tuple]:
    """Quatre valeurs dans l'ordre de ``PARTS`` : (début, fin) du matin, puis de l'après-midi."""
    return [(four[0], four[1]), (four[2], four[3])]


def _shown(field) -> str:
    """La valeur affichée d'un champ d'heure : saisie telle quelle, ou heure enregistrée."""
    value = field.value()
    if isinstance(value, time):
        return f"{value:%H:%M}"
    return (value or "").strip()


class WorkingHoursForm(SeenMixin, forms.Form):
    """Jours ouverts, horaires habituels, autres horaires d'un jour, confirmation des absences."""

    days = forms.TypedMultipleChoiceField(
        label="Jours ouverts",
        choices=list(enumerate(DAYS)),
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    absences_tracked = forms.BooleanField(
        label="Les absences de l'équipe sont saisies dans Fildeau",
        required=False,
        help_text=(
            "Cochez seulement si chaque congé est saisi dans «\u00a0Congés / Vacances\u00a0» et "
            "chaque formation dans «\u00a0Absences\u00a0»\u00a0: le planning peut alors dire "
            "qui est disponible, et quand."
        ),
    )
    hours_since = forms.DateField(
        label="Heures suivies depuis le",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=(
            "Avant ce jour, aucune heure n'est attendue et aucune semaine n'est à valider, même "
            "pour une personne entrée plus tôt. Proposé au premier du mois, jamais après une "
            "journée déjà notée."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for part in PARTS:
            self.fields[part] = _time_field(part)
        for weekday in range(7):
            for part in PARTS:
                self.fields[f"{weekday}-{part}"] = _time_field(part)

    def _marks(self) -> dict[str, str]:
        """La date seulement proposée change d'un mois à l'autre sans que personne ne la corrige :
        elle ne vaut que « pas encore choisie »."""
        marks = super()._marks()
        if hours_since() is None:
            marks["hours_since"] = ""
        return marks

    def day_options(self) -> list[tuple]:
        """Pour le gabarit : chaque case de « Jours ouverts » et son nom court (« Lun »)."""
        return list(zip(self["days"], CHIPS, strict=True))

    def usual_pairs(self) -> list[tuple]:
        """Pour le gabarit : le début et la fin du matin, puis de l'après-midi."""
        return _pairs([self[part] for part in PARTS])

    def other_days(self) -> list[dict]:
        """Pour le gabarit : chaque jour, ses quatre heures par paires et ce qu'il suit : ses
        horaires s'il en a d'autres, sinon « Horaires habituels » ou « Fermé » (rien avant le
        premier choix).

        Un jour s'affiche déplié s'il a d'autres horaires ou une erreur ; replié sinon, pour
        que la page reste courte au téléphone.
        """
        opened = {str(value) for value in self["days"].value() or ()}
        rows = []
        for weekday, name in enumerate(DAYS):
            fields = [self[f"{weekday}-{part}"] for part in PARTS]
            shown = [_shown(field) for field in fields]
            state = ", ".join(f"{start}–{end}" for start, end in _pairs(shown) if start and end)
            if opened and not any(shown):
                state = USUAL_DAY if str(weekday) in opened else DAY_OFF
            rows.append(
                {
                    "name": name,
                    "pairs": _pairs(fields),
                    "state": state,
                    "open": any(shown) or any(field.errors for field in fields),
                }
            )
        return rows

    def _checked_ranges(self, names: tuple[str, ...]):
        """Les quatre heures d'un groupe si elles forment des plages valables ; sinon None."""
        if any(name in self.errors for name in names):
            return None
        values = tuple(self.cleaned_data.get(name) for name in names)
        morning_start, morning_end, afternoon_start, afternoon_end = values
        valid = True
        for label, start, end, start_name, end_name in (
            ("du matin", morning_start, morning_end, names[0], names[1]),
            ("de l'après-midi", afternoon_start, afternoon_end, names[2], names[3]),
        ):
            if (start is None) != (end is None):
                missing = start_name if start is None else end_name
                self.add_error(missing, f"Indiquez le début et la fin de la plage {label}.")
                valid = False
            elif start is not None and end <= start:
                self.add_error(end_name, END_AFTER_START)
                valid = False
        if (
            valid
            and morning_end is not None
            and afternoon_start is not None
            and afternoon_start < morning_end
        ):
            self.add_error(names[2], AFTERNOON_AFTER_MORNING)
            valid = False
        return values if valid else None

    def _refuse_long_days(self, week: list[tuple], own_hours: list[bool]) -> None:
        """Une journée de plus de 12 h : l'erreur est sous sa dernière heure, une seule fois pour
        les horaires habituels."""
        usual_seen = False
        for weekday, hours in enumerate(week):
            minutes = day_minutes(hours)
            if minutes <= LONGEST_DAY or (usual_seen and not own_hours[weekday]):
                continue
            last = "afternoon_end" if hours[3] else "morning_end"
            if own_hours[weekday]:
                name, when = f"{weekday}-{last}", f"le {DAYS[weekday].lower()}"
            else:
                name, when, usual_seen = last, "par jour", True
            text = TOO_LONG.format(length=_length(minutes), when=when, most=_length(LONGEST_DAY))
            self.add_error(name, text)

    def clean(self):
        cleaned = super().clean()
        usual = self._checked_ranges(PARTS)
        others = [
            self._checked_ranges(tuple(f"{weekday}-{part}" for part in PARTS))
            for weekday in range(7)
        ]
        open_days = set(cleaned.get("days") or ())
        if "days" not in self.errors and not open_days:
            self.add_error("days", NO_DAY)
        for weekday, other in enumerate(others):
            # Décocher un jour le ferme : ses horaires affichés sont alors ignorés. Des horaires
            # qu'on vient d'y saisir montrent en revanche un oubli de cocher le jour.
            names = [f"{weekday}-{part}" for part in PARTS]
            if (
                weekday not in open_days
                and other is not None
                and any(name in self.changed_data for name in names)
                and any(other)
            ):
                first = next(name for name, value in zip(names, other, strict=True) if value)
                self.add_error(first, CLOSED_DAY)
        needs_usual = any(
            weekday in open_days and other is not None and not any(other)
            for weekday, other in enumerate(others)
        )
        if needs_usual and usual is not None and not any(usual):
            self.add_error("morning_start", NO_USUAL)
        if not self.errors:
            own_hours = [any(other) for other in others]
            cleaned["week"] = [
                (others[weekday] if own_hours[weekday] else usual)
                if weekday in open_days
                else CLOSED
                for weekday in range(7)
            ]
            self._refuse_long_days(cleaned["week"], own_hours)
        if not self.errors:
            self._ask_future_start(cleaned.get("hours_since"))
        return cleaned

    def _ask_future_start(self, day: date | None) -> None:
        """Jusqu'à un jour futur, aucune heure n'est attendue : à confirmer avant (D-902)."""
        if day is None or day <= timezone.localdate() or day == hours_since():
            return
        shown = f"{day:%d.%m.}{day.year:04}"
        confirmed(
            self,
            "future_start",
            why=f"Le {shown} est dans le futur : d'ici là, aucune heure n'est attendue.",
            label=f"Oui, suivre les heures seulement dès le {shown}",
            subject=day.isoformat(),
        )


@transaction.atomic
def lock_settings() -> SiteSettings:
    """La ligne des réglages, créée au besoin, verrouillée jusqu'à la fin de la transaction : deux
    enregistrements simultanés passent l'un après l'autre (D-661)."""
    SiteSettings.objects.get_or_create(pk=1, defaults={"company_name": ""})
    return SiteSettings.objects.select_for_update().get(pk=1)


def save_working_hours(data: dict, *, actor) -> bool:
    """Enregistre les sept jours et la confirmation ; vrai si quelque chose a changé.

    ``data["week"]`` donne, du lundi au dimanche, les quatre heures de chaque jour (aucune : jour
    fermé). La ligne des réglages, verrouillée, sérialise deux enregistrements simultanés.
    """
    current = lock_settings()
    changed = False
    before = company_hours()
    wanted = [
        WorkingDay(weekday=weekday, **dict(zip(PARTS, hours, strict=True)))
        for weekday, hours in enumerate(data["week"])
    ]
    if compact(wanted) != compact(before):
        existing = {day.weekday for day in before}
        for day in wanted:
            values = {part: getattr(day, part) for part in PARTS}
            if day.weekday in existing:
                WorkingDay.objects.filter(pk=day.weekday).update(**values)
            else:
                day.save(force_insert=True)
        _journal("working_hours", compact(before), compact(wanted), actor=actor)
        changed = True
    tracked = bool(data.get("absences_tracked"))
    if tracked != current.absences_tracked:
        _journal("absences_tracked", YES_NO[current.absences_tracked], YES_NO[tracked], actor=actor)
        current.absences_tracked = tracked
        current.save(update_fields=["absences_tracked"])
        changed = True
    since = data.get("hours_since")
    if since != current.hours_since:
        _journal("hours_since", _day(current.hours_since), _day(since), actor=actor)
        current.hours_since = since
        current.save(update_fields=["hours_since"])
        changed = True
    return changed


def _day(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def _journal(field: str, old_value: str, new_value: str, *, actor) -> None:
    record(
        "settings.update",
        actor=actor,
        object_type="settings",
        object_id=1,
        field=field,
        old_value=old_value,
        new_value=new_value,
    )
