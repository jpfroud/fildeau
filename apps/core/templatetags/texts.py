"""Façons d'écrire les choses, à un seul endroit du code (relecture de l'iPhone, lot L1).

Un numéro de téléphone écrit dans une page est toujours un vrai lien « tel: » (D-378) : la page
dit à l'iPhone de ne rien deviner (``format-detection``), sinon il prenait « 2026-0145 » pour un
numéro à appeler.
"""

import re

from django import template
from django.utils.html import format_html

register = template.Library()

# « +41 (0)22 … » : le zéro entre parenthèses ne se compose pas depuis l'étranger.
_INTERNATIONAL_ZERO = re.compile(r"^(\+\d{1,3})\s*\(0\)")


@register.filter
def tel_href(number) -> str:
    """Adresse « tel: » d'un numéro écrit à la main (chiffres, espaces et « + ( ) - . ») :
    les chiffres et le « + » de tête seulement ; vide s'il n'y a aucun chiffre."""
    text = _INTERNATIONAL_ZERO.sub(r"\1", str(number or "").strip())
    digits = re.sub(r"\D", "", text)
    if not digits:
        return ""
    return f"tel:{'+' if text.startswith('+') else ''}{digits}"


@register.filter
def phone_link(number) -> str:
    """Le numéro tel qu'il est écrit, en lien « tel: » ; vide sans numéro (``|default`` ensuite)."""
    href = tel_href(number)
    if not href:
        return ""
    return format_html('<a class="tel" href="{}">{}</a>', href, str(number).strip())
