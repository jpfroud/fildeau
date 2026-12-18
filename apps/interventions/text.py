"""Règles de texte communes aux modèles et aux écrans (aucune importation du projet).

``headline`` donne le titre d'une intervention sans objet (D-190, R6) et les libellés courts du
tableau de bord (M4) : une seule règle, à deux longueurs.
"""

import re

TITLE_CHARS = 80


def headline(text: str, limit: int = TITLE_CHARS) -> str:
    """Début d'un texte pour titrer une ligne (M4 : « Fuite d'eau – Rue du Stand 14 »).

    La première phrase de la première ligne écrite, coupée au dernier mot entier avant ``limit``
    caractères, avec « … » quand elle est coupée.
    """
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    first = re.split(r"(?<=[.!?])\s", first, maxsplit=1)[0].rstrip(".!?;:, ")
    if len(first) <= limit:
        return first
    # Espace cherché jusqu'à ``limit`` compris : un mot qui finit juste à la limite reste entier.
    space = first.rfind(" ", 0, limit + 1)
    head = first[:space] if space > limit // 2 else first[:limit]
    return head.rstrip(" ,;:–-") + "…"


def squeeze(value) -> str:
    """Espaces réduits à un seul, aux bords retirés ; une valeur faite d'espaces devient vide."""
    return " ".join(str(value or "").split())
