"""Ce que le bureau lit d'un entretien : état, rythme, prochaine échéance, journal (FR-014,
FR-015).

Une liste lit les échéances servies de tous ses entretiens en une fois, et leurs échecs notés
en une autre (revue technique R14) : le nombre de lectures ne dépend pas du nombre de rangées.

États montrés (data-model.md, « État affiché ») ::

    arrêté ───────────────────────────────▶ « Arrêté »
    suspendu ─────────────────────────────▶ « Suspendu »
    actif ─┬─ plus d'échéance ────────────▶ « Terminé »
           ├─ demande pas créée : échec noté,
           │  ou jour de création passé ──▶ « Demande en retard »
           └─ sinon ──────────────────────▶ « Actif »
"""

from dataclasses import dataclass
from datetime import date

from apps.core.models import AuditEntry

from . import schedule, services
from .models import MaintenanceRule, State


@dataclass(frozen=True)
class Status:
    tone: str  # couleur de la pastille (.status--ok, --warn, --off, --late)
    label: str


ACTIVE = Status("ok", "Actif")
SUSPENDED = Status("warn", "Suspendu")
STOPPED = Status("off", "Arrêté")
FINISHED = Status("off", "Terminé")
LATE = Status("late", "Demande en retard")

# Journal de l'entretien, en français simple (FR-015) ; les éléments modifiés ont leur nom.
ACTIONS = {
    "maintenance.create": "Entretien enregistré",
    "maintenance.update": "Modifié",
    "maintenance.suspend": "Suspendu",
    "maintenance.resume": "Repris",
    "maintenance.stop": "Arrêté",
    "maintenance.failed": "Demande non créée",
}


@dataclass(frozen=True)
class Row:
    rule: MaintenanceRule
    rhythm: str  # « Tous les 6 mois »
    next: schedule.Next | None  # prochaine échéance sans demande, si l'entretien est actif
    status: Status
    request_day: str = ""  # « demande prévue le 01.08.2027 » (V-B3, D-432)


def request_day(created: date, today: date) -> str:
    """Jour où la demande arrive dans « À planifier », avec les mots de la fiche : un jour déjà
    venu n'est jamais écrit comme une date à venir (le prochain passage du serveur la crée)."""
    if created <= today:
        return "demande au plus tard demain matin"
    return f"demande prévue le {created:%d.%m.%Y}"


def failed_dues(rules) -> dict[int, set[date]]:
    """Échéances dont la demande n'a pas pu être créée, notées par le passage (FR-018)."""
    found: dict[int, set[date]] = {rule.pk: set() for rule in rules}
    if not found:
        return found
    noted = AuditEntry.objects.filter(
        action="maintenance.failed",
        object_type=services.OBJECT_TYPE,
        object_id__in=[str(pk) for pk in found],
    ).values_list("object_id", "new_value")
    for object_id, value in noted:
        try:
            found[int(object_id)].add(date.fromisoformat(value))
        except KeyError, ValueError:
            continue
    return found


def status(rule, next_: schedule.Next | None, failed: set[date], today: date) -> Status:
    if rule.state == State.STOPPED:
        return STOPPED
    if rule.state == State.SUSPENDED:
        return SUSPENDED
    if next_ is None:
        return FINISHED
    # Le passage de 7 h crée la demande le jour même : un jour de retard ne se voit qu'au
    # lendemain (FR-014), un échec noté se voit tout de suite (FR-018). Un entretien enregistré,
    # repris ou changé de rythme aujourd'hui n'a encore pu être servi par aucun passage, même si
    # le jour de création de son échéance est passé : le prochain passage la crée (E2E du lot).
    if max(next_.created, rule.counts_from) < today or next_.due in failed:
        return LATE
    return ACTIVE


def _order(row: Row) -> tuple:
    """Par prochaine échéance (FR-014) ; sans échéance (suspendu, arrêté, terminé) : par objet."""
    due = row.next.due if row.next else date.max
    return (row.next is None, due, row.rule.subject.casefold(), row.rule.pk)


def rows(rules, *, today: date) -> list[Row]:
    rules = list(rules)
    served = services.served_by_rule(rules)
    failed = failed_dues(rules)
    found = []
    for rule in rules:
        next_ = None
        if rule.state == State.ACTIVE:
            steps = services.upcoming(rule, served[rule.pk], count=1)
            next_ = steps[0] if steps else None
        rhythm = schedule.describe(rule.every, rule.unit)
        day = request_day(next_.created, today) if next_ else ""
        found.append(Row(rule, rhythm, next_, status(rule, next_, failed[rule.pk], today), day))
    return sorted(found, key=_order)


def finished(rules, *, today: date) -> list[int]:
    """Parmi des entretiens actifs, ceux qui n'ont plus d'échéance avant leur fin (« Terminé ») ;
    seul un entretien qui a une date de fin est relu."""
    found = rows(rules.filter(ends_on__isnull=False), today=today)
    return [row.rule.pk for row in found if row.status == FINISHED]


def journal(rule, limit: int | None = None) -> list[dict]:
    """Entrées du journal de l'entretien, les plus récentes d'abord (FR-015) ; ``limit`` : les
    premières seulement (fiche, décision 9), ``None`` : toutes (« Voir tout »)."""
    entries = (
        AuditEntry.objects.filter(object_type=services.OBJECT_TYPE, object_id=str(rule.pk))
        .select_related("actor")
        .order_by("-at", "-pk")[:limit]
    )
    found = []
    for entry in entries:
        what = ACTIONS.get(entry.action, entry.action)
        detail = ""
        if entry.action == "maintenance.update":
            label = services.FIELD_LABELS.get(entry.field, entry.field)
            if entry.field == "description":
                detail = f"{label} {services.DESCRIPTION_CHANGED}"
            else:
                detail = f"{label} : {entry.old_value} → {entry.new_value}"
        elif entry.action == "maintenance.failed":
            try:
                detail = f"Échéance du {date.fromisoformat(entry.new_value):%d.%m.%Y}"
            except ValueError:
                detail = ""
        found.append({"at": entry.at, "actor": entry.actor, "what": what, "detail": detail})
    return found
