"""Propositions tirées d'un bon : régie, référence et adresse de l'immeuble (FR-010, FR-011,
D-173) ; contact sur place, son téléphone, l'étage et le problème (spéc. 026, D-444).

Une proposition n'est qu'un préremplissage : le bureau vérifie et corrige toujours dans le
formulaire. Le texte lu n'est jamais gardé (FR-013). Les expressions régulières n'ont pas de
répétitions imbriquées et travaillent ligne par ligne, espaces réduits, sur un texte coupé à
50 000 caractères : l'analyse reste rapide même sur un texte fabriqué exprès (R12). Le texte du
PDF passe en premier, la partie du message du corps de l'e-mail complète ce qu'il n'écrit pas
(D-447) ; en cas de doute (deux valeurs différentes), rien n'est proposé (FR-003).
"""

import re
import unicodedata
from dataclasses import dataclass

from apps.directory import normalize
from apps.directory.models import Building, Requester, RequesterKind
from apps.interventions.models import ContactRole

from .body import KEPT, clean, message_part, visible
from .models import ProposedFrom, ReadFrom, SenderMemory

MAX_TEXT = 50_000
MAX_LINE = 500
MIN_NAME = 4

# Messageries publiques : leur domaine ne désigne pas une régie (R5).
PUBLIC_DOMAINS = frozenset({
    "aol.com", "bluemail.ch", "bluewin.ch", "free.fr", "gmail.com", "gmx.ch", "gmx.com",
    "gmx.de", "gmx.net", "googlemail.com", "hispeed.ch", "hotmail.ch", "hotmail.com",
    "hotmail.fr", "icloud.com", "ik.me", "laposte.net", "live.com", "mac.com", "mail.com",
    "me.com", "msn.com", "netplus.ch", "orange.fr", "outlook.com", "outlook.fr", "pm.me",
    "proton.me", "protonmail.ch", "protonmail.com", "sunrise.ch", "swissonline.ch",
    "tutanota.com", "vtxnet.ch", "wanadoo.fr", "web.de", "yahoo.com", "yahoo.fr",
    "yandex.com",
})  # fmt: skip
# Formes juridiques en fin de nom : « Régie du Lac SA » est aussi trouvée écrite « Régie du Lac ».
LEGAL_FORMS = ("sa", "sarl", "ag", "gmbh", "snc", "cie")

_REFERENCE = re.compile(
    r"\b(?:bons? de travail|ordre de travail|n[°º] de bon|no de bon|n[°º] du bon|bon n[°º]|"
    r"bon no|ordre n[°º]|ordre no|n[°º] d['’]ordre|r[ée]f[ée]rence|r[ée]f|commande n[°º]|"
    r"commande no|bt)\.?"
    r"(?: (?:client|r[ée]gie|du bon|de l['’]ordre|de commande|interne|dossier))?"
    r"(?: ?(?:n[°º]|no|nr|num[ée]ro|#))?[ :.#-]{0,3}"
    r"([a-z0-9][a-z0-9/.-]{1,28}[a-z0-9])(?![a-z0-9/-])",
    re.IGNORECASE,
)
_STREET = re.compile(
    r"\b((?:rue|avenue|av|chemin|ch|chem|route|rte|boulevard|bd|boul|place|pl|quai|"
    r"promenade|prom|all[ée]e|impasse|imp|passage|sentier|ruelle|rampe|square|esplanade|"
    r"cours|clos|parc|voie|mont[ée]e|faubourg|fbg|cit[ée]|carrefour)\.? [^\d,;:()]{1,60}?)"
    r",? (\d{1,4}(?: ?(?:bis|ter|[a-z]))?)\b",
    re.IGNORECASE,
)
_PLACE = re.compile(
    r"(?<![\d-])(?:ch-)?([1-9]\d{3}) ([^\W\d_][\w'’.-]*(?: [^\W\d_][\w'’.-]*){0,3})", re.I
)
# NPA cherché juste après le numéro de la rue (ou au début de la ligne suivante).
PLACE_WINDOW = 60
_PLACE_STOP = frozenset({"tel", "tél", "téléphone", "telephone", "fax", "e-mail", "email",
                         "www", "case", "cp", "suisse", "switzerland"})  # fmt: skip
