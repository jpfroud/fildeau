"""Contact sur place, son téléphone et l'étage lus dans un bon (spéc. 026, R4, D-444, D-618)."""

import re
from dataclasses import dataclass

from apps.directory import normalize
from apps.interventions.models import ContactRole

from .models import ReadFrom
from .words import Lines, fold

MAX_PHONES = 50  # colonne du téléphone : un ou deux numéros, « / » entre eux
NEAR_NAME = 80  # téléphone écrit avec le contact : au plus 80 caractères après son nom
MAX_NAME_WORDS = 5
MAX_NAMES = 5  # au-delà, des noms différents : rien

_CIVILITY = re.compile(r"(?:m\. et mme|mme|mlle|madame|mademoiselle|monsieur|famille|m\.) ")
_CIVILITY_WORDS = frozenset(
    {"m", "mme", "mlle", "madame", "mademoiselle", "monsieur", "famille", "et"}
)
# Mots du contact, par priorité (FR-003) : sur place, puis locataire, puis concierge ; le rôle
# suit le mot (FR-005), « contact sur place » laisse celui du formulaire.
_CONTACT_GROUPS = (
    ("", re.compile(r"\b(?:contact sur place|personne sur place|personne a contacter)(?![a-z])")),
    (
        ContactRole.OCCUPANT,
        re.compile(r"\b(?:nom du locataire|locataire|occupant(?:e|\(e\))?|chez)(?![a-z(])"),
    ),
    (ContactRole.CONCIERGE, re.compile(r"\bconcierge(?![a-z])")),
)
CONCIERGE_GROUP = next(
    group for group, (role, _) in enumerate(_CONTACT_GROUPS) if role == ContactRole.CONCIERGE
)
_LABEL_END = re.compile(r"(?: [a-z'-]{2,15}){0,2} ?: ?")
_BEFORE_CIVILITY = re.compile(r"[ ,]{0,3}")
_NAME_STOP = re.compile(r"[,;:()\[\]<>/|\"\d]")
_TOKEN = re.compile(r"\S+")
_NAME_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*|[^\W\d_]\.")
PARTICLES = frozenset({"de", "du", "des", "van", "von", "da", "di", "del", "della", "le", "la"})
# Un nom ne commence jamais par ces mots (« Locataire : absent », « voir ci-dessous »).
EMPTY_WORDS = frozenset({
    "absent", "absente", "absents", "inconnu", "inconnue", "vacant", "vacante", "voir",
    "neant", "idem", "regie", "gerance", "tel", "telephone", "natel", "mobile", "portable",
    "aucun", "aucune", "nc", "non", "pas", "sans", "personne", "merci", "bonjour", "cf",
})  # fmt: skip
PHONE_WORDS = frozenset({"tel", "telephone", "natel", "mobile", "portable"})
# Mots d'un rôle : un nom s'arrête avant eux, comme avant un mot du téléphone (deux colonnes sur
# une même ligne, « Locataire : … Concierge : … » ; revue de recette-corrections, n° 4).
ROLE_WORDS = frozenset({"concierge", "locataire", "occupant", "occupante", "contact"})
_NAME_BREAK = PHONE_WORDS | ROLE_WORDS

_PHONE = re.compile(
    r"(?<![\d+])(?:"
    r"(?:\+|00)41[ ./-]?(?:\(0\)[ ./-]?)?\d{2}(?:[ ./-]?\d){7}"
    r"|0\d{2}(?:[ ./-]?\d){7}"
    r"|(?:\+|00)(?!41)[1-9]\d(?:[ ./-]?\d){6,13}"
    r")(?!\d)"
)
_PHONE_START = re.compile(r"(?:tel|telephone|natel|mobile|portable)(?![a-z])")
# Lignes de la régie, d'un bureau ou d'un fax : leurs numéros ne sont jamais ceux du contact.
_OTHER_LINE = re.compile(
    r"\b(?:regie|gerance|bureau|fax|secretariat|centrale|administration)(?![a-z])"
)
_QUALIFIER = r"\b(?:tel|telephone|natel|mobile|portable)\.?(?: (?:du|de la|de l'|des|de|d'))? ?"
_QUALIFIED = tuple(
    re.compile(_QUALIFIER + words + r"(?![a-z])")
    for words in (
        "(?:contact sur place|personne sur place|personne a contacter|contact)",
        "(?:locataire|occupante?)",
        "concierge",
    )
)

