"""Lignes d'un texte reçu, base commune des lecteurs d'un bon (spec 009, spéc. 026).

Le texte lu n'est jamais gardé (FR-013). Les expressions régulières des lecteurs n'ont pas de
répétitions imbriquées et travaillent ligne par ligne, espaces réduits, sur un texte coupé à
50 000 caractères : l'analyse reste rapide même sur un texte fabriqué exprès (R12).
"""

import unicodedata
from dataclasses import dataclass

from .body import visible

MAX_TEXT = 50_000
MAX_LINE = 500


def lines_of(text: str) -> list[str]:
    """Lignes non vides, espaces réduits à une seule, coupées : base de toutes les analyses.

    Les caractères invisibles (sens d'écriture forcé, largeur nulle) sont retirés d'abord
    (``body.visible``, TM-016) : une proposition ne les reprend jamais."""
    text = visible(str(text or "")[:MAX_TEXT])
    lines = (" ".join(line.split())[:MAX_LINE] for line in text.splitlines())
    return [line for line in lines if line]


def fold(text: str) -> str:
    """Minuscules sans accents, un caractère pour un caractère : une position trouvée dans le
    texte plié vaut dans le texte écrit, d'où la valeur est reprise telle qu'écrite."""
    folded = []
    for char in text:
        base = unicodedata.normalize("NFKD", char)[:1].lower()[:1]
        folded.append(base or char)
    return "".join(folded)


@dataclass(frozen=True)
class Lines:
    """Lignes d'un texte et leur forme pliée (mêmes positions)."""

    lines: list[str]
    folded: list[str]

    @classmethod
    def of(cls, lines: list[str]) -> Lines:
        return cls(lines, [fold(line) for line in lines])
