"""Passage quotidien des entretiens : la demande de chaque échéance, une seule fois, au bon jour
(research.md R2 à R4 ; revue technique R9 à R14 ; FR-005, FR-006, FR-017, FR-018).

    run(today)
      │ une lecture : entretiens actifs, puis leurs échéances servies depuis leur décompte
      │ en mémoire : échéances dues (jour de création arrivé, pas encore servies)
      ▼
    pour chaque entretien qui en a une ──────────────────────────────────────────────┐
      try ─ atomic : verrou de la ligne de l'entretien seule (of=self)              │
      │              relire l'entretien et ses échéances servies, recalculer        │
      │              l'occupant du jour ou le concierge, contact des demandes       │
      │              pour chaque échéance due (50 au plus) : create_intervention,   │
      │              journal « intervention.maintenance », échéance servie          │
      │              version + 1 (un écran ouvert avant le passage est périmé)      │
      except ─ la transaction est annulée : aucune demande, compteur intact         │
               atomic court : même verrou, « maintenance.failed » s'il manque       │
               journal du serveur : type de l'erreur, n° d'entretien, échéance      │
    ◀────────────────────────────────────────────────────────────────────────────────┘
      hors de toute transaction : notify.requests_created, notify.requests_failed

Un second passage, ou un passage simultané, attend le verrou puis voit l'échéance servie et ne
crée rien ; l'unicité ``(rule, due_date)`` en base reste le dernier rempart.
"""

import logging
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import F

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.interventions.models import Kind
from apps.interventions.services import create_intervention

from . import notify, schedule, services
from .models import MaintenanceRule, Occurrence, State

logger = logging.getLogger(__name__)

# Garde-fou : au plus 50 demandes par entretien et par passage ; le reste au passage suivant
# (seulement après une longue panne avec un rythme de quelques jours, research.md R2).
MAX_PER_RULE = 50


@dataclass
class Summary:
    """Résultat d'un passage : des nombres pour la ligne ``RESULT``, les objets pour les
    notifications (jamais affichés par la commande)."""

    created: list = field(default_factory=list)
    deferred: int = 0
    errors: int = 0
    failed: list = field(default_factory=list)
    # Essai (``--dry-run``) : (n° d'entretien, échéance, jour de création), rien d'enregistré.
    planned: list = field(default_factory=list)

    def line(self) -> str:
        created = len(self.planned) if self.planned else len(self.created)
        return f"RESULT maintenance created={created} deferred={self.deferred} errors={self.errors}"


def _create(rule, due: date, contact: services.SiteContact):
    """Une demande d'entretien, par le service de la V1 (R4), et son échéance servie (R3) ; le nom
    de l'auteur de l'entretien reste sur l'entretien, jamais sur la demande (R08-4, D-779)."""
    intervention = create_intervention(
        actor=rule.created_by,
        by_system=True,
        requester=rule.requester,
        location=rule.location,
        subject=rule.subject,
        description=rule.description,
        kind=Kind.ENTRETIEN,
        due_date=due,
        **contact.fields(),
    )
    # Journal de la demande : « Créée par l'entretien périodique », avec son échéance (D-253).
    record(
        "intervention.maintenance",
        object_type="intervention",
        object_id=intervention.pk,
        field="due_date",
        new_value=f"{due:%d.%m.%Y} (entretien n° {rule.pk})",
    )
    Occurrence.objects.create(rule=rule, due_date=due, intervention=intervention)
    return intervention


def _note_failure(pk, due: date, summary: Summary) -> None:
    """« maintenance.failed » une seule fois par échéance, sous le verrou de l'entretien : deux
    passages qui échouent ensemble ne le notent et ne le signalent qu'une fois (R11)."""
    try:
        with transaction.atomic():
            rule = services.locked_rule(pk)
            noted = AuditEntry.objects.filter(
                action="maintenance.failed",
                object_type=services.OBJECT_TYPE,
                object_id=str(pk),
                new_value=due.isoformat(),
            ).exists()
            if noted:
                return
            record(
                "maintenance.failed",
                object_type=services.OBJECT_TYPE,
                object_id=pk,
                field="due_date",
                new_value=due.isoformat(),
            )
    except Exception as error:  # base indisponible : la prochaine passe réessaie
        logger.error("entretien n° %s : échec non noté (%s)", pk, type(error).__name__)
        return
    summary.failed.append(rule)


def _serve(pk, first: date, today: date, summary: Summary) -> None:
    current = first
    try:
        with transaction.atomic():
            rule = services.locked_rule(pk)
            if rule.state != State.ACTIVE:
                return  # arrêté ou suspendu entre la recherche et le verrou (R9)
            dues = schedule.pending(
                schedule.Rhythm.of(rule), rule.counts_from, services.served_dates(rule), today
            )
            contact = services.site_contact(rule.location, today) if dues else None
            created = []
            for current in dues[:MAX_PER_RULE]:
                created.append(_create(rule, current, contact))
            if created:
                MaintenanceRule.objects.filter(pk=pk).update(version=F("version") + 1)
    except Exception as error:  # cet entretien seulement : les autres continuent
        # Le type seul : le message de PostgreSQL recopie la ligne refusée, objet compris (R12).
        logger.error(
            "entretien n° %s : échéance %s non servie (%s)", pk, current, type(error).__name__
        )
        summary.errors += 1
        _note_failure(pk, current, summary)
        return
    later = len(dues) - len(created)
    if later:
        logger.warning("entretien n° %s : %s échéances au passage suivant", pk, later)
    summary.created.extend(created)
    summary.deferred += later


def run(today: date, *, dry_run: bool = False) -> Summary:
    """Un passage pour le jour ``today`` (jour suisse) ; ``dry_run`` n'écrit rien."""
    summary = Summary()
    rules = list(MaintenanceRule.objects.filter(state=State.ACTIVE).order_by("pk"))
    served = services.served_by_rule(rules)
    for rule in rules:
        try:
            dues = schedule.pending(
                schedule.Rhythm.of(rule), rule.counts_from, served[rule.pk], today
            )
        except Exception as error:  # calcul impossible pour cet entretien : on le dit, on continue
            logger.error("entretien n° %s : calcul impossible (%s)", rule.pk, type(error).__name__)
            summary.errors += 1
            continue
        if not dues:
            continue
        if dry_run:
            rhythm = schedule.Rhythm.of(rule)
            for due in dues[:MAX_PER_RULE]:
                k = schedule.first_rank(rhythm, due)
                summary.planned.append((rule.pk, due, schedule.creation_day(rhythm, k)))
            summary.deferred += max(0, len(dues) - MAX_PER_RULE)
            continue
        _serve(rule.pk, dues[0], today, summary)
    if not dry_run:
        notify.requests_created(summary.created)
        notify.requests_failed(summary.failed)
    return summary
