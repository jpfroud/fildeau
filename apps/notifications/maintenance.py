"""Entretiens périodiques (spécification 014, D-254) : le bureau est prévenu à chaque passage.

Inscrit au démarrage auprès de ``apps/maintenance/notify.py``, la seule porte des entretiens pour
les notifications (tests/test_boundaries.py). Une notification par passage et par type, pour
chaque compte actif du bureau et de la Direction, l'auteur de l'entretien compris (personne
n'est l'auteur du geste : ``actor=None``) ; jamais un technicien. Vers l'appareil, le libellé
seulement : ni objet, ni lieu (FR-007, FR-018).
"""

from apps.maintenance import notify as maintenance

from . import services
from .models import Kind


def due_text(interventions) -> str:
    """« Entretien à planifier avant le 10.01.2027 », « 3 entretiens à planifier, le premier avant
    le 10.01.2027 » : la cloche écrit déjà l'objet d'une seule demande en titre (R08-5, D-779)."""
    first = min(intervention.due_date for intervention in interventions)
    if len(interventions) == 1:
        return f"Entretien à planifier avant le {first:%d.%m.%Y}"
    return f"{len(interventions)} entretiens à planifier, le premier avant le {first:%d.%m.%Y}"


def failed_text(rules) -> str:
    """« Entretien non créé : Détartrage du chauffe-eau », « 2 entretiens non créés »."""
    if len(rules) == 1:
        return f"Entretien non créé : {rules[0].subject}"
    return f"{len(rules)} entretiens non créés"


def on_requests_created(interventions) -> None:
    services.notify(
        services.office_accounts(),
        Kind.MAINTENANCE_DUE,
        actor=None,
        # Une seule demande : la notification la porte, la cloche ouvre sa fiche.
        intervention=interventions[0] if len(interventions) == 1 else None,
        facts=due_text(interventions),
    )


def on_requests_failed(rules) -> None:
    services.notify(
        services.office_accounts(),
        Kind.MAINTENANCE_FAILED,
        actor=None,
        facts=failed_text(rules),
    )


def register() -> None:
    maintenance.register("requests_created", on_requests_created)
    maintenance.register("requests_failed", on_requests_failed)
