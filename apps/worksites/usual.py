"""Étapes habituelles de « Nouveau chantier » (lot L5, rang 10, D-485).

Le bureau (Direction et Bureau) les règle dans Paramètres, une par ligne, 10 au plus ; tant
qu'il ne les a jamais enregistrées, la liste du client est proposée. Elles ne servent qu'à
préremplir « Nouveau chantier » : changer la liste ne touche aucune étape déjà créée.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.seen import reopen

from .models import MAX_LABEL, UsualSteps

DEFAULTS = ("Dépose", "Colonnes et dérivations", "Appareillage")
MAX_STEPS = 10
TOO_MANY = f"{MAX_STEPS} étapes au plus : retirez-en avant d'en ajouter."
SEPARATOR = " · "
RACED = reopen("La liste vient d'être enregistrée par quelqu'un d'autre.")


def split(text: str) -> list[str]:
    """Une étape par ligne, espaces resserrés, lignes vides ignorées."""
    return [line for line in (" ".join(raw.split()) for raw in (text or "").splitlines()) if line]


def clean(text: str) -> list[str]:
    """Liste admise, ou ValidationError en français simple (ligne trop longue, trop d'étapes)."""
    found = split(text)
    errors = [
        f"La ligne {number} dépasse {MAX_LABEL} caractères."
        for number, line in enumerate(found, start=1)
        if len(line) > MAX_LABEL
    ]
    if len(found) > MAX_STEPS:
        errors.append(TOO_MANY)
    if errors:
        raise ValidationError(errors)
    return found


def labels(*, lock: bool = False) -> list[str]:
    """Étapes proposées, dans l'ordre choisi ; la liste du client tant qu'aucune n'est réglée.
    ``lock`` : lue pour être corrigée, elle ne change plus jusqu'à la fin de la requête (D-661)."""
    rows = UsualSteps.objects.filter(pk=1)
    row = (rows.select_for_update() if lock else rows).first()
    return split(row.labels) if row else list(DEFAULTS)


@transaction.atomic
def save(text: str, *, actor) -> bool:
    """Enregistre la liste ; faux si elle ne change pas. Au journal, l'ancienne et la nouvelle."""
    wanted = clean(text)
    row = UsualSteps.objects.select_for_update().filter(pk=1).first()
    before = split(row.labels) if row else list(DEFAULTS)
    if before == wanted:
        return False
    value = "\n".join(wanted)
    if row is None:
        # Premier enregistrement : aucune ligne à verrouiller. Si quelqu'un d'autre l'a fait au
        # même instant, son enregistrement reste et la page le dit (revue GStack du lot L5).
        try:
            with transaction.atomic():
                UsualSteps.objects.create(pk=1, labels=value, updated_by=actor)
        except IntegrityError:
            raise ValidationError(RACED) from None
    else:
        row.labels, row.updated_at, row.updated_by = value, timezone.now(), actor
        row.save(update_fields=["labels", "updated_at", "updated_by"])
    record(
        "usual_steps.update",
        actor=actor,
        object_type="usual_steps",
        object_id=1,
        field="labels",
        old_value=SEPARATOR.join(before),
        new_value=SEPARATOR.join(wanted),
    )
    return True