NEAR_WORDS = frozenset({
    "immeuble", "adresse", "lieu", "objet", "concerne", "batiment", "logement", "appartement",
})  # fmt: skip


@dataclass
class Address:
    street: str
    number: str
    postal_code: str
    city: str
    near: bool = False

    @property
    def key(self) -> str:
        return normalize.building_key(self.street, self.number, self.postal_code, self.city)


@dataclass
class Proposal:
    requester: Requester | None = None
    proposed_from: str = ""
    reference: str = ""
    address: Address | None = None
    building: Building | None = None
    contact_name: str = ""
    contact_role: str = ""
    contact_from: str = ""
    # Concierge nommé en plus du contact (demande A10, D-618) : nom, téléphone, provenance.
    concierge_name: str = ""
    concierge_phone: str = ""
    concierge_from: str = ""
    phone: str = ""
    phone_from: str = ""
    floor: str = ""
    floor_from: str = ""
    problem: str = ""
    problem_from: str = ""

    def fields(self) -> dict:
        """Valeurs des colonnes « proposed_* » et des provenances d'un bon reçu ; chaque valeur
        tient dans sa colonne (un téléphone trop long n'est pas coupé : rien n'est proposé)."""
        address = self.address
        name = self.contact_name[:200]
        phone = self.phone if len(self.phone) <= MAX_PHONES else ""
        floor = self.floor[:50]
        problem = self.problem[:KEPT]
        concierge = self.concierge_name[:200]
        concierge_phone = self.concierge_phone if len(self.concierge_phone) <= MAX_PHONES else ""
        return {
            "proposed_requester": self.requester,
            "proposed_from": self.proposed_from if self.requester else "",
            "proposed_reference": self.reference[:100],
            "proposed_street": address.street[:200] if address else "",
            "proposed_number": address.number[:20] if address else "",
            "proposed_postal_code": address.postal_code if address else "",
            "proposed_city": address.city[:100] if address else "",
            "proposed_building": self.building,
            "proposed_contact_name": name,
            "proposed_contact_role": self.contact_role if name else "",
            "contact_read_from": self.contact_from if name else "",
            "proposed_contact_phone": phone,
            "phone_read_from": self.phone_from if phone else "",
            "proposed_concierge_name": concierge,
            "proposed_concierge_phone": concierge_phone if concierge else "",
            "concierge_read_from": self.concierge_from if concierge else "",
            "proposed_floor": floor,
            "floor_read_from": self.floor_from if floor else "",
            "proposed_problem": problem,
            "problem_read_from": self.problem_from if problem else "",
        }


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


# Régie -----------------------------------------------------------------------------------


def _regies():
    return Requester.objects.filter(kind=RequesterKind.REGIE)


def _single(queryset) -> Requester | None:
    found = list(queryset.order_by("pk")[:2])
    return found[0] if len(found) == 1 else None


def _from_sender(sender: str) -> tuple[Requester | None, str]:
    if not sender or "@" not in sender:
        return None, ""
    memory = (
        SenderMemory.objects.filter(address=sender, ambiguous=False)
        .select_related("requester")
        .first()
    )
    if memory and memory.requester.kind == RequesterKind.REGIE:
        return memory.requester, ProposedFrom.SENDER
    if found := _single(_regies().filter(email__iexact=sender)):
        return found, ProposedFrom.EMAIL
    domain = sender.rsplit("@", 1)[1]
    if (
        domain
        and domain not in PUBLIC_DOMAINS
        and (found := _single(_regies().filter(email__iendswith=f"@{domain}")))
    ):
        return found, ProposedFrom.DOMAIN
    return None, ""


