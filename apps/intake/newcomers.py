"""Demandeur écrit sur un bon mais absent du répertoire (recette du 22.12.2026, R01-7, R04-6,
D-751).

La régie se lit en tête d'un PDF, ou dans le nom et la signature de celui qui écrit ; un client
privé, dans un e-mail qu'il écrit lui-même. Il est proposé comme nouveau demandeur, jamais
enregistré d'office : le bureau vérifie. Rien de sûr : rien.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from apps.directory.models import RequesterKind

from . import labels
from .body import Message
from .people import CIVILITY, digits_of, numbers_in, same_name
from .places import GREETING, TYPE, address_spans, name_pattern
from .quoted import ADDRESS
from .requesters import Author, own_domain
from .words import LEGAL_FORMS, Lines, fold

HEAD_LINES = 14  # l'en-tête d'un bon : avant ses champs, dans ses premières lignes
MAX_NAME = 80
MAX_LINE = 300  # plus longue, une ligne n'est pas un nom de régie


@dataclass(frozen=True)
class Newcomer:
    """Un demandeur à ajouter au répertoire ; ``kind`` vide : au bureau de le dire."""

    name: str = ""
    kind: str = ""
    phone: str = ""
    email: str = ""


NOBODY = Newcomer()

# Régie ---------------------------------------------------------------------------------------
_REGIE = re.compile(r"(?<![a-z])(?:regies?|gerances?|immobili(?:er|ere|ers|eres))(?![a-z])")
# Mots qui ne nomment personne : « Service de gérance », « Votre régie », « Gérance immobilière ».
_COMMON = frozenset({
    "regie", "regies", "gerance", "gerances", "immobilier", "immobiliere", "immobiliers",
    "immobilieres", "service", "services", "technique", "techniques", "votre", "notre", "vos",
    "nos", "departement", "division", "agence", "societe", "gestion", "administration", "bureau",
    "office", "la", "le", "les", "de", "du", "des", "d", "l", "et", "a", "au", "aux", "en", "pour",
    "par", "immeuble", "immeubles", "location", "locations", "comptabilite", "facturation",
    "secretariat", "reception", "direction", "responsable", "gerant", "gerante", "contact", "info",
    "sinistres", "sinistre", "travaux", "equipe", "page", *LEGAL_FORMS,
})  # fmt: skip
_CUT = re.compile(
    r"[,;:|()•·<>\"]| - |\d|(?<![a-z])(?:tel|telephone|fax|natel|mobile|portable|e-?mail|www)"
    r"(?![a-z])"
)
_ADDRESSED = re.compile(r"(?:a l'attention|att\.|attn|a : |copie|cc )")
# « Régie : … », « Mandant : … » ; toute autre ligne « Mot : … » nomme quelqu'un d'autre.
_OWN_LABEL = re.compile(r"(?:regie|gerance|mandant|mandante|donneur d'ordre|demandeur) ?: ?")
_NOT_OPENING = re.compile(r"(?:merci|bonjour|cher|chere|chers|madame|monsieur|re|tr)(?![a-z])")
_WORD = re.compile(r"[^\W\d_][\w'’&.-]*|&")
_SMALL = frozenset({"de", "du", "des", "d", "la", "le", "les", "l", "et", "en", "a", "au", "&"})
_PERSON = re.compile(CIVILITY)
_WAY = re.compile(rf"{TYPE}(?:\. ?| )")
_PHONE_LINE = re.compile(r"(?<![a-z])(?:tel|telephone|centrale)(?![a-z])")
_OTHER_PHONE = re.compile(
    r"(?<![a-z])(?:fax|direct|directe|natel|mobile|portable|locataire|concierge|gerant|gerante)"
    r"(?![a-z])"
)


def _without_sites(line: str) -> str:
    """Adresses e-mail et sites remplacés par autant de « ; » : les places ne changent pas."""
    return "".join(
        ";" * len(piece) if "@" in piece or "www." in piece.lower() else piece
        for piece in re.split(r"(\s+)", line)
    )


def _regie_name(line: str, others: Iterable[re.Pattern], *, labelled: bool = False) -> str:
    """Le nom d'une régie écrit sur une ligne ; vide pour une adresse, un service, une phrase.
    ``others`` : l'entreprise à qui le bon est écrit, parfois sur la même ligne."""
    if len(line) > MAX_LINE:
        return ""
    text = _without_sites(line)
    folded = fold(text)
    if _ADDRESSED.match(folded) or _PERSON.match(folded):
        return ""
    for pattern in others:
        if match := pattern.search(folded):
            text, folded = text[: match.start()], folded[: match.start()]
    streets = address_spans(text, folded)
    position = 0
    first = ""
    for mark in (*_CUT.finditer(folded), None):
        start, end = position, mark.start() if mark else len(text)
        position = mark.end() if mark else end
        part = text[start:end].strip(" .-–")
        if not part or any(begin < end and start < stop for begin, stop in streets):
            continue
        plain = fold(part)
        words = [word for word in _WORD.findall(part) if fold(word).rstrip(".") not in _SMALL]
        named = [word for word in words if fold(word).rstrip(".") not in _COMMON]
        if _WAY.match(plain) or _NOT_OPENING.match(plain):
            continue
        written = bool(named) and all(word[:1].isupper() or word == "&" for word in words)
        if written and len(part) <= MAX_NAME:
            if _REGIE.search(plain) or labelled and _has_legal_form(plain):
                return part
            first = first or (part if _has_legal_form(plain) else "")
        elif not named and first and _REGIE.search(plain):
            return first  # « Fictif & Cie SA – Régie immobilière »
    return ""


