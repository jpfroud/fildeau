"""Corps d'un e-mail reçu (spéc. 026, D-445, D-447).

Parcours des parties (le même pour les pièces jointes et le corps), texte brut ou HTML ramené à
son texte, règle des caractères invisibles partagée avec les en-têtes, nettoyage et coupure du
texte gardé, partie du message sans citations ni signature. Lit le message déjà analysé par la
relève (``compat32``, D-172) : rien n'est chargé, suivi ni exécuté. Le texte n'est jamais
journalisé (FR-013)."""

from __future__ import annotations

import html.parser
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from apps.core.uploads import PDF

from . import labels, quoted
from .quoted import plain

MAX_PARTS = 200  # parties parcourues au plus (relève, 009)
MAX_PART_BYTES = 1_000_000  # octets lus par partie de texte
MAX_TEXT = 50_000  # caractères de corps en tout (proposals.MAX_TEXT)
MAX_HTML = 500_000  # caractères de HTML analysés, en un seul passage (R4)
KEPT = 5000  # texte gardé et problème proposé : longueur de la description d'une demande (R5)
TAIL = 500  # la coupure cherche une fin de ligne dans les 500 derniers caractères (R2)
BODY_TYPES = ("text/plain", "text/html")  # seules parties de corps (R15)

# Lecture des parties --------------------------------------------------------------------


def leaves(message) -> Iterator[tuple[object, bool, object | None]]:
    """Parties finales, dans l'ordre, 200 au plus, messages transférés compris (R1).

    ``related`` : vrai dans un « multipart/related » (images intégrées au texte) ;
    ``alternative`` : le plus proche « multipart/alternative » englobant, sinon ``None`` (un
    message transféré commence sans groupe)."""
    stack = [(message, False, None)]
    seen = 0
    while stack and seen < MAX_PARTS:
        part, related, alternative = stack.pop()
        seen += 1
        payload = part.get_payload()
        if isinstance(payload, list):
            kind = part.get_content_type()
            inside = related or kind == "multipart/related"
            if kind == "multipart/alternative":
                group = part
            elif kind == "message/rfc822":
                group = None
            else:
                group = alternative
            stack.extend((child, inside, group) for child in reversed(payload[:MAX_PARTS]))
            continue
        yield part, related, alternative


def unescaped(text: str) -> str:
    """Texte en octets bruts (8 bits, sans encodage RFC 2047) : UTF-8, sinon Latin-1."""
    if not any("\udc80" <= char <= "\udcff" for char in text):
        return text
    data = text.encode("utf-8", "surrogateescape")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def filename(part) -> str:
    """Nom de fichier d'une partie, nettoyé comme un en-tête ; vide s'il n'y en a pas."""
    try:
        name = part.get_filename() or ""
    except LookupError, UnicodeError, ValueError, TypeError:
        name = ""
    return one_line(unescaped(str(name)), 255)


def is_file_part(part, name: str | None = None) -> bool:
    """Une seule règle « cette partie est un fichier » (R1) : nom de fichier lisible, pièce
    jointe déclarée ou PDF. Une partie fichier n'est jamais du corps."""
    if name is None:
        name = filename(part)
    disposition = part.get_content_disposition()
    return bool(name) or disposition == "attachment" or part.get_content_type() == PDF


# Caractères et lignes ----------------------------------------------------------------------


def visible(text: str) -> str:
    """Règle des caractères invisibles, partagée par les en-têtes et le corps (R11, TM-016).

    Contrôles (Cc) changés en espaces, sauf le retour à la ligne et la tabulation ; caractères
    de format (Cf : sens d'écriture forcé, largeur nulle, trait d'union conditionnel), privés
    (Co), isolés (Cs) et non attribués (Cn) retirés."""
    kept = []
    for char in text:
        kind = unicodedata.category(char)
        if kind == "Cc":
            kept.append(char if char in "\n\t" else " ")
        elif not kind.startswith("C"):
            kept.append(char)
    return "".join(kept)


def one_line(text: str, limit: int) -> str:
    """Texte d'en-tête : caractères invisibles retirés, espaces réduits à un, coupé."""
    return " ".join(visible(text).split())[:limit]


