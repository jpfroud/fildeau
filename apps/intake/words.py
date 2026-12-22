"""Lignes d'un texte reçu, base commune des lecteurs d'un bon (spec 009, spéc. 026).

Le texte lu n'est jamais gardé (FR-013). Les expressions régulières des lecteurs n'ont pas de
répétitions imbriquées et travaillent ligne par ligne, espaces réduits, sur un texte coupé à
50 000 caractères : l'analyse reste rapide même sur un texte fabriqué exprès (R12).
"""

import re
import unicodedata
from dataclasses import dataclass

from . import labels
from .body import visible

MAX_TEXT = 50_000
MAX_LINE = 500
PAGE = "\f"  # saut de page dans le texte rendu par ``pdftext``
# Formes juridiques en fin de nom : « Régie du Lac SA » est aussi trouvée écrite « Régie du Lac ».
LEGAL_FORMS = ("sa", "sarl", "ag", "gmbh", "snc", "cie")
MIN_NAME = 4  # nom d'une régie ou de l'entreprise cherché dans un texte : quatre lettres au moins
# Apostrophes et tirets de la typographie, ramenés à ceux du clavier dans le texte plié.
_TYPED = {
    **dict.fromkeys("’‘ʼ´`", "'"),
    **dict.fromkeys("–—‑‐−", "-"),
}  # fmt: skip


