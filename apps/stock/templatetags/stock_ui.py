"""Filtres des gabarits du dépôt : nombres écrits comme la ligne de matériel, jamais un prix."""

from django import template

from apps.interventions.colors import short_name as _short_name

from .. import display

register = template.Library()


@register.filter
def qty(value) -> str:
    """« 2 », « 1,5 », « −2 » (vrai signe moins)."""
    if value is None or value == "":
        return ""
    return display.quantity_text(value)


@register.filter
def amount(value, unit) -> str:
    """« 3 boîtes », « 1,5 m », « −2 pce » : un nombre et son unité accordée (D-690)."""
    if value is None or value == "":
        return ""
    return display.amount_text(value, unit)


@register.filter
def agreed(unit, value) -> str:
    """L'unité seule, accordée avec ce nombre : « boîtes », à côté d'un nombre en grand."""
    return display.unit_text(value, unit)


@register.filter
def signed(value, unit) -> str:
    """« +20 pce », « −2 boîtes », « 0 m » : un mouvement avec son signe et son unité."""
    if value is None or value == "":
        return ""
    text = display.amount_text(value, unit)
    return f"+{text}" if value > 0 else text


@register.filter
def negated(value):
    """Quantité d'une prise, positive (le mouvement la porte en négatif)."""
    return -value if value is not None and value != "" else value


TONES = {
    "take": "live",
    "cancel": "off",
    "entry": "ok",
    "count": "warn",
    "start": "off",
    "unit": "off",
}


@register.filter
def move_tone(move) -> str:
    """Couleur de la pastille d'un mouvement (G14) : prise en bleu, entrée en vert, inventaire
    en orange, stock de départ, unité changée, prise annulée et annulation en gris."""
    return "off" if move.cancellation else TONES.get(move.kind, "off")


@register.filter
def move_label(move) -> str:
    """Type d'un mouvement tel que la liste le dit (D-686) : « Prise annulée » est la prise, et
    « Annulation » le mouvement qui l'a rendue au stock (comme le filtre « Annulations »)."""
    if move.cancellation:
        return "Prise annulée"
    return "Annulation" if move.kind == "cancel" else move.get_kind_display()


@register.filter
def short_name(person) -> str:
    """« Lou F. » : nom court de la personne, même compte désactivé."""
    return _short_name(person) if person is not None else ""
