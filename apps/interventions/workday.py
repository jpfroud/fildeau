"""La journée de chaque intervenant en mots courts (N-G1, décision 26 du plan du bureau ; D-484).

À côté de son nom, avant d'envoyer une urgence (spécification 004, FR-015) : « 10:00–11:30, Rue
des Lilas 4 » ou « Matin, Rue des Lilas 4 » pour chaque intervention de ce jour au planning, dans
l'ordre de l'heure ; « Congé » ou « Absent » avec son moment, jamais le motif (FR-012, D-462) ;
« Chantier X – Étape » pour une étape de ses équipes ; « En rendez-vous » avec l'heure ou le
moment pour un rendez-vous simple (spécification 025, R6), jamais son titre ni son lieu ; « Rien
de planifié » quand il n'y a rien.
Jamais « Disponible » deviné (D-077), et rien n'empêche de choisir la personne (D-032). Trois
lectures (quatre avec les rendez-vous), quel que soit le nombre de personnes.
"""

from collections import defaultdict
from datetime import date

from . import absences, meetings, planning, sites
from .appointments import Appointment, AppointmentSlot
from .availability import NOTHING_PLANNED
from .models import IN_PLANNING, AbsenceReason, Assignment

LEAVE = "Congé"
AWAY = "Absent"
MOMENT = {
    AppointmentSlot.JOURNEE: "",
    AppointmentSlot.MATIN: " le matin",
    AppointmentSlot.APRES_MIDI: " l'après-midi",
}
# Le créneau en tête de ligne : l'heure, sinon le moment, avec une majuscule.
SLOT_WORD = {
    AppointmentSlot.MATIN: "Matin",
    AppointmentSlot.APRES_MIDI: "Après-midi",
    AppointmentSlot.JOURNEE: "Journée",
}


MEETING_MOMENT = {
    AppointmentSlot.JOURNEE: "toute la journée",
    AppointmentSlot.MATIN: "le matin",
    AppointmentSlot.APRES_MIDI: "l'après-midi",
}


def _absence_text(absence) -> str:
    label = LEAVE if absence.reason == AbsenceReason.CONGE else AWAY
    return label + MOMENT.get(absence.period, "")


def _work(intervention) -> tuple[tuple, str]:
    appointment = Appointment.of(intervention)
    start, end = appointment.minutes()
    when = appointment.when() if appointment.slot == AppointmentSlot.HEURE else ""
    when = when or SLOT_WORD.get(appointment.slot, "")
    street = intervention.location.building.street_line
    return (start, end, intervention.number), f"{when}, {street}"


def day_texts(people, day: date) -> dict[int, list[str]]:
    """``{identifiant du compte: [lignes]}`` pour ``day`` : absences, interventions, étapes."""
    ids = [person.pk for person in people]
    texts: dict[int, list[str]] = defaultdict(list)
    for absence in absences.in_force(day, day).filter(worker_id__in=ids).order_by("start_date"):
        texts[absence.worker_id].append(_absence_text(absence))
    works: dict[int, list[tuple]] = defaultdict(list)
    found = Assignment.objects.filter(
        worker_id__in=ids,
        intervention__status__in=IN_PLANNING,
        intervention__appointment_start_date__lte=day,
        intervention__appointment_end_date__gte=day,
    ).select_related("intervention__location__building")
    for assignment in found:
        works[assignment.worker_id].append(_work(assignment.intervention))
    wanted_ids = set(ids)
    for meeting in meetings.occupying(day, day):
        span = meeting.span()
        start, end = span.minutes()
        when = span.when() if span.slot == AppointmentSlot.HEURE else MEETING_MOMENT[span.slot]
        for person in meeting.people.all():
            if person.pk in wanted_ids:
                works[person.pk].append(((start, end, ""), f"En rendez-vous {when}"))
    for worker_id, items in works.items():
        texts[worker_id] += [text for _order, text in sorted(items)]
    # Étapes de chantier : seulement un jour qu'elles peuvent occuper (D-271).
    if planning.working_day(day):
        wanted = set(ids)
        for span in sites.provider().spans(day, day, today=day):
            if span.worker_id in wanted:
                texts[span.worker_id].append(span.title)
    return {pk: texts[pk] or [NOTHING_PLANNED] for pk in ids}
