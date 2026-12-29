"""Rendez-vous simples (spécification 025, D-523 à D-528) : lectures, droits et services.

Un rendez-vous occupe ses personnes comme une absence occupe un intervenant (R1, R4) : la semaine,
le mois, le jour, « Qui est disponible » et l'accueil le lisent ici ; il n'entre dans aucun
compteur, aucune facturation ni aucune feuille d'heures (FR-019). Ce module ne lit ni le planning
ni les absences, qui le lisent : ses alertes lisent leurs tables directement.

- Droits (R10) : le bureau et la Direction notent, modifient, retirent et marquent « Rendue » ;
  une personne du rendez-vous ouvre sa fiche (jamais une offre) ; un sous-traitant, rien.
- Version (R9) : chaque enregistrement relit la ligne sous verrou et refuse une version dépassée ;
  rien n'est écrasé (FR-015).
- Journal (R11) : ``meeting.create``, ``meeting.update`` (un par champ changé),
  ``meeting.remove``, ``meeting.hand`` et ``meeting.unhand`` ; les textes saisis, les personnes
  par leurs identifiants, comme une absence.
- Notifications (R7) : ``extensions.meeting_changed`` dans la transaction, avec l'état avant et
  après ; l'app des notifications s'y inscrit (ce module ne l'importe pas).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, IntegerField, Prefetch, Q, Value, When
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.audit import record
from apps.core.seen import reopen
from apps.core.templatetags.texts import de
from apps.core.working_hours import company_hours

from . import closures, extensions
from .access import check_office
from .appointments import NOON, SHORT, Appointment, AppointmentSlot, long_date, overlapping_days
from .availability import DayHours
from .models import Absence, AbsenceReason, Assignment, Meeting, MeetingKind, Status

# Interventions qui occupent leurs intervenants : ``planning.BUSY``, que ce module ne lit pas.
BUSY = (Status.PLANIFIEE, Status.EN_COURS)
FIELDS = (
    "title",
    "kind",
    "start_date",
    "end_date",
    "slot",
    "start_time",
    "end_time",
    "place",
    "note",
)
STALE = reopen(
    "Ce rendez-vous a été modifié entre-temps par quelqu'un d'autre : rien n'a été enregistré."
)
NO_PEOPLE = "Ajoutez au moins une personne."
NOT_PROPOSED = "Cette personne ne peut pas être ajoutée à un rendez-vous."
# « Mes rendez-vous » de l'accueil du bureau (R12) : aujourd'hui et les 14 jours suivants.
UPCOMING_DAYS = 14
UPCOMING_SHOWN = 5


# Lectures --------------------------------------------------------------------------------------


def _by_name():
    return get_user_model().objects.order_by("last_name", "first_name", "username")


def proposed_people(kept=()):
    """Personnes proposées (FR-003, D-528) : comptes actifs du personnel, jamais un sous-traitant ;
    le terrain d'abord, puis le bureau et la Direction, chaque groupe par nom. ``kept`` : les
    personnes déjà sur le rendez-vous, gardées même désactivées (R3)."""
    return (
        get_user_model()
        .objects.filter(here_q() | Q(pk__in=list(kept)))
        .staff()
        .annotate(
            field_first=Case(
                When(is_field_worker=True, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("field_first", "last_name", "first_name", "username")
    )


def visible_to(user):
    """Rendez-vous non retirés que la personne peut ouvrir (R10, FR-017, FR-018)."""
    current = Meeting.objects.filter(removed_at__isnull=True)
    if user.allows("office"):
        return current
    if not user.is_active or user.is_subcontractor:
        return current.none()
    return current.filter(people=user).exclude(kind=MeetingKind.OFFRE)


def openable(user, meeting_id: int) -> Meeting:
    """Fiche d'un rendez-vous (R10). ``PermissionDenied`` (403) si la personne ne peut pas le
    voir, même pour un numéro inconnu : rien n'est révélé ; ``Meeting.DoesNotExist`` (404
    « n'existe plus ») pour un rendez-vous retiré qu'elle pouvait voir."""
    meeting = (
        Meeting.objects.filter(pk=meeting_id)
        .select_related("created_by", "handed_by")
        .prefetch_related(Prefetch("people", queryset=_by_name()))
        .first()
    )
    if meeting is None:
        raise PermissionDenied
    if user.allows("office"):
        allowed = True
    elif user.is_subcontractor or meeting.is_offer:
        allowed = False
    else:
        allowed = any(person.pk == user.pk for person in meeting.people.all())
    if not allowed:
        raise PermissionDenied
    if meeting.is_removed:
        raise Meeting.DoesNotExist
    return meeting


def in_period(start: date, end: date):
    """Rendez-vous non retirés qui touchent ces jours, avec leurs personnes par nom (une lecture
    de plus) ; les offres comprises (elles n'ont personne)."""
    return (
        Meeting.objects.filter(removed_at__isnull=True, start_date__lte=end, end_date__gte=start)
        .prefetch_related(Prefetch("people", queryset=_by_name()))
        .order_by("start_date", "pk")
    )


def occupying(start: date, end: date) -> list[Meeting]:
    """Rendez-vous qui occupent leurs personnes ces jours-là : les offres n'occupent personne."""
    return [meeting for meeting in in_period(start, end) if not meeting.is_offer]


def day_order(meeting: Meeting) -> tuple:
    """Ordre de la vue du jour (R13) : le matin, puis « journée », puis l'après-midi, à l'heure."""
    span = meeting.span()
    first, last = span.minutes()
    whole = meeting.slot == AppointmentSlot.JOURNEE
    return (1 if whole else 0 if first < NOON else 2, first, last, meeting.pk)


def busy_at(day: date, minute: int) -> set[int]:
    """Personnes en rendez-vous à cette minute de ce jour (proposition d'une urgence, R6) : même
    règle des minutes que ``absences.away_at`` ; une demi-journée prend aussi la plage de
    l'entreprise de ce moment (07:30–12:30, par exemple), comme la ligne « Disponible » du jour
    (relecture de f4 n° 13)."""
    found: set[int] = set()
    parts = None
    for meeting in occupying(day, day):
        span = meeting.span()
        first, last = span.minutes()
        inside = first <= minute < last
        if not inside and span.slot in (AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI):
            parts = _company_parts(day) if parts is None else parts
            part = parts.get(span.slot)
            inside = bool(part) and part[0] <= minute < part[1]
        if inside:
            found.update(person.pk for person in meeting.people.all())
    return found


def _company_parts(day: date) -> dict:
    """Plages du matin et de l'après-midi de l'entreprise ce jour, en minutes ; une lecture."""
    working = {row.weekday: row for row in company_hours()}.get(day.weekday())
    if working is None:
        return {}
    hours = DayHours.of(working)
    return {AppointmentSlot.MATIN: hours.morning, AppointmentSlot.APRES_MIDI: hours.afternoon}


def for_person(user, start: date, end: date) -> list[Meeting]:
    """Rendez-vous de cette personne qui touchent ces jours (accueil et semaine du terrain), dans
    l'ordre des jours puis de la vue du jour ; sans leurs personnes, qu'aucune de ces pages ne lit
    (une lecture de moins ; relecture de f4 n° 9)."""
    found = (
        in_period(start, end)
        .prefetch_related(None)
        .filter(people=user)
        .exclude(kind=MeetingKind.OFFRE)
    )
    return sorted(found, key=lambda meeting: (meeting.start_date, day_order(meeting)))


def coming_for(user, today: date, limit: int) -> list[Meeting]:
    """« À venir » du terrain (FR-010) : ses rendez-vous qui commencent après aujourd'hui, par
    date puis dans l'ordre de la vue du jour ; ``limit`` au plus."""
    found = (
        Meeting.objects.filter(removed_at__isnull=True, start_date__gt=today, people=user)
        .exclude(kind=MeetingKind.OFFRE)
        .order_by("start_date", "pk")[: limit * 2]
    )
    return sorted(found, key=lambda meeting: (meeting.start_date, day_order(meeting)))[:limit]


def upcoming_for(user, today: date) -> list[Meeting]:
    """« Mes rendez-vous » de l'accueil du bureau (R12) : aujourd'hui et les 14 jours suivants,
    cinq au plus."""
    return for_person(user, today, today + timedelta(days=UPCOMING_DAYS))[:UPCOMING_SHOWN]


def open_offers(limit_day: date | None = None):
    """Offres à rendre ni rendues ni retirées (« Échéances chantiers », R8), par date."""
    offers = Meeting.objects.filter(
        removed_at__isnull=True, kind=MeetingKind.OFFRE, handed_at__isnull=True
    )
    if limit_day is not None:
        offers = offers.filter(start_date__lte=limit_day)
    return offers.order_by("start_date", "pk")


def label(meeting: Meeting) -> str:
    """« Séance – Point avec l'architecte » : la sorte et le titre (barres, listes, R4)."""
    return f"{meeting.get_kind_display()} – {meeting.title}"


def days_phrase(days: list[date]) -> str:
    if len(days) == 1:
        return f"le {long_date(days[0])}"
    return f"du {long_date(days[0])} au {long_date(days[-1])}"


def meeting_alerts(span: Appointment, names: dict[int, str], *, exclude=None) -> list[str]:
    """Une alerte par personne et par autre rendez-vous qui chevauche ce créneau (R5) : après
    l'enregistrement d'un rendez-vous et après « Planifier » une intervention."""
    if not span or not names:
        return []
    links = (
        Meeting.people.through.objects.filter(
            user_id__in=names,
            meeting__removed_at__isnull=True,
            meeting__start_date__lte=span.end_date,
            meeting__end_date__gte=span.start_date,
        )
        .exclude(meeting__kind=MeetingKind.OFFRE)
        .select_related("meeting")
        .order_by("meeting__start_date", "meeting_id", "user_id")
    )
    if exclude is not None:
        links = links.exclude(meeting_id=exclude)
    alerts = []
    hours = weekday_hours()
    for link in links:
        other = link.meeting.span()
        days = overlapping_days(span, other, hours)
        if days:
            alerts.append(
                f"Attention : {names[link.user_id]} a le rendez-vous « {link.meeting.title} » "
                f"{days_phrase(days)} ({other.when()})."
            )
    return alerts


def weekday_hours() -> dict[int, DayHours]:
    """Horaires de l'entreprise par jour de la semaine (vide tant qu'ils ne sont pas saisis) :
    deux travaux ne se croisent que pendant les heures de travail d'une journée entière (recette
    R26-9, D-628) ; une lecture."""
    days = company_hours()
    if len(days) != 7:
        return {}
    return {day.weekday: DayHours.of(day) for day in days}


def office_absences(ids, start: date, end: date) -> list[Absence]:
    """Congés acceptés du bureau et de la Direction, en absences « Congé » non enregistrées : la
    ligne de la semaine et les alertes les lisent comme celles du terrain (relecture de f4 n° 7)."""
    return [
        Absence(
            worker_id=person,
            start_date=first,
            end_date=last,
            period=period,
            reason=AbsenceReason.CONGE,
        )
        for person, first, last, period, _kind in extensions.office_leaves(ids, start, end)
    ]


def alerts(meeting: Meeting, people) -> list[str]:
    """Après l'enregistrement (FR-003, R5) : une alerte par jour fermé (jour férié observé ou
    fermeture, comme « Planifier » ; spécification 025, cas limites), puis par personne déjà prise
    ces jours-là (absence ou congé accepté, intervention planifiée ou en cours, autre
    rendez-vous) ; aucune ne bloque."""
    if meeting.is_offer or not people:
        return []
    span = meeting.span()
    names = {person.pk: person.display_name for person in people}
    closed = closures.closed_days(span.start_date, span.end_date)
    found = [
        f"Attention : le {long_date(day)} est fermé ({name})."
        for day, name in sorted(closed.days.items())
        if span.start_date <= day <= span.end_date
    ]
    absences = list(
        Absence.objects.filter(
            removed_at__isnull=True,
            worker__in=names,
            start_date__lte=span.end_date,
            end_date__gte=span.start_date,
        ).order_by("worker__last_name", "worker__first_name", "start_date", "pk")
    )
    office = [person.pk for person in people if not person.is_field_worker]
    absences += office_absences(office, span.start_date, span.end_date)
    for absence in absences:
        days = overlapping_days(span, absence.span())
        if days:
            # Tournure neutre : « absence de X », sans motif, comme après « Planifier » (D-771).
            found.append(
                f"Attention : absence {de(names[absence.worker_id])} {days_phrase(days)} "
                f"({SHORT[absence.period]})."
            )
    assignments = (
        Assignment.objects.filter(
            worker__in=names,
            intervention__status__in=BUSY,
            intervention__appointment_start_date__lte=span.end_date,
            intervention__appointment_end_date__gte=span.start_date,
        )
        .select_related("intervention")
        .order_by("intervention__appointment_start_date", "intervention__number", "worker_id")
    )
    hours = weekday_hours()
    for assignment in assignments:
        appointment = Appointment.of(assignment.intervention)
        days = overlapping_days(span, appointment, hours)
        if days:
            found.append(
                f"Attention : {names[assignment.worker_id]} a l'intervention "
                f"{assignment.intervention.number} {days_phrase(days)} ({appointment.when()})."
            )
    # Une étape de chantier au même moment (recette R26-16, D-830), comme après « Planifier ».
    from .absences import site_alerts  # ce module lit celui-ci : lu à l'appel

    return [
        *found,
        *site_alerts(span, set(names), closed),
        *meeting_alerts(span, names, exclude=meeting.pk),
    ]


# Enregistrements -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Saved:
    meeting: Meeting
    alerts: list[str] = field(default_factory=list)


def _snapshot(meeting: Meeting, people) -> extensions.MeetingSnapshot:
    if meeting.is_offer:
        return extensions.MeetingSnapshot()
    people_ids = frozenset(person.pk for person in people)
    return extensions.MeetingSnapshot(
        meeting.span(), people_ids, meeting.place, title=meeting.title
    )


def _ids(people) -> str:
    return ",".join(str(pk) for pk in sorted(person.pk for person in people))


def describe(meeting: Meeting, people) -> str:
    """Valeur du journal : sorte, jours, moment et personnes par leurs identifiants."""
    span = meeting.span()
    when = span.label() if span else f"{meeting.start_date:%Y-%m-%d}"
    return f"{meeting.kind} « {meeting.title} » {when} people={_ids(people)}"


def _normalize(meeting: Meeting) -> None:
    """Une offre n'a qu'un jour, sans moment, heures ni personnes (D-525) : ce qui a été saisi
    pour ces champs n'est pas gardé ; un dernier jour vide prend le premier (FR-001)."""
    meeting.title = (meeting.title or "").strip()
    meeting.place = (meeting.place or "").strip()
    meeting.note = (meeting.note or "").strip()
    if meeting.kind == MeetingKind.OFFRE:
        meeting.end_date = meeting.start_date
        meeting.slot = ""
        meeting.start_time = meeting.end_time = None
    else:
        if meeting.end_date is None:
            meeting.end_date = meeting.start_date
        meeting.handed_at = meeting.handed_by = None
        if meeting.slot != AppointmentSlot.HEURE:
            meeting.start_time = meeting.end_time = None


def _chosen(meeting: Meeting, people, *, kept=frozenset()) -> list:
    """Personnes gardées : aucune pour une offre ; sinon au moins une, chacune proposée (FR-003,
    FR-018), ou déjà sur le rendez-vous (une personne désactivée reste sur ses rendez-vous)."""
    if meeting.kind == MeetingKind.OFFRE:
        return []
    ids = {getattr(person, "pk", person) for person in people}
    if not ids:
        raise ValidationError({"people": NO_PEOPLE})
    allowed = set(proposed_people(kept).filter(pk__in=ids).values_list("pk", flat=True))
    if ids - allowed:
        raise ValidationError({"people": NOT_PROPOSED})
    return list(_by_name().filter(pk__in=ids))


def _validate(meeting: Meeting) -> None:
    """Créneau d'abord, avec les messages de « Planifier » ; puis le reste du modèle."""
    if meeting.kind != MeetingKind.OFFRE:
        meeting.span().validate()
    meeting.full_clean(exclude=["created_by", "handed_by", "removed_by"])


@transaction.atomic
def create_meeting(*, actor, people, **values) -> Saved:
    """Note un rendez-vous (FR-001) ; journal, notifications et alertes (R5, R7, R11)."""
    check_office(actor)
    meeting = Meeting(created_by=actor, **values)
    _normalize(meeting)
    chosen = _chosen(meeting, people)
    _validate(meeting)
    meeting.save()
    meeting.people.set(chosen)
    record(
        "meeting.create",
        actor=actor,
        object_type="meeting",
        object_id=meeting.pk,
        new_value=describe(meeting, chosen),
    )
    extensions.meeting_changed(
        meeting, extensions.MeetingSnapshot(), _snapshot(meeting, chosen), actor
    )
    return Saved(meeting, alerts(meeting, chosen))


def _journal_value(value) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


@transaction.atomic
def update_meeting(meeting_id: int, *, actor, version: int, people, **values) -> Saved:
    """Modifie un rendez-vous non retiré (FR-014) ; version dépassée : refusé, rien n'est écrit
    (FR-015, R9). ``Meeting.DoesNotExist`` s'il est retiré ou inconnu."""
    check_office(actor)
    meeting = Meeting.objects.select_for_update().get(pk=meeting_id, removed_at__isnull=True)
    if meeting.version != version:
        raise ValidationError(STALE)
    before_people = list(_by_name().filter(meetings=meeting))
    before = _snapshot(meeting, before_people)
    old = {name: getattr(meeting, name) for name in FIELDS}
    handed = (meeting.handed_at, meeting.handed_by_id)
    for name, value in values.items():
        if name not in FIELDS:
            raise TypeError(name)
        setattr(meeting, name, value)
    _normalize(meeting)
    chosen = _chosen(meeting, people, kept={person.pk for person in before_people})
    _validate(meeting)
    changed = [name for name in FIELDS if getattr(meeting, name) != old[name]]
    people_changed = {person.pk for person in chosen} != {person.pk for person in before_people}
    if not changed and not people_changed:
        return Saved(meeting, [])
    meeting.version += 1
    meeting.save()
    if people_changed:
        meeting.people.set(chosen)
    for name in changed:
        record(
            "meeting.update",
            actor=actor,
            object_type="meeting",
            object_id=meeting.pk,
            field=name,
            old_value=_journal_value(old[name]),
            new_value=_journal_value(getattr(meeting, name)),
        )
    if people_changed:
        record(
            "meeting.update",
            actor=actor,
            object_type="meeting",
            object_id=meeting.pk,
            field="people",
            old_value=_ids(before_people),
            new_value=_ids(chosen),
        )
    if handed != (meeting.handed_at, meeting.handed_by_id):
        # Une offre devenue un rendez-vous perd « Rendue » (contrainte du modèle).
        record("meeting.unhand", actor=actor, object_type="meeting", object_id=meeting.pk)
    extensions.meeting_changed(meeting, before, _snapshot(meeting, chosen), actor)
    return Saved(meeting, alerts(meeting, chosen))


@transaction.atomic
def remove_meeting(meeting_id: int, *, actor, version: int | None = None) -> Meeting:
    """Retire un rendez-vous (FR-014) : il quitte toutes les vues et reste au journal ; ses
    personnes sont prévenues s'il est à venir. ``Meeting.DoesNotExist`` s'il l'était déjà.
    ``version`` : celle de la page de confirmation ; changé depuis, rien n'est retiré (FR-015, R9).
    Une page ouverte avant la mise à jour n'en a pas (D-071)."""
    check_office(actor)
    meeting = Meeting.objects.select_for_update().get(pk=meeting_id, removed_at__isnull=True)
    if version is not None and meeting.version != version:
        raise ValidationError(STALE)
    people = list(_by_name().filter(meetings=meeting))
    before = _snapshot(meeting, people)
    meeting.removed_at = timezone.now()
    meeting.removed_by = actor
    meeting.version += 1
    meeting.save(update_fields=["removed_at", "removed_by", "version", "updated_at"])
    record(
        "meeting.remove",
        actor=actor,
        object_type="meeting",
        object_id=meeting.pk,
        old_value=describe(meeting, people),
    )
    extensions.meeting_changed(meeting, before, extensions.MeetingSnapshot(), actor)
    return meeting


@transaction.atomic
def set_handed(meeting_id: int, *, actor, handed: bool, version: int) -> Meeting:
    """« Rendue » ou « Pas encore rendue » pour une offre (FR-013) ; la fiche garde la date et
    l'auteur. ``Meeting.DoesNotExist`` si ce n'est pas une offre en vigueur."""
    check_office(actor)
    meeting = Meeting.objects.select_for_update().get(
        pk=meeting_id, removed_at__isnull=True, kind=MeetingKind.OFFRE
    )
    if meeting.is_handed == handed:
        return meeting  # second appui sur le même bouton : déjà fait, aucun « modifié entre-temps »
    if meeting.version != version:
        raise ValidationError(STALE)
    meeting.handed_at = timezone.now() if handed else None
    meeting.handed_by = actor if handed else None
    meeting.version += 1
    meeting.save(update_fields=["handed_at", "handed_by", "version", "updated_at"])
    record(
        "meeting.hand" if handed else "meeting.unhand",
        actor=actor,
        object_type="meeting",
        object_id=meeting.pk,
    )
    return meeting
