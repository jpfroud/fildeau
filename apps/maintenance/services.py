"""Règles des entretiens périodiques (spécification 014) : enregistrer, modifier, suspendre,
reprendre, arrêter (US1, US3), et le verrou commun avec le passage quotidien (research.md R3,
revue technique R1).

Chaque geste prend le verrou de la ligne de l'entretien (``locked_rule``) et vérifie sa version :
un formulaire ou un bouton périmés sont refusés sans rien écraser (comme FR-047 de la V1). Le
passage quotidien prend le même verrou : l'un passe avant l'autre, jamais un mélange.
"""

from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.directory.models import Location, Person
from apps.directory.services import current_occupancy
from apps.interventions.models import ContactRole
from apps.interventions.text import squeeze

from . import schedule
from .models import MaintenanceRule, State

OBJECT_TYPE = "maintenance_rule"
STALE = (
    "Cet entretien a été modifié par quelqu'un d'autre pendant que vous le corrigiez. Rien "
    "n'est enregistré : voici la version à jour."
)
STOPPED = "Cet entretien est arrêté : il ne se modifie plus."

# Éléments journalisés un par un à chaque modification (data-model.md, journal de l'entretien).
FIELD_LABELS = {
    "location": "Lieu",
    "requester": "Demandeur",
    "subject": "Objet",
    "description": "Description",
    "rhythm": "Rythme",
    "next_due": "Prochaine échéance",
    "ends_on": "Fin",
    "lead_days": "Délai",
    "usual_workers": "Intervenants habituels",
}
# La description est longue et peut contenir des codes : le journal dit qu'elle a changé, sans
# recopier le texte.
DESCRIPTION_CHANGED = "modifiée"


class StaleRuleError(ValidationError):
    """L'entretien a changé depuis l'ouverture de l'écran."""


class StoppedRuleError(ValidationError):
    """Un entretien arrêté ne se modifie plus (FR-010)."""


def locked_rule(pk) -> MaintenanceRule:
    """La ligne de l'entretien, verrouillée seule : ni lieu, ni demandeur, ni compte (revue
    technique R9). À appeler dans une transaction ; tout ce qui décide se relit sur elle."""
    return MaintenanceRule.objects.select_for_update(of=("self",)).get(pk=pk)


def served_dates(rule, since: date | None = None) -> set[date]:
    """Échéances déjà servies depuis le jour du décompte (R2), ou depuis ``since``."""
    served = rule.occurrences.filter(due_date__gte=since or rule.counts_from)
    return set(served.values_list("due_date", flat=True))


def served_by_rule(rules) -> dict[int, set[date]]:
    """Mêmes échéances pour plusieurs entretiens, en une lecture (liste, passage quotidien)."""
    from .models import Occurrence

    rules = list(rules)
    found: dict[int, set[date]] = {rule.pk: set() for rule in rules}
    if not rules:
        return found
    since = min(rule.counts_from for rule in rules)
    counts_from = {rule.pk: rule.counts_from for rule in rules}
    rows = Occurrence.objects.filter(rule__in=rules, due_date__gte=since).values_list(
        "rule_id", "due_date"
    )
    for rule_id, due in rows:
        if due >= counts_from[rule_id]:
            found[rule_id].add(due)
    return found


def upcoming(rule, served: set[date] | None = None, count: int = schedule.UPCOMING):
    """Prochaines échéances sans demande, avec leur jour de création (fiche, liste)."""
    served = served_dates(rule) if served is None else served
    return schedule.upcoming(schedule.Rhythm.of(rule), rule.counts_from, served, count)


def next_due(rule, served: set[date] | None = None) -> date | None:
    """Prochaine échéance sans demande ; ``None`` : l'entretien est terminé."""
    found = upcoming(rule, served, count=1)
    return found[0].due if found else None


def last_served(rule) -> date | None:
    """Dernière échéance servie, d'avant un changement de rythme comprise ; ``None`` : aucune."""
    dues = rule.occurrences.order_by("-due_date").values_list("due_date", flat=True)
    return dues.first()


def restart(rule, *, every: int, unit: str, today: date) -> schedule.Restart | None:
    """Prochaine échéance si le rythme devient celui-ci (R08-2, D-776) ; ``None`` : rythme
    inchangé, ou aucune échéance encore servie (la première prévue reste la première)."""
    last = None if (every, unit) == (rule.every, rule.unit) else last_served(rule)
    if last is None:
        return None
    return schedule.restart(schedule.Rhythm.of(rule), every, unit, last, today)


@dataclass(frozen=True)
class SiteContact:
    """Qui appeler sur place (R08-8, D-779) ; ``person`` vide : personne n'est noté."""

    role: str
    person: Person | None

    def fields(self) -> dict:
        """Ce que la demande en garde."""
        if self.person is None:
            return {}
        return {"onsite_contact": self.person, "onsite_contact_role": self.role}


def site_contact(location: Location, day: date | None = None) -> SiteContact:
    """L'occupant du jour d'un logement ; dans une partie commune, le concierge de l'immeuble."""
    if not location.is_logement:
        return SiteContact(ContactRole.CONCIERGE, location.building.concierge)
    occupancy = current_occupancy(location, day)
    return SiteContact(ContactRole.OCCUPANT, occupancy.person if occupancy else None)


