"""Écriture du journal (AuditEntry).

À appeler dans la transaction de la modification : les requêtes sont atomiques
(ATOMIC_REQUESTS), une commande doit ouvrir sa propre transaction.
"""

from .models import AuditEntry


def record(
    action: str,
    *,
    actor=None,
    object_type: str = "",
    object_id: object = "",
    field: str = "",
    old_value: object = "",
    new_value: object = "",
) -> AuditEntry:
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    return AuditEntry.objects.create(
        action=action,
        actor=actor,
        object_type=object_type,
        object_id="" if object_id is None else str(object_id),
        field=field,
        old_value="" if old_value is None else str(old_value),
        new_value="" if new_value is None else str(new_value),
    )