_FLOOR_VALUE = (
    r"(\d{1,2} ?(?:eme|ere|nde|er|nd|e)?\.?|rez-de-chaussee|rez de chaussee|rez-inferieur|"
    r"rez inferieur|rez-superieur|rez superieur|rez|rdc|sous-sol|sous sol|entresol|attique|"
    r"combles)(?![a-z0-9])"
)
_ORDINALS = {
    "premier": "1", "premiere": "1", "deuxieme": "2", "second": "2", "seconde": "2",
    "troisieme": "3", "quatrieme": "4", "cinquieme": "5", "sixieme": "6", "septieme": "7",
    "huitieme": "8", "neuvieme": "9", "dixieme": "10",
}  # fmt: skip
_FLOORS = (
    re.compile(r"\betage ?:? ?" + _FLOOR_VALUE),
    re.compile(r"\b(\d{1,2} ?(?:eme|ere|nde|er|nd|e))\.? etage(?![a-z])"),
    re.compile(r"\b(" + "|".join(_ORDINALS) + r") etage(?![a-z])"),
    re.compile(r"\b(rez-de-chaussee|rez de chaussee)(?![a-z])"),
)


@dataclass(frozen=True)
class Contact:
    """Contact lu : nom tel qu'écrit, rôle (vide : celui du formulaire), groupe de mots, ligne
    et fin du nom dans cette ligne (-1 : contact d'un autre texte), début de son mot."""

    name: str
    role: str
    group: int
    line: int = -1
    end: int = 0
    start: int = 0


def _name_after(line: str, folded: str, end: int, chez: bool) -> tuple[str, int] | None:
    """Nom écrit après le mot du contact (R4) : deux-points ou civilité, puis 1 à 5 mots de
    lettres ; sans civilité, chacun avec une majuscule. Rend (nom, fin du nom) ou rien."""
    label = None if chez else _LABEL_END.match(folded, end)
    start = label.end() if label else _BEFORE_CIVILITY.match(folded, end).end()
    civility = _CIVILITY.match(folded, start)
    if civility is None and label is None:
        return None
    first = civility.end() if civility else start
    stop = _NAME_STOP.search(line, first)
    tokens = list(_TOKEN.finditer(line, first, stop.start() if stop else len(line)))
    taken: list[tuple[int, int]] = []
    for index, token in enumerate(tokens):
        word = token.group(0)
        if fold(word).rstrip(".") in _NAME_BREAK:
            break
        sentence_end = word.endswith(".") and len(word) > 2
        word = word[:-1] if sentence_end else word
        if not _NAME_WORD.fullmatch(word):
            break
        following = tokens[index + 1].group(0) if index + 1 < len(tokens) else ""
        if (
            word[0].isupper()
            or (civility and not taken)
            or (fold(word) in PARTICLES and following[:1].isupper())
        ):
            taken.append((token.start(), token.start() + len(word)))
        else:
            break
        if sentence_end:
            break
    if not taken or len(taken) > MAX_NAME_WORDS:
        return None
    if fold(line[taken[0][0] : taken[0][1]]) in EMPTY_WORDS:
        return None
    return " ".join(line[start : taken[-1][1]].split()), taken[-1][1]


def _name_key(name: str) -> frozenset:
    return frozenset(normalize.text(name).split()) - _CIVILITY_WORDS


def same_person(one: Contact, other: Contact) -> bool:
    """Même personne écrite deux fois (« Mme Anne Exemple », « Mme Exemple »)."""
    first, second = _name_key(one.name), _name_key(other.name)
    return bool(first and second) and (first <= second or second <= first)


def _in_group(text: Lines, group: int) -> tuple[Contact | None, bool]:
    """Contact écrit avec les mots d'un groupe, et vrai si un nom y est écrit ; deux noms
    différents dans ce groupe : aucun contact (FR-003)."""
    role, pattern = _CONTACT_GROUPS[group]
    found: dict[frozenset, Contact] = {}
    for number, (line, folded) in enumerate(zip(text.lines, text.folded, strict=True)):
        for match in pattern.finditer(folded):
            named = _name_after(line, folded, match.end(), match.group(0) == "chez")
            if named and _name_key(named[0]):
                contact = Contact(named[0], role, group, number, named[1], match.start())
                found.setdefault(_name_key(contact.name), contact)
    if not found:
        return None, False
    names = list(found.values())
    if len(names) > MAX_NAMES or any(
        not same_person(one, other)
        for index, one in enumerate(names)
        for other in names[index + 1 :]
    ):
        return None, True
    return max(names, key=lambda contact: len(_name_key(contact.name))), True


def main_contact(text: Lines) -> tuple[Contact | None, bool]:
    """Contact du groupe de mots le plus prioritaire écrit, et vrai si un contact est écrit."""
    for group in range(len(_CONTACT_GROUPS)):
        contact, written = _in_group(text, group)
        if written:
            return contact, True
    return None, False


def concierge_beside(
    pdf: Lines, mail: Lines, contact: Contact | None
) -> tuple[Contact | None, str]:
    """Concierge nommé en plus du contact retenu (demande A10, D-618) : celui du PDF, sinon
    celui du corps si le PDF n'en écrit aucun. Rien si le contact est déjà le concierge, si
    c'est la même personne, ou si deux concierges différents sont écrits (R5)."""
    if contact is not None and contact.group == CONCIERGE_GROUP:
        return None, ""
    for text, source in ((pdf, ReadFrom.PDF), (mail, ReadFrom.EMAIL)):
        concierge, written = _in_group(text, CONCIERGE_GROUP)
        if not written:
            continue
        if concierge is None or (contact is not None and same_person(concierge, contact)):
            return None, ""
        return concierge, source
    return None, ""


