"""Messages transférés ou cités dans le texte d'un e-mail (recette du 22.12.2026, R04-5, D-744).

Le bureau transfère souvent à la boîte des bons l'e-mail d'une régie : c'est le message transféré
qui se lit, et c'est son auteur qui compte, pas celui qui l'a transféré. Dans une réponse, au
contraire, le message cité est un ancien travail : son adresse enverrait l'ouvrier au mauvais
endroit, il n'est jamais lu.
"""

import re
import unicodedata
from dataclasses import dataclass, field

# En-tête écrit par les messageries, ligne par ligne : « De : », « Envoyé : », « À : », « Objet : »
# (Outlook, Gmail, Apple Mail, Thunderbird ; français, anglais, allemand).
_FIELD = re.compile(
    r"[*_]{0,2}(?:(?P<writer>de|from|von|expediteur)|(?P<title>objet|subject|sujet|betreff)|"
    r"(?P<day>envoye(?: le)?|sent|gesendet|date|datum)|(?P<to>a|to|an|pour)|(?P<copy>cc))"
    r"[*_]{0,2} ?: ?"
)
MIN_FIELDS = 3
MAX_RECIPIENTS = 5  # lignes d'une longue liste de destinataires
ADDRESS = re.compile(r"[a-z0-9._%+'-]{1,64}@[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){1,4}", re.I)
_QUOTE = re.compile(r"(?:\s{0,3}>){1,20} ?")
_REPLY = re.compile(r"(?:re|aw|rv|sv|antw) ?(?:\[\d{1,3}\])? ?:")
_MARKERS = (
    "message transfere",
    "message reexpedie",
    "message d'origine",
    "forwarded message",
    "original message",
    "weitergeleitete nachricht",
    "ursprungliche nachricht",
)
MAX_MARKER = 80
_RULE = re.compile(r"[-_=*\s]{5,}")
MAX_LINE = 500


def plain(line: str) -> str:
    """Ligne comparée sans accents ni majuscules, apostrophes droites, espaces réduits."""
    decomposed = unicodedata.normalize("NFKD", line.casefold())
    text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(text.replace("’", "'").split())


def is_quoted(line: str) -> bool:
    return line.lstrip().startswith(">")


def bare(line: str) -> str:
    """La ligne sans ses signes de citation « > »."""
    return line[mark.end() :] if (mark := _QUOTE.match(line)) else line


def is_marker(line: str) -> bool:
    """« -----Message d'origine----- », « Début du message réexpédié : »."""
    text = plain(line)
    return len(text) <= MAX_MARKER and any(marker in text for marker in _MARKERS)


def is_reply(subject: str) -> bool:
    """« RE: … » : le message cité dessous est l'ancien, déjà reçu."""
    return bool(_REPLY.match(plain(subject)))


def is_reply_intro(line: str, following: str = "") -> bool:
    """« Le … a écrit : » ou « On … wrote: » (introduction d'un message cité), parfois coupée sur
    deux lignes."""
    text = plain(line)
    if not text.startswith(("le ", "on ")) or len(text) > 300:
        return False
    ends = ("a ecrit :", "a ecrit:", "wrote:")
    return text.endswith(ends) or ("@" in line + following and plain(following).endswith(ends))


@dataclass(frozen=True)
class Header:
    """En-tête d'un message transféré ou cité : ses lignes, et qui l'a écrit."""

    start: int
    end: int
    name: str = ""
    address: str = ""


def _writer(line: str) -> tuple[str, str]:
    """« De : Régie Fictive <gerance@regie-fictive.test> » : le nom et l'adresse."""
    value = line[:MAX_LINE].partition(":")[2].strip()
    match = ADDRESS.search(value)
    address = match.group(0).lower() if match else ""
    name = value[: match.start()] if match else value
    name = re.sub(r"(?i)mailto:|[\"<>()\[\]*]", " ", name)
    return " ".join(name.split()).strip(" '-:,;")[:200], address


def headers_in(lines: list[str]) -> list[Header]:
    """En-têtes d'un texte : trois lignes différentes au moins à la suite, dont celle de
    l'auteur ; une ligne vide entre deux est admise (e-mail en HTML), une longue liste de
    destinataires aussi."""
    kinds = []
    for line in lines:
        match = _FIELD.match(plain(line[:MAX_LINE]))
        kinds.append(match.lastgroup if match else "")
    found: list[Header] = []
    index = 0
    while index < len(lines):
        if not kinds[index]:
            index += 1
            continue
        seen = {kinds[index]: index}
        current, last = kinds[index], index
        below = index + 1
        while below < len(lines):
            follows = last == below - 1
            if kinds[below]:
                if kinds[below] in seen:
                    break
                current, last = kinds[below], below
                seen[current] = below
            elif lines[below].strip():
                recipients = current in ("to", "copy") and "@" in lines[below]
                if not follows or not recipients or below - seen[current] > MAX_RECIPIENTS:
                    break
                last = below
            elif not follows:
                break  # deux lignes vides : le message commence
            below += 1
        if len(seen) >= MIN_FIELDS and "writer" in seen:
            found.append(Header(index, last + 1, *_writer(lines[seen["writer"]])))
            index = last + 1
        else:
            index += 1
    return found


@dataclass(frozen=True)
class Parts:
    """Ce qu'un e-mail dit : le mot de celui qui transfère, et le message ; ``header`` : l'en-tête
    du message transféré, avec son auteur."""

    message: list[str]
    note: list[str] = field(default_factory=list)
    header: Header | None = None


def _written(lines: list[str]) -> list[str]:
    """Les lignes jusqu'à une réponse citée ou une signature « -- », sans les lignes citées."""
    kept = []
    for index, line in enumerate(lines):
        if is_quoted(line):
            continue
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if is_reply_intro(line, following) or line.strip() == "--":
            break
        kept.append(line)
    return kept


def parts(text: str, *, reply: bool = False) -> Parts:
    """Le texte d'un e-mail sans ce qui y est cité (R3, R04-5).

    Une réponse (``reply``) s'arrête à l'en-tête du message cité. Un transfert est lu : le mot
    écrit au-dessus, puis le message jusqu'à l'en-tête d'un message plus ancien."""
    lines = text.split("\n")
    unquoted = [bare(line) for line in lines]
    headers = headers_in(unquoted)
    if not headers:
        return Parts(_written(lines))
    first = headers[0]
    above = lines[: first.start]
    while above and (not above[-1].strip() or is_marker(above[-1]) or _RULE.fullmatch(above[-1])):
        above.pop()
    if reply or any(map(is_reply_intro, above, [*above[1:], ""], strict=False)):
        return Parts(_written(above))
    source = unquoted if is_quoted(lines[first.start]) else lines
    end = headers[1].start if len(headers) > 1 else len(lines)
    return Parts(_written(source[first.end : end]), _written(above), first)