def _has_legal_form(plain: str) -> bool:
    return any(word.strip(".") in LEGAL_FORMS for word in plain.split())


def _head(text: Lines) -> int:
    """Nombre de lignes de l'en-tête : avant le premier champ du bon ou le « Madame, Monsieur »."""
    for index, folded in enumerate(text.folded[:HEAD_LINES]):
        if labels.STRONG_FIELD.match(folded) or labels.is_data(folded) or GREETING.match(folded):
            return index
    return min(len(text.lines), HEAD_LINES)


def _phone_in(lines: Iterable[str], *, mail: bool = False) -> str:
    """Le téléphone de la régie : « Tél. … », jamais une ligne directe, un mobile ou un fax. Dans
    un e-mail, seulement en début de ligne : au milieu d'une phrase, c'est celui du locataire."""
    for line in lines:
        folded = fold(line)
        written = _PHONE_LINE.match(folded) if mail else _PHONE_LINE.search(folded)
        numbers = numbers_in(line) if written and not _OTHER_PHONE.search(folded) else []
        if numbers:
            return numbers[0]
    return ""


def _email_in(lines: Iterable[str], name: str) -> str:
    """Une adresse e-mail dont le domaine porte un mot du nom de la régie."""
    words = [word for word in re.findall(r"[a-z0-9]{4,}", fold(name)) if word not in _COMMON]
    for line in lines:
        for match in ADDRESS.finditer(line):
            domain = own_domain(match.group(0))
            if any(word in domain for word in words):
                return match.group(0).lower()
    return ""


def on_bon(text: Lines, company: str = "") -> Newcomer:
    """La régie écrite en tête d'un bon, ou derrière « Régie : » (R01-7)."""
    others = [pattern] if (pattern := name_pattern(company)) else []
    end = _head(text)
    head = text.lines[:end]
    for index, (line, folded) in enumerate(zip(text.lines, text.folded, strict=True)):
        label = _OWN_LABEL.match(folded)
        if label is None and (index >= end or labels.ANY_LABEL.match(folded)):
            continue
        name = _regie_name(line[label.end() if label else 0 :], others, labelled=bool(label))
        if name:
            below = text.lines[index:end] if index < end else [line]
            return Newcomer(
                name, RequesterKind.REGIE, _phone_in(below), _email_in([*head, line], name)
            )
    return NOBODY


