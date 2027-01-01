"""Règles de texte communes aux modèles et aux écrans (aucune importation du projet).

``headline`` donne le titre d'une intervention sans objet (D-190, R6), donc celui des cartes et
de la fiche du téléphone (D-146), et les libellés courts du tableau de bord (M4) : une seule
règle, à deux longueurs.
"""

import re
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone

TITLE_CHARS = 80

# Fin de la première phrase (D-146, D-190) : « . », « ! » ou « ? » (espace française admise), puis
# un espace et une majuscule (« 2. » devant elle admis) ; jamais après une abréviation, mot de
# trois lettres au plus qui
# commence par une majuscule (« M. Dupont », « Mme. Favre ») ; « App. 21 » ne coupe pas non plus.
_SENTENCE_END = re.compile(r"[ \u00a0\u202f]?[.!?](?=\s+(?:\d{1,2}[.)]\s+)?[A-ZÀ-ÖØ-Þ])")
_ABBREVIATION = re.compile(r"(?<!\w)(?:[A-ZÀ-ÖØ-Þ]\w{0,2}|Mlle)$")


# « 1. Fuite au raccord », « 2) … », « - … » : la marque d'une liste ne titre rien (R01-T1).
_LIST_MARK = re.compile(r"^(?:(?:\d{1,2}[ \u00a0]?[.)]|[-–*•·])(?:\s+(?!étage)|$))+")


def _first_sentence(line: str) -> str:
    for end in _SENTENCE_END.finditer(line):
        # Le mot juste avant la ponctuation : quatre signes au plus (« Mlle »), lus sans
        # reparcourir toute la ligne (une description pleine de « M. X » resterait linéaire).
        if not _ABBREVIATION.search(line, max(0, end.start() - 4), end.start()):
            return line[: end.start()]
    return line


def headline(text: str, limit: int = TITLE_CHARS) -> str:
    """Début d'un texte pour titrer une ligne (M4 : « Fuite d'eau – Rue du Stand 14 »).

    La première phrase de la première ligne écrite, coupée au dernier mot entier avant ``limit``
    caractères, avec « … » quand elle est coupée.
    """
    lines = (_LIST_MARK.sub("", line.strip(), count=1) for line in text.splitlines())
    first = next((line for line in lines if line), "")
    first = _first_sentence(first).rstrip(".!?;:, ")
    if len(first) <= limit:
        return first
    # Espace cherché jusqu'à ``limit`` compris : un mot qui finit juste à la limite reste entier.
    space = first.rfind(" ", 0, limit + 1)
    head = first[:space] if space > limit // 2 else first[:limit]
    return head.rstrip(" ,;:–-") + "…"


# Unités qui prennent un pluriel (D-690) ; « pce », « m », « kg » et « l » sont des abréviations.
PLURALS = {
    "boîte": "boîtes",
    "rouleau": "rouleaux",
    "sac": "sacs",
    "pièce": "pièces",
    "lot": "lots",
}


def unit_text(quantity, unit: str) -> str:
    """L'unité accordée avec ce nombre : « 1 boîte », « 3 boîtes », « −2 sacs », « 3 pce ».
    ``quantity`` : un nombre, ou le nombre déjà écrit (« 1,5 »)."""
    number = Decimal(str(quantity).replace(",", "."))
    return PLURALS.get(unit.casefold(), unit) if abs(number) >= 2 else unit


def used_label(label: str, quantity: str, unit: str) -> str:
    """Ligne de matériel du rapport (s1-09, D-148) : « Joint 40 mm × 2 » ; l'unité sauf la
    pièce : « Tube × 3 m ». ``quantity`` est déjà écrite (« 1,5 »)."""
    shown_unit = "" if unit == "pce" else f" {unit_text(quantity, unit)}"
    return f"{label} × {quantity}{shown_unit}"


def moment_label(moment) -> str:
    """« à 07:45 », ou « le 21.12.2026 à 07:45 » s'il date d'un autre jour."""
    when = timezone.localtime(moment)
    at = f"à {when:%H:%M}"
    return at if when.date() == timezone.localdate() else f"le {when:%d.%m.%Y} {at}"


def squeeze(value) -> str:
    """Espaces réduits à un seul, aux bords retirés ; une valeur faite d'espaces devient vide."""
    return " ".join(str(value or "").split())


# Numéro de la facture faite dans bexio (D-045) : règle de la saisie au bureau, reprise par
# l'import des interventions sans bon (lot L7, D-478).
MAX_REFERENCE = 40
# Lettres et chiffres (accents compris), espaces et - / . _ # ; d'abord une lettre ou un chiffre :
# jamais = + - @ en tête, qu'un tableur lirait comme une formule (export de L5, D-045).
REFERENCE = re.compile(r"[^\W_][\w \-/.#]*")
REFERENCE_FORMAT = (
    "Référence : lettres, chiffres, espaces et - / . _ #, en commençant par une lettre ou un "
    "chiffre."
)


def clean_reference(text) -> str:
    """Référence de la facture bexio : espaces en trop retirés, casse gardée (D-045)."""
    reference = " ".join(str(text).split())
    if not reference:
        raise ValidationError("Indiquez la référence de la facture bexio.")
    if len(reference) > MAX_REFERENCE:
        raise ValidationError(f"La référence fait {MAX_REFERENCE} caractères au plus.")
    if not REFERENCE.fullmatch(reference):
        raise ValidationError(REFERENCE_FORMAT)
    return reference
