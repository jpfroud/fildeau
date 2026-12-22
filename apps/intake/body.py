"""Corps d'un e-mail reçu (spéc. 026, D-445, D-447).

Parcours des parties (le même pour les pièces jointes et le corps), texte brut ou HTML ramené à
son texte, règle des caractères invisibles partagée avec les en-têtes, nettoyage et coupure du
texte gardé, partie du message sans citations ni signature. Lit le message déjà analysé par la
relève (``compat32``, D-172) : rien n'est chargé, suivi ni exécuté. Le texte n'est jamais
journalisé (FR-013)."""

from __future__ import annotations

import html.parser
import unicodedata
from collections.abc import Iterator

from apps.core.uploads import PDF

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


def clean(text: str, limit: int = KEPT) -> tuple[str, bool]:
    """Texte gardé (R2) : rend ``(texte, coupé)``.

    Fins de ligne unifiées, tabulations en espaces, caractères invisibles retirés, espaces de
    fin de ligne retirés, une seule ligne vide de suite ; coupé à ``limit``, à la dernière fin
    de ligne des 500 derniers caractères s'il y en a une."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    lines: list[str] = []
    for line in visible(text).split("\n"):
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

_POLITENESS = (
    "cordialement",
    "bien cordialement",
    "meilleures salutations",
    "salutations",
    "sinceres salutations",
    "salutations distinguees",
    "bien a vous",
    "veuillez agreer",
    "avec mes salutations",
    "avec nos salutations",
    "merci et bonne journee",
    "best regards",
    "kind regards",
    "regards",
)
_FORWARDED = ("message transfere", "forwarded message", "message d'origine", "original message")
SIGNATURE_LINES = 8  # lignes non vides au plus après la formule de politesse (bloc de signature)


def _plain(line: str) -> str:
    """Ligne comparée sans accents ni majuscules, espaces réduits."""
    decomposed = unicodedata.normalize("NFKD", line.casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def _is_reply_intro(plain: str) -> bool:
    """« Le … a écrit : » ou « On … wrote: » (introduction d'un message cité)."""
    if not (plain.startswith("le ") or plain.startswith("on ")) or len(plain) > 300:
        return False
    return plain.endswith("a ecrit :") or plain.endswith("a ecrit:") or plain.endswith("wrote:")


def _is_politeness(plain: str) -> bool:
    if len(plain) > 60:
        return False
    head = plain.rstrip(" ,.!")
    return any(head == word or head.startswith((word + " ", word + ",")) for word in _POLITENESS)


def message_part(text: str) -> str:
    """Le message lui-même (R3) : sans lignes citées « > », ni ce qui suit une introduction de
    réponse ou le séparateur de signature « -- », ni la dernière formule de politesse suivie de
    8 lignes non vides au plus. Un message transféré n'est pas coupé à son en-tête."""
    lines = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith(">"):
            continue
        plain = _plain(stripped)
        if _is_reply_intro(plain) or stripped in ("--", "-- "):
            break
        lines.append(line)
    plains = [_plain(line) for line in lines]
    for index in range(len(lines) - 1, -1, -1):
        if _is_politeness(plains[index]):
            rest = plains[index + 1 :]
            after = sum(1 for plain in rest if plain)
            # Un court message transféré n'est pas une signature (revue GStack, I2).
            forwarded = any(marker in plain for plain in rest for marker in _FORWARDED)
            if after <= SIGNATURE_LINES and not forwarded:
                lines = lines[:index]
            break
    return "\n".join(lines).strip("\n")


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