def _keys(name_key: str) -> set[str]:
    keys = {name_key}
    words = name_key.split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words = words[:-1]
        keys.add(" ".join(words))
    return {key for key in keys if len(key) >= MIN_NAME}


def _from_text(text: str) -> Requester | None:
    """Nom normalisé d'une régie du répertoire trouvé dans le texte, le plus long d'abord."""
    haystack = f" {normalize.text(text[:MAX_TEXT])} "
    if haystack.isspace():
        return None
    best: tuple[int, int] | None = None  # (longueur, régie)
    tie = False
    for pk, name_key in _regies().values_list("pk", "name_key"):
        for key in _keys(name_key):
            if f" {key} " not in haystack:
                continue
            if best is None or len(key) > best[0]:
                best, tie = (len(key), pk), False
            elif len(key) == best[0] and pk != best[1]:
                tie = True
    if best is None or tie:
        return None
    return Requester.objects.get(pk=best[1])


# Référence -------------------------------------------------------------------------------


def reference_in(lines: list[str]) -> str:
    for line in lines:
        for match in _REFERENCE.finditer(line):
            token = match.group(1)
            if any(char.isdigit() for char in token):
                return token
    return ""


# Adresse ---------------------------------------------------------------------------------


def _place(text: str) -> tuple[str, str] | None:
    match = _PLACE.search(text)
    if match is None:
        return None
    words = []
    for word in match.group(2).split():
        if normalize.text(word) in _PLACE_STOP or word.casefold() in _PLACE_STOP:
            break
        words.append(word)
    city = " ".join(words).strip(" .,-")
    return (match.group(1), city) if city else None


def addresses_in(lines: list[str]) -> list[Address]:
    """Adresses suisses « <voie> <nom> <numéro> », NPA et localité sur la ligne ou la suivante."""
    found = []
    for index, line in enumerate(lines):
        for match in _STREET.finditer(line):
            place = _place(line[match.end() : match.end() + PLACE_WINDOW])
            if place is None and index + 1 < len(lines):
                place = _place(lines[index + 1][:PLACE_WINDOW])
            if place is None:
                continue
            nearby = normalize.text(" ".join(lines[max(0, index - 1) : index + 1])).split()
            found.append(
                Address(
                    street=" ".join(match.group(1).split()).strip(" ,"),
                    number=match.group(2).replace(" ", ""),
                    postal_code=place[0],
                    city=place[1],
                    near=bool(NEAR_WORDS.intersection(nearby)),
                )
            )
    return found


def _requester_keys(requester: Requester | None) -> set[str]:
    if requester is None or not requester.address:
        return set()
    return {address.key for address in addresses_in(lines_of(requester.address))}


def choose_address(addresses: list[Address], requester: Requester | None) -> Address | None:
    """L'adresse de l'immeuble avant celle de la régie (FR-011) : d'abord près des mots
    « immeuble », « adresse », « objet »… ; jamais l'adresse de la régie proposée."""
    excluded = _requester_keys(requester)
    candidates = [address for address in addresses if address.key not in excluded]
    near = [address for address in candidates if address.near]
    return (near or candidates or [None])[0]


# Contact sur place, téléphone, étage et problème (spéc. 026, R4) ---------------------------

MAX_PHONES = 50  # colonne du téléphone : un ou deux numéros, « / » entre eux
NEAR_NAME = 80  # téléphone écrit avec le contact : au plus 80 caractères après son nom
MAX_NAME_WORDS = 5
PASSAGE_LINES = 12  # un passage « Problème : » : 12 lignes, 2 000 caractères au plus
PASSAGE_CHARS = 2000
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

_PROBLEM_LABEL = re.compile(
    r"(?:[-*•] ?)?(?:description du probleme|description|probleme|travaux a effectuer|"
    r"nature des travaux|travaux|motif|defaut|derangement|panne|constat)"
    r"(?: [a-z'’]{1,15}){0,3} ?: ?"
)
_ANY_LABEL = re.compile(r"[a-z][a-z'’ -]{0,30}:(?: |$)")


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