def pieces(line: str) -> list[str]:
    """Une très longue ligne (paragraphe d'un e-mail) en morceaux de 500 caractères au plus,
    coupés après une phrase, sinon entre deux mots : tout est lu, chaque lecteur reste rapide."""
    found = []
    while len(line) > MAX_LINE:
        end = max(line.rfind(mark, MAX_LINE // 2, MAX_LINE) for mark in (". ", "? ", "! "))
        end = end + 1 if end > 0 else line.rfind(" ", MAX_LINE // 2, MAX_LINE)
        end = end if end > 0 else MAX_LINE
        found.append(line[:end].strip())
        line = line[end:].strip()
    return [*found, line] if line else found


def rows(text: str) -> list[str]:
    """Lignes d'un texte, vides comprises, espaces réduits à un seul.

    Les caractères invisibles (sens d'écriture forcé, largeur nulle) sont retirés d'abord
    (``body.visible``, TM-016) : une proposition ne les reprend jamais."""
    text = visible(str(text or "")[:MAX_TEXT].replace(PAGE, "\n\n"))
    found: list[str] = []
    for line in text.splitlines():
        found += pieces(" ".join(line.split())) or [""]
    return found


def lines_of(text: str) -> list[str]:
    """Lignes non vides : base de toutes les analyses."""
    return [line for line in rows(text) if line]


def fold(text: str) -> str:
    """Minuscules sans accents, un caractère pour un caractère : une position trouvée dans le
    texte plié vaut dans le texte écrit, d'où la valeur est reprise telle qu'écrite."""
    folded = []
    for char in text:
        char = _TYPED.get(char, char)
        base = unicodedata.normalize("NFKD", char)[:1].lower()[:1]
        folded.append(base or char)
    return "".join(folded)


@dataclass(frozen=True)
class Lines:
    """Lignes d'un texte et leur forme pliée (mêmes positions) ; ``gaps`` : lignes qui suivent
    une ligne vide ou un saut de page."""

    lines: list[str]
    folded: list[str]
    gaps: frozenset[int] = frozenset()

    @classmethod
    def of(cls, lines: list[str], gaps=()) -> Lines:
        return cls(lines, [fold(line) for line in lines], frozenset(gaps))

    @classmethod
    def read(cls, text: str) -> Lines:
        lines: list[str] = []
        gaps: list[int] = []
        empty = False
        for row in rows(text):
            if not row:
                empty = True
                continue
            if empty and lines:
                gaps.append(len(lines))
            lines.append(row)
            empty = False
        return cls.of(lines, gaps)

    def part(self, start: int, end: int) -> Lines:
        """Les lignes ``start`` à ``end`` (exclue), seules."""
        gaps = (index - start for index in self.gaps if start < index < end)
        return Lines(self.lines[start:end], self.folded[start:end], frozenset(gaps))

    def without(self, dropped) -> Lines:
        """Le texte sans certaines lignes ; ce qui les entourait reste séparé."""
        kept = [index for index in range(len(self.lines)) if index not in dropped]
        places = {index: place for place, index in enumerate(kept)}
        gaps = {
            places[index]
            for index in kept
            if places[index] and (index in self.gaps or index - 1 in dropped)
        }
        return Lines(
            [self.lines[index] for index in kept],
            [self.folded[index] for index in kept],
            frozenset(gaps),
        )


# Fin d'une phrase : un point après un mot d'au moins trois lettres ou un chiffre (jamais après
# « M. », « av. », « S.A. » ni une autre abréviation courante), ou « ? » et « ! ».
_SHORT = ("tel", "app", "apt", "ref", "imm", "bat", "bld", "mme", "max", "min", "env", "resp")
_NOT_SHORT = "".join(rf"(?<!\b{word})" for word in _SHORT)
SENTENCE_END = re.compile(rf"(?:(?<=[a-z]{{3}}){_NOT_SHORT}|(?<=[\d)»-]))[.](?= |$)|[?!](?= |$)")


def sentences(line: str, folded: str) -> list[tuple[int, int]]:
    """Phrases d'une ligne : positions de début et de fin, ponctuation comprise."""
    found = []
    start = 0
    for match in SENTENCE_END.finditer(folded):
        if folded[start : match.start()].strip().isdigit():
            continue  # « 1. Fuite au raccord » : le numéro d'une liste
        if folded[start : match.end()].strip():
            found.append((start, match.end()))
        start = match.end()
        while start < len(line) and line[start] == " ":
            start += 1
    if line[start:].strip():
        found.append((start, len(line)))
    return found


# Conditions générales et numéros de page ----------------------------------------------------
_CONDITIONS = re.compile(r"(?:\d{1,2}[.)] ?)?conditions generales(?! (?:au verso|sont|en annexe))")
MAX_HEADING = 80
_PAGE_MARK = re.compile(
    r"(?:page ?)?\d{1,2} ?(?:/|sur|de) ?\d{1,2}|page ?:? ?\d{1,2}|- ?\d{1,2} ?-"
)
TITLE_LINES = 15  # le titre d'un bon est en haut de sa page


def _conditions(folded: str) -> bool:
    return len(folded) <= MAX_HEADING and bool(_CONDITIONS.match(folded))


def work_part(text: str) -> str:
    """Le texte d'un PDF sans ses conditions générales : du titre « Conditions générales » à la
    fin de la page, puis les pages suivantes, sauf une page qui porte un autre bon."""
    kept: list[str] = []
    conditions = False
    for page in str(text or "")[:MAX_TEXT].split(PAGE):
        lines = page.splitlines()
        folded = [fold(" ".join(visible(line).split())) for line in lines]
        if conditions and not any(labels.BON_NUMBER.match(line) for line in folded[:TITLE_LINES]):
            continue
        heading = next((n for n, line in enumerate(folded) if _conditions(line)), None)
        conditions = heading is not None
        kept.append("\n".join(lines[:heading]))
    return PAGE.join(kept)


def prepared(text: str) -> Lines:
    """Lignes d'un texte prêtes à lire : numéros de page retirés, et chaque mot de champ seul sur
    sa ligne réuni à la valeur écrite dessous (« Étage », « 3ème » : « Étage : 3ème », R01-10).

    Plusieurs mots de champ à la suite (une colonne de mots, puis une colonne de valeurs) : on ne
    sait pas à qui est la valeur, rien n'est réuni."""
    source = Lines.read(text)
    source = source.without(
        {n for n, line in enumerate(source.folded) if _PAGE_MARK.fullmatch(line)}
    )
    lines: list[str] = []
    gaps: list[int] = []
    index = 0
    alone = False
    while index < len(source.lines):
        if index in source.gaps:
            gaps.append(len(lines))
        line, folded = source.lines[index], source.folded[index]
        following = source.folded[index + 1] if index + 1 < len(source.lines) else ""
        before, alone = alone, labels.is_field(folded)
        if (
            alone
            and following
            and not (before and labels.is_data(folded))
            and not labels.is_field(following)
            and not labels.ANY_LABEL.match(following)
        ):
            lines.append(f"{line.rstrip(' :')} : {source.lines[index + 1]}")
            index += 2
            alone = False
            continue
        alone = alone and labels.is_data(folded)
        lines.append(line)
        index += 1
    return Lines.of(lines, gaps)
