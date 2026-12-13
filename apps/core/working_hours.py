"""Horaires de l'entreprise et confirmation des absences (FR-016, D-076, contracts/routes.md).

Les sept lignes ``WorkingDay`` sont créées au premier enregistrement, jamais à la lecture :
tant qu'elles n'existent pas, les horaires ne sont pas renseignés et le planning n'affiche
jamais « Disponible ». Rien n'est prérempli ni inventé. Chaque modification est journalisée.
"""

from django import forms
from django.db import transaction

from .audit import record
from .models import SiteSettings, WorkingDay

DAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
SHORT_DAYS = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")
PARTS = ("morning_start", "morning_end", "afternoon_start", "afternoon_end")
LABELS = {
    "morning_start": "Matin, de",
    "morning_end": "Matin, à",
    "afternoon_start": "Après-midi, de",
    "afternoon_end": "Après-midi, à",
}
NO_RANGE = "Indiquez les horaires d'au moins un jour."
NOT_SET = "non renseignés"
YES_NO = {True: "oui", False: "non"}


def company_hours() -> list[WorkingDay]:
    """Les sept jours, du lundi au dimanche ; liste vide tant que la Direction n'a rien saisi."""
    return list(WorkingDay.objects.order_by("weekday"))


def absences_tracked() -> bool:
    """Vrai quand la Direction a confirmé que les absences de l'équipe sont saisies."""
    return SiteSettings.objects.filter(pk=1, absences_tracked=True).exists()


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


def initial_values() -> dict:
    initial = {"absences_tracked": absences_tracked()}
    for day in company_hours():
        for part in PARTS:
            initial[f"{day.weekday}-{part}"] = getattr(day, part)
    return initial


class WorkingHoursForm(forms.Form):
    """Sept jours, deux plages chacun (facultatives), et la confirmation des absences."""

    absences_tracked = forms.BooleanField(
        label="Les absences de l'équipe sont saisies dans Fildeau",
        required=False,
        help_text=(
            "Cochez seulement si chaque congé ou formation est saisi dans « Absences » : "
            "le planning peut alors dire qui est disponible, et quand."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for weekday in range(7):
            for part in PARTS:
                self.fields[f"{weekday}-{part}"] = forms.TimeField(
                    label=LABELS[part],
                    required=False,
                    widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                    error_messages={"invalid": "Indiquez une heure, par exemple 07:30."},
                )

    def days(self) -> list[tuple[str, list]]:
        """Pour le gabarit : le nom de chaque jour et ses quatre champs."""
        return [(DAYS[day], [self[f"{day}-{part}"] for part in PARTS]) for day in range(7)]

    def clean(self):
        cleaned = super().clean()
        has_range = False
        for weekday in range(7):
            names = [f"{weekday}-{part}" for part in PARTS]
            if any(name in self.errors for name in names):
                continue
            morning_start, morning_end, afternoon_start, afternoon_end = (
                cleaned.get(name) for name in names
            )
            for label, start, end, start_name, end_name in (
                ("du matin", morning_start, morning_end, names[0], names[1]),
                ("de l'après-midi", afternoon_start, afternoon_end, names[2], names[3]),
            ):
                if (start is None) != (end is None):
                    missing = start_name if start is None else end_name
                    self.add_error(missing, f"Indiquez le début et la fin de la plage {label}.")
                elif start is not None and end <= start:
                    self.add_error(end_name, "La fin doit suivre le début.")
                elif start is not None:
                    has_range = True
            if (
                morning_end is not None
                and afternoon_start is not None
                and morning_start is not None
                and afternoon_end is not None
                and afternoon_start < morning_end
            ):
                self.add_error(names[2], "L'après-midi commence après la fin du matin.")
        if not has_range and not self.errors:
            self.add_error(None, NO_RANGE)
        return cleaned


@transaction.atomic
def save_working_hours(data: dict, *, actor) -> bool:
    """Enregistre les horaires et la confirmation ; vrai si quelque chose a changé.

    La ligne des réglages, verrouillée, sérialise deux enregistrements simultanés.
    """
    SiteSettings.objects.get_or_create(pk=1, defaults={"company_name": ""})
    current = SiteSettings.objects.select_for_update().get(pk=1)
    changed = False
    before = company_hours()
    wanted = [
        WorkingDay(weekday=weekday, **{part: data.get(f"{weekday}-{part}") for part in PARTS})
        for weekday in range(7)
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
    return changed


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
