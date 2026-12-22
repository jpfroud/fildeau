"""Ce que les pages et les notifications du dépôt écrivent d'un nombre ou d'un mouvement : du
texte, jamais un prix (D-106). Les gabarits l'échappent."""

from decimal import Decimal

from apps.interventions.colors import short_name

MINUS = "\u2212"
PIECE = "pce"
# Unités qui se comptent (D-690) : un nombre entier, et au pluriel dès 2 (« 3 boîtes »). « pce »
# reste une abréviation ; le mètre, le kilo et le litre se mesurent. « pièce » vient des listes
# importées (apps/tables) et des articles d'avant la liste des unités.
PLURALS = {"boîte": "boîtes", "rouleau": "rouleaux", "sac": "sacs", "pièce": "pièces"}
_COUNTED = {PIECE: "pièces", **PLURALS}


def quantity_text(value) -> str:
    """« 2 », « 1,5 », « 0,25 », « −2 » : sans zéros inutiles, virgule décimale, vrai signe
    moins (comme la ligne de matériel de la V1)."""
    value = Decimal(value)
    text = f"{abs(value):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    text = text.replace(".", ",")
    return f"{MINUS}{text}" if value < 0 else text


def unit_text(quantity, unit: str) -> str:
    """L'unité accordée avec ce nombre : « 1 boîte », « 3 boîtes », « −2 sacs », « 3 pce »."""
    return PLURALS.get(unit, unit) if abs(Decimal(quantity)) >= 2 else unit


def amount_text(quantity, unit: str) -> str:
    """Un nombre et son unité, tels que toutes les pages du dépôt les écrivent (D-690)."""
    return f"{quantity_text(quantity)} {unit_text(quantity, unit)}"


def whole_refusal(quantity, unit: str) -> str:
    """Pourquoi ce nombre ne va pas avec cette unité (D-690) ; vide s'il va. Une pièce, une boîte,
    un rouleau et un sac ne se partagent pas ; la ligne va jusqu'au rapport du client."""
    if quantity is None or unit not in _COUNTED or Decimal(quantity) % 1 == 0:
        return ""
    return f"Les {_COUNTED[unit]} se comptent en nombres entiers, par exemple 2."


# Tous les refus de ``whole_refusal`` : la prise les range près de la quantité (views_field).
WHOLE_REFUSALS = tuple(whole_refusal(Decimal("0.5"), unit) for unit in _COUNTED)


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
