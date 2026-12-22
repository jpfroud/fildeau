"""Pause de midi de l'entreprise dans une plage d'heures (recette R10-6, D-640).

La pause d'un jour ouvert va de la fin du matin au début de l'après-midi (Horaires, D-076). Une
plage qui la dépasse des deux côtés la dit (« Pause de 12:00 à 13:00 comprise ») et propose
« Retirer la pause », coché d'avance par la page ; retirée, la plage devient deux lignes
d'heures (11:00–12:00 et 13:00–14:00). Vaut pour le chronomètre, la saisie à la main, le
rapport et la correction du bureau ; le serveur refait toujours le calcul.
"""

import json
from datetime import date, time

from apps.core.models import WorkingDay

from .models import duration_label


def company_breaks() -> dict[int, tuple[time, time]]:
    """La pause de chaque jour qui a un matin et un après-midi (0 pour lundi)."""
    return {
        day.weekday: (day.morning_end, day.afternoon_start)
        for day in WorkingDay.objects.all()
        if day.morning_end and day.afternoon_start and day.morning_end < day.afternoon_start
    }


def within(day: date | None, start: time | None, end: time | None) -> tuple[time, time] | None:
    """La pause du jour si la plage la dépasse des deux côtés (commencée avant, finie après),
    sinon None : un travail de 12:00 à 13:00 pile, ou commencé à 12:00, garde toutes ses heures
    (relecture de R10-6)."""
    if day is None or start is None or end is None:
        return None
    pause = company_breaks().get(day.weekday())
    if pause is not None and start < pause[0] and end > pause[1]:
        return pause
    return None


def pieces(day, start, end, remove_break) -> list[tuple[time | None, time | None]]:
    """Les plages à enregistrer : la plage entière, ou ses deux morceaux de part et d'autre de
    la pause quand elle est retirée (jamais vides : la plage dépasse la pause des deux côtés)."""
    pause = within(day, start, end) if remove_break else None
    if pause is None:
        return [(start, end)]
    return [(start, pause[0]), (pause[1], end)]


def page_data() -> str:
    """Les pauses de la semaine pour la page (``data-break``) : le calcul en direct."""
    return json.dumps(
        {
            str(weekday): [f"{start:%H:%M}", f"{end:%H:%M}", duration_label(_minutes(start, end))]
            for weekday, (start, end) in company_breaks().items()
        }
    )


def _minutes(start: time, end: time) -> int:
    return (end.hour - start.hour) * 60 + end.minute - start.minute
