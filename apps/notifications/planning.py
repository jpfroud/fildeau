"""Notifications des changements importants du planning (FR-010 à FR-013, D-214).

Auditeur inscrit dans ``interventions.extensions`` : appelé dans la transaction de chaque
enregistrement du planning, avec l'état avant et après (statut, rendez-vous, intervenants).

- Retiré → « Retiré de l'intervention n° … » ; affecté → « Nouvelle intervention n° … :
  <rendez-vous> », le jour sans l'année (relecture du Safari d'iPhone, R-106) ;
  pour ceux qui restent : annulée, rouverte (et déplacée), ou déplacée (nouveau rendez-vous).
  Un seul message par intervenant (FR-011), du type le plus fort ; rien pour les autres
  changements (FR-012) ni pour l'auteur (FR-009).
- Rouverte : revenue au planning (« Rouvrir »). « Réactiver » la remet « À planifier »,
  dans la journée de personne : rien ; planifiée de nouveau, chacun de ses intervenants reçoit
  « Nouvelle intervention », même s'il y était déjà (constat R27-4, D-623). La facturation
  (« Facturée », « Non facturable », « Remettre à facturer ») ne dit rien : l'intervenant voit
  toujours « Terminée » et jamais la facturation (D-031).
- Lieu changé d'une intervention planifiée ou en cours : « déplacée », avec le nouveau lieu
  (constat R27-2, même règle que D-600 ; D-622).
- Envoi ou prise d'une urgence (``cause``) : seuls les intervenants retirés sont prévenus,
  l'urgence a ses propres messages ; sinon, les urgences ouvertes que ce changement règle sont
  fermées (``urgent.close_for_planning``).
"""

from apps.interventions.extensions import ALREADY_DONE, URGENT
from apps.interventions.models import FIELD_OPEN, Status
from apps.interventions.services import PLANNABLE

from . import services, urgent
from .models import Kind


def _facts(appointment) -> str:
    return f" : {appointment.label(year=False)}" if appointment else " : date à fixer"


def _was(appointment) -> str:
    """Le rendez-vous que la personne connaissait, pour un retrait ou une annulation (D-625)."""
    return f" : {appointment.label(year=False)}" if appointment else ""


def changes(before, after, cause: str = "") -> dict[int, tuple[str, str]]:
    """Type et précisions de la notification de chaque intervenant concerné.

    Un travail déjà fait, noté après coup (spéc. 023, D-461), ne prévient personne.
    """
    if cause == ALREADY_DONE:
        return {}
    found: dict[int, tuple[str, str]] = dict.fromkeys(
        before.workers - after.workers, (Kind.REMOVED, _was(before.appointment))
    )
    if cause == URGENT:
        return found
    for pk in after.workers - before.workers:
        found[pk] = (Kind.ASSIGNED, _facts(after.appointment))
    moved = after.appointment != before.appointment
    if after.status == Status.ANNULEE and before.status != Status.ANNULEE:
        kept = (Kind.CANCELLED, _was(before.appointment))
    elif after.status == Status.A_PLANIFIER and before.status not in PLANNABLE:
        return found  # réactivée : dans la journée de personne (D-623)
    elif before.status == Status.A_PLANIFIER and after.status in FIELD_OPEN:
        kept = (Kind.ASSIGNED, _facts(after.appointment))  # de nouveau dans leur journée
    elif before.status not in PLANNABLE and after.status in PLANNABLE:
        detail = f" et déplacée{_facts(after.appointment)}" if moved else ""
        kept = (Kind.REOPENED, detail)
    elif moved:
        kept = (Kind.MOVED, _facts(after.appointment))
    elif after.place != before.place:
        kept = (Kind.MOVED, f" : nouveau lieu, {after.place}")
    else:
        return found
    for pk in before.workers & after.workers:
        found[pk] = kept
    return found


def on_planning_changed(intervention, before, after, actor, cause: str = "") -> None:
    if not cause:
        urgent.close_for_planning(intervention, before, after, actor)
    groups: dict[tuple[str, str], list[int]] = {}
    for pk, kind in changes(before, after, cause).items():
        groups.setdefault(kind, []).append(pk)
    for (kind, facts), people in sorted(groups.items()):
        services.notify(people, kind, actor=actor, intervention=intervention, facts=facts)
