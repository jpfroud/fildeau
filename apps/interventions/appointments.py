"""Rendez-vous d'une intervention (US3, FR-031, FR-033, D-032) et moment d'une étape de
chantier (spec 024, D-497).

Un rendez-vous couvre un ou plusieurs jours consécutifs, 31 au plus ; son créneau (matin,
après-midi, toute la journée) ou ses heures précises valent pour chacun de ses jours. Pour
repérer un chevauchement, le matin couvre le jour jusqu'à 12 h, l'après-midi à partir de 12 h
et la journée tout le jour ; des heures qui se touchent ne se chevauchent pas.

Une étape de chantier a un moment pris aux mêmes mots, avec les mêmes règles (``slot_errors``) ;
la partie du jour qu'il couvre suit les horaires de l'entreprise (``StepMoment``, R3).

Ce module ne dépend d'aucun modèle : les modèles, le planning et les formulaires s'en servent.
"""

from dataclasses import dataclass
from datetime import date, time, timedelta

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.templatetags.texts import MONTHS as MONTHS  # D-393 : un seul endroit
from apps.core.templatetags.texts import WEEKDAYS as WEEKDAYS
from apps.core.templatetags.texts import long_date as long_date

MAX_DAYS = 31
# Les années du planning : hors d'elles, une faute de frappe (« 27 » s'envoie 0027 ; D-897).
YEARS = range(2000, 2101)
YEAR_TYPO = f"Vérifiez l'année : entre {YEARS[0]} et {YEARS[-1]}."
NOON = 12 * 60
END_OF_DAY = 24 * 60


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


def slot_errors(
    slot: str, start_time: time | None, end_time: time | None, *, noun: str = "moment"
) -> dict[str, str]:
    """Erreurs du créneau et de ses heures, par champ (spec 024, R2) : celles du rendez-vous
    d'une intervention et du moment d'une étape de chantier, avec le même mot (recette R26-14)."""
    if slot not in AppointmentSlot.values:
        return {"slot": f"Choisissez un {noun}."}
    if slot == AppointmentSlot.HEURE:
        if start_time is None or end_time is None:
            return {"start_time": "Indiquez l'heure de début et l'heure de fin."}
        # En minutes entières, comme la fenêtre du jour : 10:00:00 à 10:00:30 ne couvre rien.
        if _minutes(end_time) <= _minutes(start_time):
            return {"end_time": "L'heure de fin doit suivre l'heure de début."}
        return {}
    if start_time is not None or end_time is not None:
        return {
            "start_time": (
                "Ces heures ne servent qu'avec « Heures précises » : "
                f"effacez-les ou choisissez ce {noun}."
            )
        }
    return {}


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
        if self.start_date.year not in YEARS:
            errors["start_date"] = YEAR_TYPO
        if self.end_date is None:
            errors["end_date"] = "Indiquez le dernier jour du rendez-vous."
        elif self.end_date.year not in YEARS:
            # Une fois : « Dernier jour » vide reprend le premier, déjà signalé.
            if self.end_date != self.start_date:
                errors["end_date"] = YEAR_TYPO
        elif self.end_date < self.start_date:
            errors["end_date"] = "Le dernier jour ne peut pas précéder le premier."
        elif (self.end_date - self.start_date).days >= MAX_DAYS:
            errors["end_date"] = (
                f"Un rendez-vous couvre {MAX_DAYS} jours au plus : planifiez la suite à part."
            )
        # Mêmes règles que le moment d'une étape (spec 024, R2), au nom du champ : « Moment »
        # partout (R-22).
        errors.update(slot_errors(self.slot, self.start_time, self.end_time, noun="moment"))
        if errors:
            raise ValidationError(errors)

    def covers(self, day: date) -> bool:
        return bool(self) and self.start_date <= day <= self.end_date

    def minutes(self) -> tuple[int, int]:
        """Partie de chaque jour couverte, en minutes depuis minuit."""
        if self.slot == AppointmentSlot.HEURE:
            return _minutes(self.start_time), _minutes(self.end_time)
        return SLOT_MINUTES[self.slot]

    def minutes_on(self, day: date, hours=None) -> tuple[int, int]:
        """Partie du jour ``day`` couverte ; avec ``hours`` (horaires de l'entreprise par jour de
        la semaine, ``DayHours``), « Toute la journée » couvre les heures de travail de ce
        jour-là, pas la nuit : une visite à 20:30 ne la croise pas (recette R26-9, D-628). « Matin »
        commence et « Après-midi » finit aux mêmes heures (R15-T1, D-851)."""
        start, end = self.minutes()
        if self.slot != AppointmentSlot.HEURE and hours:
            day_hours = hours.get(day.weekday())
            if day_hours is not None and not day_hours.closed:
                ranges = day_hours.ranges()
                opens, closes = max(start, ranges[0][0]), min(end, ranges[-1][1])
                if opens < closes:  # sinon l'entreprise ne travaille pas ce demi-jour-là
                    return opens, closes
        return start, end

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