def _cells(line: str) -> str:
    """Ligne d'un tableau : chaque mot de champ connu avec sa valeur (« Étage : 5e ») ; sans mot
    connu, les cellules à la suite."""
    cells = [cell.strip() for cell in line.split("\t") if cell.strip()]
    known = [labels.is_field(plain(cell)) for cell in cells]
    if len(cells) < 2 or not any(known):
        return line.replace("\t", " ")
    written = []
    index = 0
    while index < len(cells):
        if known[index] and index + 1 < len(cells) and not known[index + 1]:
            written.append(f"{cells[index].rstrip(' :')} : {cells[index + 1]}")
            index += 2
        else:
            written.append(cells[index])
            index += 1
    return "\n".join(written)


def clean(text: str, limit: int = KEPT) -> tuple[str, bool]:
    """Texte gardé (R2) : rend ``(texte, coupé)``.

    Fins de ligne unifiées, une ligne de tableau « mot, valeur » écrite « mot : valeur », les
    autres tabulations en espaces, caractères invisibles retirés, espaces de fin de ligne
    retirés, une seule ligne vide de suite ; coupé à ``limit``, à la dernière fin de ligne des
    500 derniers caractères s'il y en a une."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(_cells(line) if "\t" in line else line for line in visible(text).split("\n"))
    lines: list[str] = []
    for line in text.split("\n"):
        line = line.rstrip()
        if line or (lines and lines[-1]):
            lines.append(line)
    text = "\n".join(lines).rstrip("\n")
    if len(text) <= limit:
        return text, False
    head = text[:limit]
    end = head.rfind("\n", max(0, limit - TAIL))
    return (head[:end] if end > 0 else head).rstrip(), True


# Partie du message ---------------------------------------------------------------------------

# Formule de fin, seule sur sa ligne ou presque : « Cordialement », « Avec nos meilleures
# salutations », « Veuillez agréer… », « En vous remerciant d'avance ».
_POLITENESS = re.compile(
    r"(?:bien |tres )?cordialement\b|(?:[a-z,' ]{0,40}\b)?salutations\b|bien a vous\b|"
    r"(?:veuillez|recevez|je vous prie de|nous vous prions d')[a-z,' ]{0,40}\b"
    r"(?:agreer|recevoir|croire|assurance|expression|sentiments)\b|"
    r"merci et (?:bonne|belle) (?:journee|soiree)\b|"
    r"(?:bonne|belle) (?:journee|soiree|semaine)[ .!]*$|"
    r"(?:en vous remerciant|dans l'attente de|avec (?:mes|nos) remerciements)\b|"
    r"(?:best |kind )?regards\b|(?:mit )?freundlichen? gr"
)
MAX_POLITENESS = 120  # une formule tient sur une ligne ; plus longue, c'est une phrase du message
SIGNATURE_LINES = 8  # lignes non vides au plus après la formule de politesse (bloc de signature)


def is_politeness(line: str) -> bool:
    """Ligne qui commence par une formule de fin (« Avec nos meilleures salutations »)."""
    text = plain(line)
    return len(text) <= MAX_POLITENESS and bool(_POLITENESS.match(text))


@dataclass(frozen=True)
class Message:
    """Ce qu'un e-mail dit lui-même, et sa signature ; ``writer`` et ``writer_name`` : l'adresse et
    le nom de l'auteur d'un message transféré (R04-5)."""

    text: str = ""
    signature: str = ""
    writer: str = ""
    writer_name: str = ""


def read_message(text: str, *, reply: bool = False, signer: str = "") -> Message:
    """Le message lui-même (R3, R04-5) : sans ce qui y est cité (``quoted.parts``), ni la dernière
    formule de politesse suivie de 8 lignes non vides au plus. D'un transfert, le message
    transféré, précédé du mot de ``signer``, celui qui transfère, sans sa signature à lui. Un bloc
    de champs écrit après la signature (« Étage : 4e ») fait encore partie du message (R03-5)."""
    found = quoted.parts(text, reply=reply)
    lines, signature = _signed(found.message)
    if found.header is None:
        return Message(_joined(lines), _joined(signature))
    note = _before(_signed(found.note)[0], signer)
    return Message(
        _joined([*note, "", *lines]),
        _joined(signature),
        found.header.address,
        found.header.name,
    )


def _joined(lines: list[str]) -> str:
    return "\n".join(lines).strip("\n")


def _signed(lines: list[str]) -> tuple[list[str], list[str]]:
    """Les lignes d'un message, puis celles de sa signature."""
    for index in range(len(lines) - 1, -1, -1):
        if is_politeness(lines[index]):
            rest = lines[index + 1 :]
            block = _fields_after(rest)
            signed = rest[:block]
            after = sum(1 for line in signed if line.strip())
            # Un court message transféré n'est pas une signature (revue GStack, I2).
            if after <= SIGNATURE_LINES and not any(map(quoted.is_marker, signed)):
                return lines[:index] + rest[block:], signed
            break
    return lines, []


