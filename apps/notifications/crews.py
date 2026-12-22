"""Messages des équipes des étapes de chantier (spec 024, FR-015 à FR-020, D-095, D-495 ;
research.md R9 à R11).

Inscrit au démarrage auprès de ``apps/worksites/notify.py``, la seule porte des chantiers pour
ces messages (tests/test_boundaries.py, WORKSITE_DOORS). Appelé après la validation de
l'enregistrement, avec un changement par personne et par chantier : un ``notify`` par personne
(jamais l'auteur). Vers l'appareil, le type et le numéro seulement ; à la cloche, les étapes
composées par ``worksites`` (rang, libellé, dates, moment), ou leur nombre quand elles ne
tiennent pas dans la place de la cloche (revue technique, RV6).
"""

from apps.worksites import notify as crews

from . import services
from .models import KINDS, MAX_TEXT, Kind


def bell_facts(kind: Kind, number: str, facts: str, short: str) -> str:
    """Les étapes si la cloche les tient en entier, sinon leur nombre (RV6)."""
    if len(KINDS[kind].bell.format(number=number, facts=facts)) <= MAX_TEXT:
        return facts
    return short


def on_crew_changes(changes, actor) -> None:
    for change in changes:
        kind = Kind(change.kind)
        facts = bell_facts(kind, change.worksite.number, change.facts, change.short)
        services.notify(
            [change.person_id], kind, actor=actor, worksite=change.worksite, facts=facts
        )


def register() -> None:
    crews.register(on_crew_changes)