def in_mail(author: Author, message: Message) -> Newcomer:
    """La régie qui a écrit l'e-mail : son nom affiché, sinon une ligne de sa signature."""
    signed = message.signature.split("\n") if message.signature else message.text.split("\n")[-6:]
    found = [(place, name) for place, line in enumerate(signed) if (name := _regie_name(line, ()))]
    name = _regie_name(author.name, ()) or (found[0][1] if found else "")
    if not name:
        return NOBODY
    phone = _phone_in(signed[found[0][0] :], mail=True) if found else ""
    return Newcomer(name, RequesterKind.REGIE, phone, author.address)


# Client privé --------------------------------------------------------------------------------
_COMPANY = re.compile(
    r"(?<![a-z])(?:sa|sarl|ag|gmbh|snc|cie|regies?|gerances?|immobili\w+|gestion|services?|"
    r"societe|entreprise|bureau|administration|secretariat|infos?|contact|compta\w*|fiduciaire|"
    r"fondation|cooperative|assurances?|hotel|restaurant|ecole|commune|ville|etat|office|groupe|"
    r"team|support|no-?reply|technique|direction|reception|commandes?|ppe|sci|association|"
    r"copropriete|locataires?|concierge|gerant|gerante)(?![a-z])"
)
# Mots de quelqu'un qui écrit pour un autre : une régie, un concierge, un collègue.
_FOR_ANOTHER = re.compile(
    r"(?<![a-z])(?:regies?|gerances?|gerante?s?|mandats?|bons? (?:de |d'|n|ci-joint|joint)|"
    r"ordres? de travail|(?:notre|nos|la|le|les|votre) locataires?|locataires? ?:|concierge|"
    r"facture a|adresse de facturation|gestionnaire)(?![a-z])"
)
# « ma cuisine », « chez moi » : il parle de chez lui.
_OWN_HOME = re.compile(
    r"(?<![a-z])(?:chez (?:moi|nous)|(?:ma|mon|mes|notre|nos) (?:nouvel(?:le)? |petite? )?"
    r"(?:cuisine|salle|douche|wc|toilettes?|evier|lavabo|robinet\w*|mitigeur|chauffe-eau|boiler|"
    r"chaudiere|chauffage|radiateurs?|maison|villa|appartement|logement|cave|buanderie|jardin|"
    r"studio|baignoire|siphon|lave-(?:linge|vaisselle)|machine|salon|chambre|garage|terrasse|"
    r"balcon|sous-sol))(?![a-z])"
)
_NAME_PART = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
MIN_WORDS, MAX_WORDS = 2, 4


def _is_person(name: str) -> bool:
    """« Ida Fictif » : deux à quatre mots avec une majuscule, aucun mot de société."""
    words = name.split()
    return (
        MIN_WORDS <= len(words) <= MAX_WORDS
        and not _COMPANY.search(fold(name))
        and all(_NAME_PART.fullmatch(word) for word in words)
        and all(word[:1].isupper() or fold(word) in _SMALL for word in words)
    )


def _signs_at_home(name: str, lines: list[str]) -> bool:
    """Son nom seul sur une ligne, son adresse juste dessous."""
    for line, below in zip(lines, lines[1:], strict=False):
        if same_name(line, name) and len(line.split()) <= MAX_WORDS + 1:
            return bool(address_spans(below, fold(below)))
    return False


def private_client(author: Author, message: Message, contact_name: str = "") -> Newcomer:
    """Un client privé qui écrit pour chez lui (R04-6) : son nom, son téléphone, son e-mail. Le
    type n'est dit que si l'e-mail le montre ; une messagerie publique seule ne le dit pas."""
    if not _is_person(author.name):
        return NOBODY
    lines = [line for line in f"{message.text}\n{message.signature}".split("\n") if line.strip()]
    folded = fold(" ".join(lines))
    if _FOR_ANOTHER.search(folded):
        return NOBODY
    other = bool(contact_name) and not same_name(contact_name, author.name)
    at_home = bool(_OWN_HOME.search(folded)) or _signs_at_home(author.name, lines)
    if other or not at_home:
        if own_domain(author.address):
            return NOBODY
        return Newcomer(author.name, "", "", author.address)
    numbers = {digits_of(number): number for line in lines for number in numbers_in(line)}
    phone = " / ".join(numbers.values()) if len(numbers) <= 2 else ""
    return Newcomer(author.name, RequesterKind.PARTICULIER, phone[:50], author.address)
