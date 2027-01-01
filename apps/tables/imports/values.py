"""Valeurs d'un fichier importé (US6, research.md R5, D-349).

Textes nettoyés ; montants et quantités par les fonctions de saisie suisse existantes (lots F7
et F9) ; dates suisses, ISO ou cellule date d'Excel ; titres comparés sans majuscules, accents
ni espaces en trop. Une valeur refusée lève ``ValidationError`` avec sa raison en français ;
une cellule vide donne « » ou ``None``.
"""

import re
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.core.search import fold
from apps.interventions.forms_field import parse_quantity
from apps.worksites.forms import AmountField

SPACES = re.compile(r"\s+")
SWISS_DATE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
DIGITS = re.compile(r"\d+")
GROUPING = str.maketrans("", "", "' ’\u00a0\u202f")
QUOTED = 40  # lettres au plus d'un texte du fichier cité à l'écran
AS_DATE = (
    "Excel a changé cette cellule en date : mettez la colonne au format « Texte », puis écrivez la "
    "valeur de nouveau."
)
MAX_DIGITS = 9  # au-delà, aucun nombre entier d'un fichier n'a de sens
BAD_DATE = "Écrivez une date comme 05.12.2026."
BAD_WHOLE = "Écrivez un nombre entier, par exemple 40."
NOT_POSITIVE = "Le nombre doit être plus grand que 0."


def _number_text(value) -> str:
    """Un nombre d'une cellule de tableur (« 1250.5 ») écrit comme on le taperait : Excel garde 15
    chiffres, le reste est le bruit d'un calcul (1250.5000000000002, D-890)."""
    written = f"{value:.15g}" if isinstance(value, float) else str(value)
    return format(Decimal(written), "f")


def text(value) -> str:
    """Le texte d'une cellule, espaces en trop retirés ; un nombre entier d'Excel sans « .0 »."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return SPACES.sub(" ", str(value)).strip()


def lines(value) -> str:
    """Un texte de plusieurs lignes, comme à la saisie ; espaces en trop retirés de chacune."""
    if value is None:
        return ""
    return "\n".join(text(part) for part in str(value).splitlines()).strip()


def quoted(value) -> str:
    """Une cellule citée dans une erreur : une date comme on l'écrit, une quarantaine de lettres."""
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    return cut(text(value), QUOTED)


def cut(written: str, most: int) -> str:
    """Le début d'un texte trop long pour l'écran, suivi de « … »."""
    return written if len(written) <= most else f"{written[:most].rstrip()}…"


def heading(value) -> str:
    """Un titre de colonne, comparé sans majuscules, accents ni espaces en trop ; l'apostrophe
    typographique d'Excel (’) vaut l'apostrophe droite."""
    return fold(text(value).replace("’", "'"))


def _numeric(value) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)


def amount(value) -> Decimal | None:
    """Montant en francs, positif ou nul : « 1'250.50 », « 1 250,50 », « 1250.5 »."""
    cleaned = _number_text(value) if _numeric(value) else text(value)
    return AmountField(min_value=Decimal("0"), required=False).clean(cleaned)


def quantity(value, *, zero: bool = True) -> Decimal | None:
    """Quantité : « 1'000 », « 1,5 » (règle de la ligne de matériel) ; positive ou nulle, ou
    plus grande que 0 avec ``zero=False`` (seuil d'alerte)."""
    cleaned = _number_text(value) if _numeric(value) else text(value)
    return parse_quantity(cleaned, allow_zero=zero) if cleaned else None


def whole(value) -> int | None:
    """Nombre entier plus grand que 0 (« 40 », « 1'200 ») ; un 40.0 d'Excel se lit 40."""
    cleaned = text(value).translate(GROUPING)
    if not cleaned:
        return None
    if not DIGITS.fullmatch(cleaned) or len(cleaned) > MAX_DIGITS:
        raise ValidationError(BAD_WHOLE)
    if int(cleaned) <= 0:
        raise ValidationError(NOT_POSITIVE)
    return int(cleaned)


def day(value) -> date | None:
    """Date « 05.12.2026 », « 5.12.2026 », ISO « 2026-12-05 » ou cellule date d'Excel."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    cleaned = text(value)
    if not cleaned:
        return None
    found = SWISS_DATE.fullmatch(cleaned)
    try:
        if found:
            return date(int(found[3]), int(found[2]), int(found[1]))
        return date.fromisoformat(cleaned)
    except ValueError:
        raise ValidationError(BAD_DATE) from None
