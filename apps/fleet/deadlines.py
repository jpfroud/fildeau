"""Échéances des véhicules (lot F12, spec 019, FR-015, FR-020 à FR-022, data-model.md).

Porte unique des notifications vers ``fleet`` (``FLEET_DOORS``, tests/test_boundaries.py) :
l'état des échéances d'un véhicule et les alertes dues. Pour chaque échéance saisie (service,
expertise) : « dépassée » dès le lendemain de sa date, « proche » à 30 jours ou moins (le jour
même compris), sinon « à jour ». L'état du véhicule est celui de la date la plus proche, qui est
aussi la plus grave ; aucune date : « Aucune échéance saisie ».

Alertes (revue D4, research.md R8) : ``claim_due`` réserve les alertes dues, une ligne
``DeadlineNotice`` par seuil et par date, et note l'heure du contrôle ; ``fleet`` seule écrit ses
tables, les notifications envoient seulement ce qui a été réservé.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.interventions.planning import working_day

from .models import Deadline, DeadlineNotice, FleetSettings, Stage, Vehicle

SOON_DAYS = 30
UP_TO_DATE = "À jour"
NO_DEADLINE = "Aucune échéance saisie"
# Teintes des pastilles d'état (core/site.css) : jamais seules, le libellé est écrit à côté.
TONES = {Stage.OVERDUE: "late", Stage.SOON: "warn", "ok": "ok", "none": "off"}


@dataclass(frozen=True)
class DeadlineState:
    """État des échéances d'un véhicule : en mots, avec la date la plus proche."""

    stage: str  # Stage.OVERDUE, Stage.SOON, « ok » ou « none »
    label: str  # « Échéance dépassée », « Échéance proche », « À jour », « Aucune échéance saisie »
    due: date | None  # la date la plus proche des deux
    deadlines: tuple[str, ...]  # échéances à cette date (Deadline), service d'abord
    # Chaque échéance saisie, la plus proche d'abord (D-866) : « Service », date.
    dates: tuple[tuple[str, date], ...] = ()

    @property
    def tone(self) -> str:
        return TONES[self.stage]

    @property
    def what(self) -> str:
        """« Service », « Expertise » ou « Service et expertise »."""
        names = [Deadline(deadline).label for deadline in self.deadlines]
        return " et ".join(names).capitalize()


def stage_of(due: date, today: date) -> str:
    """Seuil d'une échéance : dépassée dès le lendemain, proche à 30 jours ou moins."""
    if due < today:
        return Stage.OVERDUE
    if (due - today).days <= SOON_DAYS:
        return Stage.SOON
    return "ok"


def state(vehicle: Vehicle, today: date) -> DeadlineState:
    """État des échéances d'un véhicule (FR-015)."""
    dates = {
        Deadline.SERVICE: vehicle.service_due,
        Deadline.INSPECTION: vehicle.inspection_due,
    }
    entered = {deadline: due for deadline, due in dates.items() if due is not None}
    if not entered:
        return DeadlineState("none", NO_DEADLINE, None, ())
    nearest = min(entered.values())
    deadlines = tuple(deadline for deadline, due in entered.items() if due == nearest)
    stage = stage_of(nearest, today)
    label = Stage(stage).label if stage in Stage.values else UP_TO_DATE
    ordered = sorted(entered.items(), key=lambda item: item[1])  # service d'abord à la même date
    listed = tuple((Deadline(deadline).label.capitalize(), due) for deadline, due in ordered)
    return DeadlineState(stage, label, nearest, deadlines, listed)


# Alertes dues (FR-020, FR-021, revue D4) ------------------------------------------------------

# Heure du contrôle notée au plus une fois par heure : une écriture par heure, pas par minute.
NOTE_EVERY = timedelta(hours=1)
# Avertissement de la Direction (research.md R8) : dernier contrôle réussi trop ancien, un jour
# ouvré dès 8 h (la passe contrôle dès 7 h les jours ouvrés : ni la nuit, ni un jour fermé, ni
# une fermeture de l'entreprise ne font une fausse alerte).
LATE_AFTER = timedelta(hours=26)
WARN_FROM = time(8)


