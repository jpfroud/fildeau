"""Ce que les pages et les notifications du dépôt écrivent d'un nombre ou d'un mouvement : du
texte, jamais un prix (D-106). Les gabarits l'échappent."""

from decimal import Decimal

from apps.interventions.colors import short_name
from apps.interventions.text import unit_text

MINUS = "\u2212"
PIECE = "pce"
# Unités qui se comptent (D-690) : un nombre entier ; le mètre, le kilo et le litre se mesurent.
# « pièce » vient des listes importées (apps/tables) et des articles d'avant la liste des unités.
_COUNTED = {
    PIECE: "pièces",
    "pièce": "pièces",
    "boîte": "boîtes",
    "rouleau": "rouleaux",
    "sac": "sacs",
}
# Le nom entier d'une unité : « Stock en mètres » (D-693).
_NAMES = {**_COUNTED, "m": "mètres", "kg": "kilos", "l": "litres"}


def unit_name(unit: str) -> str:
    """« mètres » pour « m », « rouleaux » pour « rouleau » ; une unité d'avant la liste, telle
    quelle ou au pluriel."""
    return _NAMES.get(unit.casefold()) or unit_text(2, unit)


def quantity_text(value) -> str:
    """« 2 », « 1,5 », « 0,25 », « −2 » : sans zéros inutiles, virgule décimale, vrai signe
    moins (comme la ligne de matériel de la V1)."""
    value = Decimal(value)
    text = f"{abs(value):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    text = text.replace(".", ",")
    return f"{MINUS}{text}" if value < 0 else text


def amount_text(quantity, unit: str) -> str:
    """Un nombre et son unité, tels que toutes les pages du dépôt les écrivent (D-690)."""
    return f"{quantity_text(quantity)} {unit_text(quantity, unit)}"


def whole_only(unit: str) -> str:
    """Ce qu'il faut écrire quand l'unité se compte (D-690) ; vide pour ce qui se mesure. Une
    pièce, une boîte, un rouleau et un sac ne se partagent pas."""
    counted = _COUNTED.get(unit.casefold())
    return f"Les {counted} se comptent en nombres entiers, par exemple 2." if counted else ""


def whole_refusal(quantity, unit: str) -> str:
    """Pourquoi ce nombre ne va pas avec cette unité (D-690) ; vide s'il va. La ligne d'une prise
    va jusqu'au rapport du client."""
    return "" if quantity is None or Decimal(quantity) % 1 == 0 else whole_only(unit)


# Tous les refus de ``whole_refusal`` : la prise les range près de la quantité (views_field).
WHOLE_REFUSALS = tuple(dict.fromkeys(whole_only(unit) for unit in _COUNTED))


def taken_text(quantity, unit: str, name: str, person) -> str:
    """Une prise, pour la cloche de la Direction : « 2 pce Joint 40 mm (Lou F.) »."""
    return f"{amount_text(quantity, unit)} {name} ({short_name(person)})"


def alert_text(article) -> str:
    """Ce que la cloche dit d'un article, maintenant (FR-024, D-687) : « À racheter : Joint 40 mm,
    il en reste 8 (seuil 8) ». « 8 pce » tout court se lisait « en racheter 8 ».

    Quand il n'y a plus rien à racheter, la même ligne le dit : « Stock suffisant » avec un seuil,
    « Stock à jour » sans (le stock était passé sous zéro), « Article archivé »."""
    if article.is_archived:
        return f"Article archivé : {article.name}"
    limit = "" if article.threshold is None else f" (seuil {quantity_text(article.threshold)})"
    amount = amount_text(article.quantity, article.unit)
    if article.is_negative and not limit:
        return f"Stock négatif : {article.name}, {amount}"
    if article.is_negative or article.is_low:
        label = "À racheter"
    else:
        label = "Stock suffisant" if limit else "Stock à jour"
    if article.is_negative:
        left = f"stock à {amount}"
    elif not article.quantity:
        left = "il n'en reste plus"
    else:
        # « il en reste 8 » : une pièce se dit sans son unité.
        shown = quantity_text(article.quantity) if article.unit == PIECE else amount
        left = f"il en reste {shown}"
    return f"{label} : {article.name}, {left}{limit}"