def _check(rule, version: int) -> None:
    if rule.state == State.STOPPED:
        raise StoppedRuleError(STOPPED)
    if rule.version != version:
        raise StaleRuleError(STALE)


def _journal(action: str, rule, *, actor, field: str = "", old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=rule.pk,
        field=field,
        old_value=old,
        new_value=new,
    )


@transaction.atomic
def create_rule(
    *,
    actor,
    location,
    requester,
    subject: str,
    description: str,
    every: int,
    unit: str,
    next_due: date,
    ends_on: date | None,
    lead_days: int,
    usual_workers=(),
    today: date | None = None,
) -> MaintenanceRule:
    """Nouvel entretien actif : la série part de la prochaine échéance, le décompte
    d'aujourd'hui."""
    rule = MaintenanceRule.objects.create(
        location=location,
        requester=requester,
        subject=squeeze(subject),
        description=description.strip(),
        every=every,
        unit=unit,
        first_due=next_due,
        ends_on=ends_on,
        lead_days=lead_days,
        counts_from=today or timezone.localdate(),
        created_by=actor,
    )
    rule.usual_workers.set(usual_workers)
    _journal("maintenance.create", rule, actor=actor)
    return rule


def _date(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else "aucune"


def _workers(users) -> str:
    return ", ".join(sorted(user.display_name for user in users)) or "aucun"


def _shown(rule, next_due_: date | None, workers) -> dict[str, str]:
    """Ce que le journal montre de chaque élément, avant et après."""
    return {
        "location": str(rule.location),
        "requester": rule.requester.name,
        "subject": rule.subject,
        "description": rule.description,
        "rhythm": schedule.describe(rule.every, rule.unit),
        "next_due": _date(next_due_),
        "ends_on": _date(rule.ends_on),
        "lead_days": f"{rule.lead_days} jour{'s' if rule.lead_days > 1 else ''}",
        "usual_workers": _workers(workers),
    }


@transaction.atomic
def update_rule(
    pk,
    *,
    actor,
    version: int,
    location,
    requester,
    subject: str,
    description: str,
    every: int,
    unit: str,
    next_due: date | None,
    ends_on: date | None,
    lead_days: int,
    usual_workers=(),
    today: date | None = None,
) -> list[str]:
    """Modification journalisée élément par élément ; jamais d'écrasement (data-model.md).

    Rythme ou prochaine échéance changés : la nouvelle échéance devient le départ de la série
    et le décompte part d'aujourd'hui (pas de rattrapage). Sinon la série ne bouge pas :
    réenregistrer une échéance déjà ramenée au dernier jour du mois la ferait glisser (R1)."""
    rule = locked_rule(pk)
    _check(rule, version)
    current_next = schedule.next_due(schedule.Rhythm.of(rule), rule.counts_from, served_dates(rule))
    workers = list(usual_workers)
    before = _shown(rule, current_next, rule.usual_workers.all())
    if (every, unit) != (rule.every, rule.unit) or next_due != current_next:
        rule.first_due = next_due
        rule.counts_from = today or timezone.localdate()
        shown_next = next_due
    else:
        shown_next = current_next
    rule.location, rule.requester = location, requester
    rule.subject, rule.description = squeeze(subject), description.strip()
    rule.every, rule.unit, rule.ends_on, rule.lead_days = every, unit, ends_on, lead_days
    after = _shown(rule, shown_next, workers)
    changed = [name for name in FIELD_LABELS if before[name] != after[name]]
    if not changed:
        return []
    rule.version += 1
    rule.save()
    rule.usual_workers.set(workers)
    for name in changed:
        if name == "description":
            _journal("maintenance.update", rule, actor=actor, field=name, new=DESCRIPTION_CHANGED)
        else:
            _journal(
                "maintenance.update",
                rule,
                actor=actor,
                field=name,
                old=before[name],
                new=after[name],
            )
    return changed


def _set_state(pk, *, actor, version: int, target: str, action: str, today=None):
    """Suspendre, reprendre ou arrêter : un double clic ne fait rien de plus ; un entretien
    arrêté ou une page périmée sont refusés sans rien changer."""
    rule = locked_rule(pk)
    if rule.state == target:
        return rule
    _check(rule, version)
    rule.state = target
    fields = ["state", "version", "updated_at"]
    if target == State.ACTIVE:
        # Reprise : seules les échéances à partir d'aujourd'hui comptent (D-252).
        rule.counts_from = today or timezone.localdate()
        fields.append("counts_from")
    rule.version += 1
    rule.save(update_fields=fields)
    _journal(action, rule, actor=actor)
    return rule


@transaction.atomic
def suspend(pk, *, actor, version: int) -> MaintenanceRule:
    return _set_state(
        pk,
        actor=actor,
        version=version,
        target=State.SUSPENDED,
        action="maintenance.suspend",
    )


@transaction.atomic
def resume(pk, *, actor, version: int, today: date | None = None) -> MaintenanceRule:
    return _set_state(
        pk,
        actor=actor,
        version=version,
        target=State.ACTIVE,
        action="maintenance.resume",
        today=today,
    )


@transaction.atomic
def stop(pk, *, actor, version: int) -> MaintenanceRule:
    """Arrêt définitif (FR-010) : plus aucune demande, plus aucune modification."""
    return _set_state(
        pk,
        actor=actor,
        version=version,
        target=State.STOPPED,
        action="maintenance.stop",
    )
