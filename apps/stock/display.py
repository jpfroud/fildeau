"""Ce que les pages et les notifications du dépôt écrivent d'un nombre ou d'un mouvement : du
texte, jamais un prix (D-106). Les gabarits l'échappent."""

from decimal import Decimal

from apps.interventions.colors import short_name

MINUS = "\u2212"


def quantity_text(value) -> str:
    """« 2 », « 1,5 », « 0,25 », « −2 » : sans zéros inutiles, virgule décimale, vrai signe
    moins (comme la ligne de matériel de la V1)."""
    value = Decimal(value)
    text = f"{abs(value):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    text = text.replace(".", ",")
    return f"{MINUS}{text}" if value < 0 else text


def taken_text(quantity, unit: str, name: str, person) -> str:
    """Une prise, pour la cloche de la Direction : « 2 pce Joint 40 mm (Lou F.) »."""
    return f"{quantity_text(quantity)} {unit} {name} ({short_name(person)})"


def alert_text(name: str, quantity, unit: str, *, has_threshold: bool) -> str:
    """Alerte de seuil (FR-024) : « À racheter : Joint 40 mm, 4 pce » avec un seuil, même sous
    zéro ; « Stock négatif : Joint 40 mm, −2 pce » sans seuil."""
    label = "À racheter" if has_threshold else "Stock négatif"
    return f"{label} : {name}, {quantity_text(quantity)} {unit}"