def overlapping_days(first: Appointment, second: Appointment, hours=None) -> list[date]:
    """Jours où les deux rendez-vous se chevauchent (le même créneau vaut chaque jour) ;
    ``hours`` : horaires de l'entreprise, un travail sans heure précise ne couvrant alors que
    les heures de travail de chaque jour (``Appointment.minutes_on``, recette R26-9, D-628)."""
    if not first or not second:
        return []
    start = max(first.start_date, second.start_date)
    end = min(first.end_date, second.end_date)
    if start > end:
        return []
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    found = []
    for day in days:
        (first_start, first_end) = first.minutes_on(day, hours)
        (second_start, second_end) = second.minutes_on(day, hours)
        if first_start < second_end and second_start < first_end:
            found.append(day)
    return found


@dataclass(frozen=True)
class StepMoment:
    """Moment d'une étape de chantier (spec 024, D-497) : le même chaque jour de l'étape.

    ``window`` et ``occupies`` reçoivent les horaires de l'entreprise du jour en valeurs (un
    objet avec ``morning`` et ``afternoon``, des paires de minutes ou None ; None quand ils ne
    sont pas saisis) : la règle ne les relit jamais (revue technique, RV8). Le matin s'arrête à
    la **séparation** du jour : la fin de la plage du matin, sinon le début de celle de
    l'après-midi, sinon midi (R3)."""

    slot: str = AppointmentSlot.JOURNEE.value
    start_time: time | None = None
    end_time: time | None = None

    def __post_init__(self):
        # Texte simple : un membre de ``AppointmentSlot`` et sa valeur font le même moment,
        # égaux et de même empreinte.
        object.__setattr__(self, "slot", str(self.slot))

    @classmethod
    def of(cls, step) -> StepMoment:
        """Depuis une étape (ou toute chose qui a ``slot``, ``start_time`` et ``end_time``)."""
        return cls(step.slot, step.start_time, step.end_time)

    @property
    def all_day(self) -> bool:
        return self.slot == AppointmentSlot.JOURNEE

    @property
    def precise(self) -> bool:
        return self.slot == AppointmentSlot.HEURE

    def window(self, day_hours=None) -> tuple[int, int]:
        """Partie du jour couverte, en minutes depuis minuit, la fin exclue (R3)."""
        if self.precise:
            return _minutes(self.start_time), _minutes(self.end_time)
        if self.slot == AppointmentSlot.MATIN:
            return 0, split(day_hours)
        if self.slot == AppointmentSlot.APRES_MIDI:
            return split(day_hours), END_OF_DAY
        return 0, END_OF_DAY

    def occupies(self, day_hours=None) -> bool:
        """Un jour ouvert est occupé, sauf par une étape « Matin » un jour de la semaine sans
        plage du matin, ou « Après-midi » sans plage de l'après-midi (R4) ; sans horaires
        saisis, tous les jours ouverts, comme avant (D-271)."""
        if day_hours is None:
            return True
        if self.slot == AppointmentSlot.MATIN:
            return bool(day_hours.morning)
        if self.slot == AppointmentSlot.APRES_MIDI:
            return bool(day_hours.afternoon)
        return True

    def minutes(self) -> tuple[int, int]:
        """Partie de chaque jour comptée comme celle d'un rendez-vous (`Appointment.minutes`) :
        clé de l'ordre de la journée du terrain (R7)."""
        if self.precise:
            return _minutes(self.start_time), _minutes(self.end_time)
        return SLOT_MINUTES[self.slot]

    @property
    def when(self) -> str:
        """« Matin », « Après-midi », « 10:00–15:30 » ; rien pour toute la journée."""
        if self.precise:
            return f"{self.start_time:%H:%M}–{self.end_time:%H:%M}"
        if self.all_day:
            return ""
        return AppointmentSlot(self.slot).label

    @property
    def spaced(self) -> str:
        """``when`` avec des espaces autour du tiret des heures, comme les cartes d'intervention
        du téléphone (« 10:00 – 15:30 », s1-07)."""
        return self.when.replace("–", " – ") if self.precise else self.when

    @property
    def short(self) -> str:
        """« matin », « après-midi », « 10:00–15:30 » (mois, infobulles) ; rien pour la journée."""
        if self.precise:
            return self.when
        if self.all_day:
            return ""
        return SHORT[self.slot]

    @property
    def in_a_sentence(self) -> str:
        """« le matin », « l'après-midi », « de 10:00 à 15:30 » ; rien pour toute la journée."""
        if self.precise:
            return f"de {self.start_time:%H:%M} à {self.end_time:%H:%M}"
        if self.all_day:
            return ""
        return IN_A_SENTENCE[self.slot]


def split(day_hours=None) -> int:
    """Séparation du matin et de l'après-midi d'un jour, en minutes (R3)."""
    if day_hours is not None and day_hours.morning:
        return day_hours.morning[1]
    if day_hours is not None and day_hours.afternoon:
        return day_hours.afternoon[0]
    return NOON