@dataclass(frozen=True)
class DueNotice:
    """Une alerte due (data-model.md ``DeadlineNotice.vehicle``, ``DeadlineNotice.deadline``,
    ``DeadlineNotice.due``, ``DeadlineNotice.stage``) et le texte de la cloche."""

    vehicle_id: int
    deadline: str  # Deadline : « service » ou « inspection »
    due: date
    stage: str  # Stage : « soon » ou « overdue »
    facts: str  # « Échéance proche : Fourgon 1 (GE 123456), expertise le 15.01.2027 »

    @property
    def overdue(self) -> bool:
        return self.stage == Stage.OVERDUE


def _facts(vehicle: Vehicle, deadline: str, due: date, stage: str) -> str:
    """Texte de la cloche (FR-022) : seuil, nom, plaque, échéance et date ; rien d'autre."""
    return (
        f"{Stage(stage).label} : {vehicle.name} ({vehicle.plate}), "
        f"{Deadline(deadline).label} le {due:%d.%m.%Y}"
    )


def pending(today: date) -> list[DueNotice]:
    """Alertes dues : pour chaque véhicule du parc, chaque échéance saisie à 30 jours ou moins
    (« proche ») ou dépassée (« dépassée », seule quand la date est déjà passée), sans alerte de
    ce seuil pour cette date (FR-020) ; une date reportée en appelle d'autres (FR-021), un
    véhicule retiré aucune. Deux lectures, quel que soit le nombre de véhicules."""
    horizon = today + timedelta(days=SOON_DAYS)
    vehicles = list(
        Vehicle.objects.in_fleet()
        .filter(Q(service_due__lte=horizon) | Q(inspection_due__lte=horizon))
        .order_by("name", "plate", "pk")
        .only("pk", "name", "plate", "service_due", "inspection_due")
    )
    if not vehicles:
        return []
    sent = set(
        DeadlineNotice.objects.filter(
            vehicle_id__in=[vehicle.pk for vehicle in vehicles]
        ).values_list("vehicle_id", "deadline", "due", "stage")
    )
    found: list[DueNotice] = []
    for vehicle in vehicles:
        for deadline, due in (
            (Deadline.SERVICE.value, vehicle.service_due),
            (Deadline.INSPECTION.value, vehicle.inspection_due),
        ):
            if due is None:
                continue
            stage = str(stage_of(due, today))
            if stage == "ok" or (vehicle.pk, deadline, due, stage) in sent:
                continue
            found.append(
                DueNotice(vehicle.pk, deadline, due, stage, _facts(vehicle, deadline, due, stage))
            )
    return found


def claim_due(today: date, now: datetime | None = None) -> list[DueNotice]:
    """Réserve les alertes dues (revue D4) : chaque ligne ``DeadlineNotice`` dans son point de
    sauvegarde ; la contrainte d'unicité départage deux passes simultanées (une violation veut
    dire « déjà réservée » : l'alerte n'est pas rendue). Rend les alertes réservées ici et note
    l'heure du contrôle réussi. À appeler dans une transaction."""
    claimed: list[DueNotice] = []
    for notice in pending(today):
        try:
            with transaction.atomic():
                DeadlineNotice.objects.create(
                    vehicle_id=notice.vehicle_id,
                    deadline=notice.deadline,
                    due=notice.due,
                    stage=notice.stage,
                )
        except IntegrityError:
            continue
        claimed.append(notice)
    _note_check(now or timezone.now())
    return claimed


def _note_check(now: datetime) -> None:
    """``FleetSettings.deadlines_checked_at``, écrite au plus une fois par heure ; la ligne du
    réglage est créée au premier contrôle si la Direction n'a encore rien réglé."""
    rows = FleetSettings.objects.filter(pk=1)
    if rows.exclude(deadlines_checked_at__gt=now - NOTE_EVERY).update(deadlines_checked_at=now):
        return
    if rows.exists():
        return
    try:
        with transaction.atomic():
            FleetSettings.objects.create(pk=1, deadlines_checked_at=now)
    except IntegrityError:
        pass  # créée au même moment par une autre passe


def check_is_late(now: datetime) -> bool:
    """Avertissement de la page des véhicules pour la Direction (research.md R8) : le dernier
    contrôle réussi des échéances a plus de 26 heures, un jour ouvré dès 8 h. Une lecture quand
    le contrôle est à jour."""
    checked = (
        FleetSettings.objects.filter(pk=1).values_list("deadlines_checked_at", flat=True).first()
    )
    if checked is not None and now - checked <= LATE_AFTER:
        return False
    local = timezone.localtime(now)
    return local.time() >= WARN_FROM and working_day(local.date())