@dataclass(frozen=True)
class _Lines:
    """Lignes d'un texte et leur forme pliée (mêmes positions)."""

    lines: list[str]
    folded: list[str]

    @classmethod
    def of(cls, lines: list[str]) -> _Lines:
        return cls(lines, [fold(line) for line in lines])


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


def _same(one: Contact, other: Contact) -> bool:
    """Même personne écrite deux fois (« Mme Anne Exemple », « Mme Exemple »)."""
    first, second = _name_key(one.name), _name_key(other.name)
    return bool(first and second) and (first <= second or second <= first)


def _in_group(text: _Lines, group: int) -> tuple[Contact | None, bool]:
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
        not _same(one, other) for index, one in enumerate(names) for other in names[index + 1 :]
    ):
        return None, True
    return max(names, key=lambda contact: len(_name_key(contact.name))), True


def _contact(text: _Lines) -> tuple[Contact | None, bool]:
    """Contact du groupe de mots le plus prioritaire écrit, et vrai si un contact est écrit."""
    for group in range(len(_CONTACT_GROUPS)):
        contact, written = _in_group(text, group)
        if written:
            return contact, True
    return None, False


def _concierge(pdf: _Lines, mail: _Lines, contact: Contact | None) -> tuple[Contact | None, str]:
    """Concierge nommé en plus du contact retenu (demande A10, D-618) : celui du PDF, sinon
    celui du corps si le PDF n'en écrit aucun. Rien si le contact est déjà le concierge, si
    c'est la même personne, ou si deux concierges différents sont écrits (R5)."""
    if contact is not None and contact.group == CONCIERGE_GROUP:
        return None, ""
    for text, source in ((pdf, ReadFrom.PDF), (mail, ReadFrom.EMAIL)):
        concierge, written = _in_group(text, CONCIERGE_GROUP)
        if not written:
            continue
        if concierge is None or (contact is not None and _same(concierge, contact)):
            return None, ""
        return concierge, source
    return None, ""


def contact_in(lines: list[str]) -> Contact | None:
    """Contact sur place, locataire ou concierge écrit clairement, sinon rien (R4)."""
    return _contact(_Lines.of(lines))[0]


def _digits(value: str) -> str:
    """Chiffres d'un numéro, indicatif suisse ramené au 0 (« +41 (0)79 … » = « 079 … »)."""
    value = value.replace("(0)", "")
    digits = "".join(char for char in value if char.isdigit())
    if value.startswith("+"):
        digits = f"00{digits}"
    return f"0{digits[4:]}" if digits.startswith("0041") else digits


def _phones(text: _Lines, contact: Contact | None, requester, others=()) -> list[str]:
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


def _joined(numbers: list[str]) -> str:
    """Un ou deux numéros (fixe et mobile), « / » entre eux ; plus de deux : rien (FR-003)."""
    value = " / ".join(numbers)
    return value if len(numbers) <= 2 and len(value) <= MAX_PHONES else ""


def phones_in(lines: list[str], contact: Contact | None, requester=None) -> str:
    return _joined(_phones(_Lines.of(lines), contact, requester))


def _floor_key(value: str) -> str:
    plain = fold(value).rstrip(". ")
    return _ORDINALS.get(plain) or normalize.floor_key(plain)


def _floor(text: _Lines) -> tuple[str, bool]:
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
    return _floor(_Lines.of(lines))[0]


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


# Ensemble --------------------------------------------------------------------------------


