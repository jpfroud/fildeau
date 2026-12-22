"""Façons d'écrire les choses, à un seul endroit du code (relecture de l'iPhone, lot L1).

Un numéro de téléphone écrit dans une page est toujours un vrai lien « tel: » (D-378) : la page
dit à l'iPhone de ne rien deviner (``format-detection``), sinon il prenait « 2026-0145 » pour un
numéro à appeler.

Un montant s'écrit à la suisse, à l'écran comme dans les champs : « CHF 21'500.00 », apostrophe
entre les milliers et point avant les centimes (D-391). Django l'échappe en « &#x27; » dans le
HTML, que le navigateur montre comme une apostrophe : aucun texte n'est marqué sûr ici.

Une date s'écrit sous deux formes : courte « 21.12.2026 », longue « lundi 21.12.2026 » ; un
moment « 21.12.2026 à 14:32 » ; une période « du 09.12.2026 au 11.12.2026 » (« le 09.12.2026 »
pour un seul jour). En début de ligne, le gabarit met la majuscule (« |capfirst ») (D-393).

« de » s'élide devant un nom qui commence par une voyelle : « Heures d'Alix », « Heures de Tom »
(B-F2, D-394).
"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.utils.html import format_html, format_html_join

register = template.Library()

CENT = Decimal("0.01")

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


def swiss_amount(value) -> str:
    """« 21'500.00 », « 68.00 », « -1'200.50 » : arrondi au centime, sans « CHF »."""
    amount = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    text = f"{abs(amount):,.2f}".replace(",", "'")
    return f"-{text}" if amount < 0 else text


def chf_text(value) -> str:
    """« CHF 21'500.00 » : la seule écriture d'un montant en francs (D-391)."""
    return f"CHF {swiss_amount(value)}"


@register.filter
def chf(value) -> str:
    """« CHF 21'500.00 » à l'écran ; vide sans montant (``|default`` ensuite)."""
    if value is None or value == "":
        return ""
    try:
        return chf_text(value)
    except InvalidOperation, TypeError, ValueError:
        return ""


VOWELS = "aàâäeéèêëiîïoôöuùûüyÿœæ"


@register.filter
def de(name) -> str:
    """« de Tom Terrain », « d'Alix Arve » : le nom reste du texte, échappé par le gabarit."""
    text = str(name)
    return f"d'{text}" if text[:1].lower() in VOWELS else f"de {text}"


# Dates (D-393) ------------------------------------------------------------------------------------

WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def long_date(day) -> str:
    """« lundi 14.12.2026 » : jour de la semaine en français, quelle que soit la langue active."""
    return f"{WEEKDAYS[day.weekday()]} {day:%d.%m.%Y}"


def period_text(start, end) -> str:
    """« du 09.12.2026 au 11.12.2026 » ; un seul jour : « le 09.12.2026 »."""
    if start == end:
        return f"le {start:%d.%m.%Y}"
    return f"du {start:%d.%m.%Y} au {end:%d.%m.%Y}"


@register.filter
def long_day(day) -> str:
    """``{{ jour|long_day|capfirst }}`` : « Lundi 14.12.2026 » ; vide sans jour."""
    return long_date(day) if day else ""


@register.filter
def period(start, end) -> str:
    """``{{ debut|period:fin|capfirst }}`` : « Du 09.12.2026 au 11.12.2026 » ; vide sans début."""
    if not start:
        return ""
    return period_text(start, end or start)


# Nos numéros : « 2026-0145 » (intervention) et « CH-2026-001 » (chantier).
_NUMBER = re.compile(r"\b((?:CH-)?\d{4}-\d{3,5})\b")


@register.filter
def whole_numbers(text) -> str:
    """Un titre dont les numéros passent entiers à la ligne : « Modifier l'intervention » puis
    « 2026-0145 », jamais « 2026- » puis « 0145 » (D-408). À mettre dans un seul ``<span>`` avec
    le reste du titre : un titre à icône range ses enfants côte à côte."""
    pieces = enumerate(_NUMBER.split(str(text or "")))
    return format_html_join(
        "",
        "{}",
        (
            (format_html('<span class="nobr">{}</span>', piece) if rank % 2 else piece,)
            for rank, piece in pieces
        ),
    )
