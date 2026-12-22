"""Messages des équipes des étapes de chantier (spec 024, FR-015 à FR-020, D-095, D-495 ;
research.md R9 à R11).

Inscrit au démarrage auprès de ``apps/worksites/notify.py``, la seule porte des chantiers pour
ces messages (tests/test_boundaries.py, WORKSITE_DOORS). Appelé après la validation de
l'enregistrement, avec un changement par personne et par chantier : un ``notify`` par personne
(jamais l'auteur). Vers l'appareil, le type et le numéro seulement ; à la cloche, les étapes
composées par ``worksites`` (rang, libellé, dates, moment), ou leur nombre quand elles ne
tiennent pas dans la place de la cloche (revue technique, RV6) ; le nom et la rue du chantier,
gardés à part, s'y lisent aussi (D-625, qui remplace D-495 dans la cloche).
"""

import logging

from apps.worksites import notify as crews

from . import push, services
from .models import KINDS, MAX_TEXT, Kind

logger = logging.getLogger(__name__)


def bell_facts(kind: Kind, number: str, facts: str, short: str) -> str:
    """Les étapes si la cloche les tient en entier, sinon leur nombre (RV6)."""
    if len(KINDS[kind].bell.format(number=number, facts=facts)) <= MAX_TEXT:
        return facts
    return short


def on_crew_changes(changes, actor) -> None:
    """Un message par personne ; une erreur pour l'une est journalisée (son type seulement) sans
    priver les suivantes du leur. Les envois vers les appareils partent ensemble, en un seul fil
    (revue de sécurité, M3 et M4)."""
    with push.deferred() as held:
        for change in changes:
            try:
                kind = Kind(change.kind)
                facts = bell_facts(kind, change.worksite.number, change.facts, change.short)
                services.notify(
                    [change.person_id], kind, actor=actor, worksite=change.worksite, facts=facts
                )
            except Exception as error:  # l'enregistrement est validé : les suivants passent
                logger.error("message d'équipe non créé (%s)", type(error).__name__)
    if held:
        push.start(held)


def register() -> None:
    crews.register(on_crew_changes)
