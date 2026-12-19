"""Liens dans le texte d'un message (FR-010, research.md R6, TM-037).

Le texte est découpé sur les adresses ``http://``, ``https://`` et ``www.`` ; chaque morceau est
échappé ; seule une adresse devient un lien, ouvert dans un nouvel onglet, sans lien vers la
page d'origine. Aucun autre schéma (``javascript:``, ``data:``) n'est reconnu : il reste du
texte. Les retours à la ligne sont gardés par la feuille de style (``white-space: pre-wrap``).
"""

import re

from django.utils.html import escape, format_html, format_html_join
from django.utils.safestring import SafeString

# Pas au milieu d'un mot ni d'une adresse e-mail ; jusqu'à un espace, « < », « > » ou « " ».
ADDRESS = re.compile(r"(?<![\w@./-])(?:https?://|www\.)[^\s<>\"]+", re.IGNORECASE)
PREFIX = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
# Ponctuation de fin de phrase rendue au texte : « Voir www.exemple.ch. »
TRAILING = ".,;:!?'…»"
PAIRS = {")": "(", "]": "["}


def _split_trailing(address: str, start: int) -> tuple[str, str]:
    """L'adresse sans sa ponctuation finale, et cette ponctuation ; jamais avant ``start``."""
    end = len(address)
    while end > start:
        last = address[end - 1]
        if last in TRAILING:
            end -= 1
        elif last in PAIRS and address.count(last, 0, end) > address.count(PAIRS[last], 0, end):
            end -= 1  # parenthèse fermante sans ouvrante : celle de la phrase
        else:
            break
    return address[:end], address[end:]


def _link(address: str) -> SafeString:
    href = address if address.lower().startswith("http") else f"https://{address}"
    return format_html(
        '<a href="{}" rel="noopener noreferrer" target="_blank">{}</a>', href, address
    )


def linkify(text: str) -> SafeString:
    """Texte échappé dont les adresses web sont des liens."""
    parts = []
    position = 0
    for match in ADDRESS.finditer(text):
        prefix = len(PREFIX.match(match.group()).group())
        address, rest = _split_trailing(match.group(), prefix)
        if len(address) == prefix:
            continue  # « https:// » ou « www. » suivi de ponctuation seulement : du texte
        parts.append(escape(text[position : match.start()]))
        parts.append(_link(address))
        position = match.start() + len(address)
        if rest:
            parts.append(escape(rest))
            position += len(rest)
    parts.append(escape(text[position:]))
    # Morceaux déjà sûrs (texte échappé, liens de format_html) : rien n'est échappé deux fois,
    # et un morceau qui ne le serait pas le serait ici (Bandit B308, B703 : pas de mark_safe).
    return format_html_join("", "{}", ((part,) for part in parts))
