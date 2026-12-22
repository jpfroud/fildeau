"""Problème écrit dans un bon (spéc. 026, R4, D-444)."""

import re

from .body import KEPT, clean, visible
from .words import MAX_LINE, MAX_TEXT, fold

PASSAGE_LINES = 12  # un passage « Problème : » : 12 lignes, 2 000 caractères au plus
PASSAGE_CHARS = 2000

_PROBLEM_LABEL = re.compile(
    r"(?:[-*•] ?)?(?:description du probleme|description|probleme|travaux a effectuer|"
    r"nature des travaux|travaux|motif|defaut|derangement|panne|constat)"
    r"(?: [a-z'’]{1,15}){0,3} ?: ?"
)
_ANY_LABEL = re.compile(r"[a-z][a-z'’ -]{0,30}:(?: |$)")


def problem_in(text: str) -> str:
    """Passages « Problème : », « Travaux : »… : le reste de la ligne et les suivantes jusqu'à
    une ligne vide, une autre ligne « Mot : » ou 12 lignes ; passages différents joints, 5 000
    caractères au plus (R4)."""
    raw = [
        " ".join(line.split())[:MAX_LINE]
        for line in visible(str(text or "")[:MAX_TEXT]).splitlines()
    ]
    passages: list[str] = []
    index = 0
    while index < len(raw):
        match = _PROBLEM_LABEL.match(fold(raw[index]))
        index += 1
        if match is None:
            continue
        first = raw[index - 1][match.end() :].strip()
        parts, size = ([first] if first else []), len(first)
        while index < len(raw) and len(parts) < PASSAGE_LINES:
            line = raw[index]
            if not line:
                if parts:
                    break
                index += 1
                continue
            folded = fold(line)
            if _PROBLEM_LABEL.match(folded) or _ANY_LABEL.match(folded):
                break
            if size + len(line) > PASSAGE_CHARS:
                break
            parts.append(line)
            size += len(line) + 1
            index += 1
        passage = "\n".join(parts)
        if passage and passage not in passages:
            passages.append(passage)
    return clean("\n".join(passages), KEPT)[0]