def propose(text: str, sender: str = "", body: str = "") -> Proposal:
    """Propositions d'un bon : texte du PDF d'abord, partie du message du corps ensuite.

    Régie (expéditeur retenu, adresse, domaine, nom lu), référence et adresse (spéc. 009) ;
    contact sur place, téléphone, étage et problème avec leur provenance (spéc. 026). Le corps
    n'est donné que pour un e-mail qui n'apporte que ce bon (D-447, D-449)."""
    message = message_part(clean(body, MAX_TEXT)[0]) if body else ""
    lines, message_lines = lines_of(text), lines_of(message)
    requester, provenance = _from_sender(sender)
    if requester is None:
        for source, source_lines in ((text, lines), (message, message_lines)):
            if source_lines and (requester := _from_text(source)):
                provenance = ProposedFrom.TEXT
                break
    proposal = Proposal(requester=requester, proposed_from=provenance)
    proposal.reference = reference_in(lines) or reference_in(message_lines)
    proposal.address = choose_address(addresses_in(lines), requester) or choose_address(
        addresses_in(message_lines), requester
    )
    if proposal.address:
        proposal.building = Building.objects.filter(normalized_key=proposal.address.key).first()
    _read_four(proposal, _Lines.of(lines), _Lines.of(message_lines), requester)
    proposal.problem, proposal.problem_from = problem_in(text), ReadFrom.PDF
    if not proposal.problem:
        proposal.problem, proposal.problem_from = problem_in(message), ReadFrom.EMAIL
    return proposal


def _read_four(proposal: Proposal, pdf: _Lines, mail: _Lines, requester) -> None:
    """Contact, téléphone et étage : ceux du PDF ; ceux du corps pour ce que le PDF n'écrit
    pas du tout (une valeur douteuse du PDF n'est pas complétée, R5)."""
    contact, written = _contact(pdf)
    mail_contact, _ = _contact(mail)
    chosen, source = (contact, ReadFrom.PDF) if written else (mail_contact, ReadFrom.EMAIL)
    if chosen is not None:
        proposal.contact_name, proposal.contact_role = chosen.name, chosen.role
        proposal.contact_from = source
    concierge, concierge_from = _concierge(pdf, mail, chosen)
    in_pdf = (concierge,) if concierge is not None and concierge_from == ReadFrom.PDF else ()
    in_mail = (concierge,) if concierge is not None and concierge_from == ReadFrom.EMAIL else ()
    if concierge is not None:
        text = pdf if in_pdf else mail
        # L'autre contact lu dans le même texte que le concierge, même s'il n'est pas celui
        # qu'on propose : jamais son numéro (revue de recette-corrections, n° 2).
        other = contact if concierge_from == ReadFrom.PDF else mail_contact
        beside = (other,) if other is not None and not _same(other, concierge) else ()
        proposal.concierge_name, proposal.concierge_from = concierge.name, concierge_from
        proposal.concierge_phone = _joined(_phones(text, concierge, requester, beside))
    numbers, source = _phones(pdf, contact, requester, in_pdf), ReadFrom.PDF
    if not numbers and mail.lines:
        allowed, holder = _body_phone_holder(contact, written, mail_contact)
        if allowed:
            numbers, source = _phones(mail, holder, requester, in_mail), ReadFrom.EMAIL
    if phone := _joined(numbers):
        proposal.phone, proposal.phone_from = phone, source
    floor, written = _floor(pdf)
    source = ReadFrom.PDF
    if not written:
        floor, source = _floor(mail)[0], ReadFrom.EMAIL
    if floor:
        proposal.floor, proposal.floor_from = floor, source


def _body_phone_holder(contact, written: bool, mail_contact) -> tuple[bool, Contact | None]:
    """Contact dont le téléphone peut venir du corps : celui du corps si le PDF n'en écrit pas
    ou écrit le même ; celui du PDF (son groupe de mots) si le corps n'en nomme pas ; jamais le
    téléphone d'un autre contact ni d'un contact douteux (R5)."""
    if not written:
        return True, mail_contact
    if contact is None:
        return False, None
    if mail_contact is None:
        return True, Contact(contact.name, contact.role, contact.group)
    return _same(contact, mail_contact), mail_contact