def _before(note: list[str], signer: str) -> list[str]:
    """Le mot de celui qui transfère s'arrête à son nom : dessous, c'est sa signature."""
    name = set(plain(signer).replace(",", " ").split())
    for index, line in enumerate(note):
        if name and set(plain(line).replace(",", " ").split()) == name:
            return note[:index]
    return note


def _fields_after(lines: list[str]) -> int:
    """Début d'un bloc de champs écrit sous une signature, après une ligne vide ; la longueur de
    ``lines`` s'il n'y en a pas. Un téléphone seul est celui de la signature."""
    for index, line in enumerate(lines):
        if not labels.STRONG_FIELD.match(plain(line)):
            continue
        start = index
        while start and lines[start - 1].strip():
            start -= 1
        if start:
            return start
    return len(lines)


def message_part(text: str) -> str:
    """Le message sans sa signature."""
    return read_message(text).text


# Texte du corps --------------------------------------------------------------------------------

_SKIPPED = frozenset({"script", "style", "head", "title", "template", "noscript", "svg", "math"})
_BLOCKS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "thead",
        "tfoot",
        "tr",
        "ul",
    }
)
_CELLS = frozenset({"td", "th"})


class _Text(html.parser.HTMLParser):
    """Texte d'un HTML : contenus ignorés, blocs en lignes, cellules séparées (R1)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipped = 0

    def handle_starttag(self, tag, attrs) -> None:
        if tag in _SKIPPED:
            self.skipped += 1
        elif tag in _BLOCKS:
            self.parts.append("\n")
        elif tag in _CELLS:
            self.parts.append("\t")

    def handle_endtag(self, tag) -> None:
        if tag in _SKIPPED:
            self.skipped = max(0, self.skipped - 1)
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data) -> None:
        if not self.skipped:
            self.parts.append(data)


def html_text(markup: str) -> str:
    """Texte d'un HTML, lu jusqu'à 500 000 caractères en un seul passage (R4) ; vide en cas
    d'échec. Aucune adresse suivie, aucune image chargée, rien d'exécuté."""
    parser = _Text()
    try:
        parser.feed(markup[:MAX_HTML])
        parser.close()
    except Exception:  # noqa: BLE001 — un HTML piégé ne doit jamais arrêter la relève
        return ""
    return "".join(parser.parts)


def _decoded(part) -> str:
    content = part.get_payload(decode=True)
    if not isinstance(content, bytes):
        return ""
    content = content[:MAX_PART_BYTES]
    charset = part.get_content_charset() or "utf-8"
    try:
        return content.decode(charset, "replace")
    except LookupError:
        return content.decode("utf-8", "replace")


def body_of(message) -> str:
    """Texte du corps (R1) : parties ``text/plain`` et ``text/html`` qui ne sont pas des
    fichiers ; dans une alternative, le texte brut d'abord, sinon le HTML ; messages transférés
    compris ; 50 000 caractères au plus ; vide en cas d'échec (la relève continue)."""
    try:
        found = []
        for part, _related, alternative in leaves(message):
            kind = part.get_content_type()
            if kind in BODY_TYPES and not is_file_part(part):
                found.append((part, kind, id(alternative) if alternative is not None else None))
        plain_groups = {group for _, kind, group in found if group and kind == "text/plain"}
        texts: list[str] = []
        size = 0
        for part, kind, group in found:
            if kind == "text/html" and group in plain_groups:
                continue
            text = _decoded(part)
            if kind == "text/html":
                text = html_text(text)
            texts.append(text)
            size += len(text)
            if size >= MAX_TEXT:
                break
        return "\n\n".join(texts)[:MAX_TEXT]
    except Exception:  # noqa: BLE001 — un e-mail piégé ne doit jamais arrêter la relève
        return ""
