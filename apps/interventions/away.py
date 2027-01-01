"""Travail posé sur une absence ou sur une demi-journée non travaillée (recette, R28-6, R46-3,
R47-1 ; D-626).

Il est signalé comme deux rendez-vous à la même heure (N-G2) : « Noé Exemple est absent ce
matin-là » au jour, « … est absent le matin du lundi 05.01 » à la semaine, au tableau de bord et
sur la fiche. Fonctions pures : l'appelant lit les absences et les jours de travail (une lecture
chacun), jamais une requête par personne.

Une absence couvre son moment comme un rendez-vous (``SLOT_MINUTES`` : le matin avant 12 h,
l'après-midi à partir de 12 h, la journée entière) ; une demi-journée non travaillée d'un temps
partiel (lot F6, D-268) aussi. Un travail les croise quand leurs minutes se croisent un jour qu'ils
ont en commun.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from apps.core.templatetags.texts import long_date

from .appointments import IN_A_SENTENCE, SLOT_MINUTES, Appointment, AppointmentSlot

# Le moment dans la phrase d'un seul jour (vue du jour) : « ce matin-là ».
THAT_TIME = {
    AppointmentSlot.JOURNEE: "ce jour-là",
    AppointmentSlot.MATIN: "ce matin-là",
    AppointmentSlot.APRES_MIDI: "cet après-midi-là",
}
_ORDER = (AppointmentSlot.JOURNEE, AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI)


@dataclass(frozen=True)
class Off:
    """Une absence, ou une demi-journée non travaillée (``working``), qui tombe pendant un
    travail : son premier jour commun et son moment."""

    day: date
    period: str
    working: bool = False

    def sentence(self, name: str, *, dated: bool = True, year: bool = False) -> str:
        """« Noé Exemple est absent le matin du lundi 05.01 » ; « … ne travaille pas le mercredi
        06.01 » ; ``dated`` faux : « … est absent ce matin-là » (un seul jour montré)."""
        verb = "ne travaille pas" if self.working else "est absent"
        if not dated:
            return f"{name} {verb} {THAT_TIME[self.period]}"
        day = long_date(self.day, year)
        if self.period == AppointmentSlot.JOURNEE:
            return f"{name} {verb} le {day}"
        return f"{name} {verb} {IN_A_SENTENCE[self.period]} du {day}"


def overlaps(period: str, start: int, end: int) -> bool:
    """Le moment ``period`` d'un jour croise ces minutes."""
    first, last = SLOT_MINUTES[period]
    return start < last and first < end


def off_periods(half) -> list[str]:
    """Moments non travaillés d'un jour d'après ses demi-journées (``schedules.HalfDays``)."""
    if half.none:
        return [AppointmentSlot.JOURNEE]
    return [
        period
        for period, worked in (
            (AppointmentSlot.MATIN, half.morning),
            (AppointmentSlot.APRES_MIDI, half.afternoon),
        )
        if not worked
    ]


def first_off(span: Appointment, absences=(), halves=None, worker_id=None) -> Off | None:
    """La première absence de la personne (``absences`` : les siennes, en vigueur) ou sa première
    demi-journée non travaillée (``halves`` : ``schedules.half_days(...)``) qui tombe pendant
    ``span`` ; None s'il n'y en a aucune."""
    if not span:
        return None
    start, end = span.minutes()
    found = []
    for absence in absences:
        if not overlaps(absence.period, start, end):
            continue
        first = max(span.start_date, absence.start_date)
        if first <= min(span.end_date, absence.end_date):
            found.append(Off(first, absence.period))
    if halves is not None:
        # Par nombre de jours : le 31.12.9999 n'a pas de lendemain (D-897).
        for after in range((span.end_date - span.start_date).days + 1):
            day = span.start_date + timedelta(days=after)
            for period in off_periods(halves.of(worker_id, day)):
                if overlaps(period, start, end):
                    found.append(Off(day, period, working=True))
    if not found:
        return None
    return min(found, key=lambda off: (off.day, off.working, _ORDER.index(off.period)))


def on_day(span: Appointment, day: date) -> Appointment:
    """Le rendez-vous réduit à un de ses jours (le même créneau vaut chaque jour)."""
    return replace(span, start_date=day, end_date=day)
