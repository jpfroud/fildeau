"""Rendez-vous d'une intervention (US3, FR-031, FR-033, D-032).

Un rendez-vous couvre un ou plusieurs jours consécutifs, 31 au plus ; son créneau (matin,
après-midi, toute la journée) ou ses heures précises valent pour chacun de ses jours. Pour
repérer un chevauchement, le matin couvre le jour jusqu'à 12 h, l'après-midi à partir de 12 h
et la journée tout le jour ; des heures qui se touchent ne se chevauchent pas.

Ce module ne dépend d'aucun modèle : les modèles, le planning et les formulaires s'en servent.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.templatetags.texts import WEEKDAYS as WEEKDAYS  # D-393 : un seul endroit
from apps.core.templatetags.texts import long_date as long_date

MAX_DAYS = 31
NOON = 12 * 60
END_OF_DAY = 24 * 60
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


class AppointmentSlot(models.TextChoices):
    MATIN = "matin", "Matin"
    APRES_MIDI = "apres_midi", "Après-midi"
    JOURNEE = "journee", "Toute la journée"
    HEURE = "heure", "Heures précises"


# Créneau dans une phrase (« lundi 14.12.2026, le matin ») et en abrégé (planning, alertes).
IN_A_SENTENCE = {
    AppointmentSlot.MATIN: "le matin",
    AppointmentSlot.APRES_MIDI: "l'après-midi",
    AppointmentSlot.JOURNEE: "toute la journée",
}
SHORT = {
    AppointmentSlot.MATIN: "matin",
    AppointmentSlot.APRES_MIDI: "après-midi",
    AppointmentSlot.JOURNEE: "journée",
}
# Minutes couvertes chaque jour, de la première incluse à la dernière exclue.
SLOT_MINUTES = {
    AppointmentSlot.MATIN: (0, NOON),
    AppointmentSlot.APRES_MIDI: (NOON, END_OF_DAY),
    AppointmentSlot.JOURNEE: (0, END_OF_DAY),
}


def _minutes(moment: time) -> int:
    return moment.hour * 60 + moment.minute


@dataclass(frozen=True)
class Appointment:
    """Rendez-vous ; vide (aucun jour) tant que l'intervention n'a pas de date."""

    start_date: date | None = None
    end_date: date | None = None
    slot: str = ""
    start_time: time | None = None
    end_time: time | None = None

    @classmethod
    def of(cls, intervention) -> Appointment:
        return cls(
            intervention.appointment_start_date,
            intervention.appointment_end_date,
            intervention.appointment_slot,
            intervention.start_time,
            intervention.end_time,
        )

    def __bool__(self) -> bool:
        return self.start_date is not None

    def validate(self) -> None:
        """ValidationError par champ du formulaire de planification, en français simple."""
        errors: dict[str, str] = {}
        if self.start_date is None:
            if self != Appointment():
                errors["start_date"] = "Indiquez le premier jour du rendez-vous."
            if errors:
                raise ValidationError(errors)
            return
        if self.end_date is None:
            errors["end_date"] = "Indiquez le dernier jour du rendez-vous."
        elif self.end_date < self.start_date:
            errors["end_date"] = "Le dernier jour ne peut pas précéder le premier."
        elif (self.end_date - self.start_date).days >= MAX_DAYS:
            errors["end_date"] = (
                f"Un rendez-vous couvre {MAX_DAYS} jours au plus : planifiez la suite à part."
            )
        if self.slot not in AppointmentSlot.values:
            errors["slot"] = "Choisissez un moment."  # « Moment » partout (R-22)
        elif self.slot == AppointmentSlot.HEURE:
            if self.start_time is None or self.end_time is None:
                errors["start_time"] = "Indiquez l'heure de début et l'heure de fin."
            elif self.end_time <= self.start_time:
                errors["end_time"] = "L'heure de fin doit suivre l'heure de début."
        elif self.start_time is not None or self.end_time is not None:
            errors["start_time"] = (
                "Ces heures ne servent qu'avec « Heures précises » : "
                "effacez-les ou choisissez ce moment."
            )
        if errors:
            raise ValidationError(errors)

    def covers(self, day: date) -> bool:
        return bool(self) and self.start_date <= day <= self.end_date

    def minutes(self) -> tuple[int, int]:
        """Partie de chaque jour couverte, en minutes depuis minuit."""
        if self.slot == AppointmentSlot.HEURE:
            return _minutes(self.start_time), _minutes(self.end_time)
        return SLOT_MINUTES[self.slot]

    def when(self, *, spaced: bool = False) -> str:
        """Créneau en abrégé : « matin », « journée » ou « 07:30–12:00 » ; ``spaced`` met des
        espaces autour du tiret des heures (« 07:30 – 12:00 », cartes du téléphone, s1-07)."""
        if not self:
            return ""
        if self.slot == AppointmentSlot.HEURE:
            dash = " – " if spaced else "–"
            return f"{self.start_time:%H:%M}{dash}{self.end_time:%H:%M}"
        return SHORT[self.slot]

    def label(self, year: bool = True) -> str:
        """Rendez-vous en toutes lettres, tel qu'il est montré et journalisé ; sans l'année pour
        une notification (relecture du Safari d'iPhone, R-106)."""
        if not self:
            return ""
        if self.slot == AppointmentSlot.HEURE:
            part = f"de {self.start_time:%H:%M} à {self.end_time:%H:%M}"
        else:
            part = IN_A_SENTENCE[self.slot]
        start, end = long_date(self.start_date, year), long_date(self.end_date, year)
        if self.end_date == self.start_date:
            return f"{start}, {part}"
        return f"du {start} au {end}, {part} chaque jour"

    def short(self) -> str:
        """Rendez-vous d'une carte de liste (relecture de l'iPhone, R-131) : « 23.12.2026, 07:30 –
        12:00 », ou « du 23.12 au 24.12.2026, matin » ; l'année des deux jours s'ils diffèrent."""
        if not self:
            return ""
        if self.end_date == self.start_date:
            days = f"{self.start_date:%d.%m.%Y}"
        elif self.end_date.year == self.start_date.year:
            days = f"du {self.start_date:%d.%m} au {self.end_date:%d.%m.%Y}"
        else:
            days = f"du {self.start_date:%d.%m.%Y} au {self.end_date:%d.%m.%Y}"
        return f"{days}, {self.when(spaced=True)}"


def overlapping_days(first: Appointment, second: Appointment) -> list[date]:
    """Jours où les deux rendez-vous se chevauchent (le même créneau vaut chaque jour)."""
    if not first or not second:
        return []
    start = max(first.start_date, second.start_date)
    end = min(first.end_date, second.end_date)
    if start > end:
        return []
    (first_start, first_end), (second_start, second_end) = first.minutes(), second.minutes()
    if first_start < second_end and second_start < first_end:
        return [start + timedelta(days=n) for n in range((end - start).days + 1)]
    return []