def contact_in(lines: list[str]) -> Contact | None:
    """Contact sur place, locataire ou concierge écrit clairement, sinon rien (R4)."""
    return main_contact(Lines.of(lines))[0]


def _digits(value: str) -> str:
    """Chiffres d'un numéro, indicatif suisse ramené au 0 (« +41 (0)79 … » = « 079 … »)."""
    value = value.replace("(0)", "")
    digits = "".join(char for char in value if char.isdigit())
    if value.startswith("+"):
        digits = f"00{digits}"
    return f"0{digits[4:]}" if digits.startswith("0041") else digits


def phones_of(text: Lines, contact: Contact | None, requester, others=()) -> list[str]:
    """Numéros du contact (R4) : sur sa ligne, après son nom ; sur l'une des deux lignes
    suivantes qui commence par un mot du téléphone ; après un mot du téléphone qualifié par son
    groupe (« Tél. locataire »). Jamais sur une ligne de régie, de bureau ou de fax, jamais le
    numéro de la régie proposée. Sans contact : le premier groupe qualifié qui en donne.

    ``others`` : autres contacts nommés dans ce texte (le concierge en plus du locataire,
    D-618) ; jamais leur numéro : la ligne de l'un s'arrête où l'autre commence, les lignes
    suivantes s'arrêtent à la sienne, une ligne qualifiée par son groupe n'est pas lue."""
    banned = _digits(requester.phone) if requester is not None and requester.phone else ""
    numbers: dict[str, str] = {}
    other_lines = {other.line for other in others}
    other_groups = {other.group for other in others}

    def take(index: int, start: int = 0, limit: int | None = None) -> None:
        if _OTHER_LINE.search(text.folded[index]):
            return
        for match in _PHONE.finditer(text.lines[index], start):
            if limit is not None and match.start() > limit:
                break
            if (key := _digits(match.group(0))) != banned:
                numbers.setdefault(key, match.group(0))

    if contact is not None and contact.line >= 0:
        limit = contact.end + NEAR_NAME
        for other in others:
            if other.line == contact.line and other.start >= contact.end:
                limit = min(limit, other.start)
        take(contact.line, contact.end, limit)
        for index in range(contact.line + 1, min(contact.line + 3, len(text.lines))):
            if index in other_lines:
                break
            folded = text.folded[index]
            if _PHONE_START.match(folded) and not any(
                _QUALIFIED[group].search(folded) for group in other_groups
            ):
                take(index)
    if contact is not None:
        groups = [contact.group]
    else:
        groups = [group for group in range(len(_QUALIFIED)) if group not in other_groups]
    for group in groups:
        for index, folded in enumerate(text.folded):
            if match := _QUALIFIED[group].search(folded):
                # Une ligne qualifiée s'arrête au mot qualifié d'un autre groupe (« Tél.
                # locataire : … Tél. concierge : … » ; revue de recette-corrections, n° 3).
                after = [
                    found.start()
                    for other in range(len(_QUALIFIED))
                    if other != group and (found := _QUALIFIED[other].search(folded, match.end()))
                ]
                take(index, match.end(), min(after) if after else None)
        if numbers:
            break
    return list(numbers.values())


def joined(numbers: list[str]) -> str:
    """Un ou deux numéros (fixe et mobile), « / » entre eux ; plus de deux : rien (FR-003)."""
    value = " / ".join(numbers)
    return value if len(numbers) <= 2 and len(value) <= MAX_PHONES else ""


def phones_in(lines: list[str], contact: Contact | None, requester=None) -> str:
    return joined(phones_of(Lines.of(lines), contact, requester))


def _floor_key(value: str) -> str:
    plain = fold(value).rstrip(". ")
    return _ORDINALS.get(plain) or normalize.floor_key(plain)


def written_floor(text: Lines) -> tuple[str, bool]:
    """Étage tel qu'écrit, et vrai si un étage est écrit ; deux étages différents : rien."""
    values: dict[str, str] = {}
    for line, folded in zip(text.lines, text.folded, strict=True):
        for pattern in _FLOORS:
            for match in pattern.finditer(folded):
                value = line[match.start(1) : match.end(1)].rstrip(". ")
                values.setdefault(_floor_key(value), value)
    if not values:
        return "", False
    return (next(iter(values.values())) if len(values) == 1 else ""), True


def floor_in(lines: list[str]) -> str:
    """« Étage : 3e », « 3e étage », « deuxième étage », « rez-de-chaussée » (R4)."""
    return written_floor(Lines.of(lines))[0]
