"""Contact sur place, son téléphone, l'étage et le logement lus dans un bon (spéc. 026, R4, D-444,
D-618 ; recette du 22.12.2026, D-744).

Un nom est lu en entier ou pas du tout : une moitié de nom, c'est une autre personne. Un numéro
n'est jamais celui de la régie, d'un voisin ni d'une signature.
"""

import re
from dataclasses import dataclass, replace

from apps.directory import normalize
from apps.interventions.models import ContactRole

from . import labels
from .models import ReadFrom
from .words import Lines, fold, sentences

MAX_PHONES = 50  # colonne du téléphone : un ou deux numéros, « / » entre eux
NEAR_NAME = 160  # téléphone écrit avec le contact : au plus 160 caractères après son nom
LINES_BELOW = 5  # et au plus cinq lignes plus bas, derrière un mot du téléphone
MAX_NAME_WORDS = 5
MAX_PAIR_WORDS = 9  # « Mme Alice Modèle et M. Bob Exemple » : deux personnes au même endroit
MAX_NAMES = 5  # au-delà, des noms différents : rien
MAX_PARTICLES = 3

# Nom ---------------------------------------------------------------------------------------
CIVILITY = (
    r"(?:(?:mr|mme|mlle|m)\.? et (?:mr|mme|mlle|m)(?![a-z])\.?|"
    r"(?:madame|monsieur) et (?:madame|monsieur)|(?:mmes|mme|mlle|mr)(?![a-z])\.?|mm\.|m\.|m|"
    r"madame|mademoiselle|monsieur|mesdames|messieurs|famille) "
)
_CIVILITY = re.compile(CIVILITY)
_COUPLE = re.compile(r".* et |mm|mesdames|messieurs|famille")
_CIVILITY_WORDS = frozenset({
    "m", "mr", "mm", "mme", "mmes", "mlle", "madame", "mademoiselle", "monsieur", "mesdames",
    "messieurs", "famille", "et",
})  # fmt: skip
# Mots du contact, par priorité (FR-003) : sur place, puis locataire, puis concierge ; le rôle
# suit le mot (FR-005), « contact sur place » laisse celui du formulaire.
_CONTACT_GROUPS = (
    ("", re.compile(r"\b(?:contact sur place|personne sur place|personne a contacter)(?![a-z])")),
    (
        ContactRole.OCCUPANT,
        re.compile(
            r"\b(?<!ancien )(?<!ancienne )(?:nom du locataire|locataires?(?:\(s\))?|"
            r"occupant(?:es|e|s|\(e\))?|chez)(?![a-z(])"
        ),
    ),
    (ContactRole.CONCIERGE, re.compile(r"\bconcierge(?![a-z])")),
)
TENANT_GROUP = next(
    group for group, (role, _) in enumerate(_CONTACT_GROUPS) if role == ContactRole.OCCUPANT
)
CONCIERGE_GROUP = next(
    group for group, (role, _) in enumerate(_CONTACT_GROUPS) if role == ContactRole.CONCIERGE
)
_LABEL_END = re.compile(r"(?: [a-z'-]{2,15}){0,2} ?: ?")
_BEFORE_CIVILITY = re.compile(r"[ ,-]{0,3}(?:la )?")
_NAME_STOP = re.compile(r"[,;:()\[\]<>|\"\d]|/(?![^\W\d_])|(?<![^\W\d_])/")
_TOKEN = re.compile(r"\S+")
_INITIALS = re.compile(r"(?:[^\W\d_]\.-?){1,3}")
_NAME_WORD = re.compile(r"[^\W\d_]+(?:['’/-][^\W\d_]+)*")
# Un nom ne commence jamais par ces mots (« Locataire : absent », « voir ci-dessous »).
EMPTY_WORDS = frozenset({
    "absent", "absente", "absents", "inconnu", "inconnue", "vacant", "vacante", "vide", "voir",
    "neant", "idem", "regie", "gerance", "tel", "telephone", "natel", "mobile", "portable",
    "aucun", "aucune", "nc", "non", "pas", "sans", "personne", "merci", "bonjour", "cf", "svp",
})  # fmt: skip
PHONE_WORDS = frozenset({"tel", "telephone", "telephones", "natel", "mobile", "portable", "gsm"})
# Mots d'un rôle : un nom s'arrête avant eux, comme avant un mot du téléphone (deux colonnes sur
# une même ligne, « Locataire : … Concierge : … » ; revue de recette-corrections, n° 4).
ROLE_WORDS = frozenset({
    "concierge", "locataire", "locataires", "occupant", "occupante", "contact", "proprietaire",
    "regie", "gerance", "gerant", "gerante",
})  # fmt: skip
_NAME_BREAK = PHONE_WORDS | ROLE_WORDS
# Mots de l'adresse ou du bon : ils finissent un nom, sans pouvoir le commencer (« Mme Place »).
_PLACE_BREAK = frozenset({
    "rue", "avenue", "av", "chemin", "ch", "route", "rte", "boulevard", "bd", "quai", "place",
    "promenade", "impasse", "immeuble", "batiment", "appartement", "logement", "etage", "adresse",
    "date", "delai", "probleme", "travaux", "objet", "urgent", "merci", "email", "e-mail",
})  # fmt: skip
# Petits mots qui ne sont jamais dans un nom : la phrase continue.
_FUNCTION_WORDS = frozenset({
    "a", "au", "aux", "et", "ou", "est", "en", "sur", "par", "pour", "dans", "avec", "qui", "que",
    "chez", "un", "une", "ne", "se", "sont", "ont", "sous", "car", "mais", "donc", "puis", "il",
    "elle", "ils", "nous", "vous", "on", "ce", "cet", "ici", "tout", "tous", "plus", "non", "pas",
    "son", "sa", "ses", "via", "vers", "rez", "app", "appt", "apt", "svp", "dit", "sera", "des",
})  # fmt: skip
# Mots qui suivent un nom dans une phrase : le nom est complet.
_AFTER_NAME = _FUNCTION_WORDS | frozenset({
    "absent", "absente", "afin", "annonce", "annoncent", "appelle", "apres", "atteignable",
    "attend", "attendent", "aura", "avait", "avant", "cette", "concernant", "confirme", "constate",
    "constatent", "d", "de", "demande", "demandent", "depuis", "dispose", "disponible", "doit",
    "droite", "du", "entree", "escalier", "gauche", "habite", "habitent", "indique", "informe",
    "joignable", "joignables", "jusqu'a", "jusqu'au", "l", "la", "le", "les", "n'a", "n'ont",
    "n'est", "peut", "peuvent", "porte", "possede", "present", "presente", "rappelle", "refuse",
    "s'est", "se", "signale", "signalent", "souhaite", "souhaitent", "souhaiterait", "suite",
    "travaille", "voudrait", "y", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi",
    "dimanche", "matin",
})  # fmt: skip
# Autour d'un nom sans mot du locataire (« la voisine, Mme Exemple », « M. Exemple, gérant »).
_OTHER_PERSON = re.compile(
    r"\b(?:voisine?s?|proprietaires?|gerante?s?|gestionnaire|concierge|technicien(?:ne)?|"
    r"collegue|collaborat\w+|l'attention|part de|regie|gerance|responsable|secretaire|"
    r"remplacante?|cher|chere|bonjour|salutations|directeur|directrice|architecte|entreprise|"
    r"assurance|administrat\w+)(?![a-z])"
)
_BEFORE_PERSON = 40

# Téléphone ---------------------------------------------------------------------------------
_PHONE = re.compile(
    r"(?<![\d+])(?:"
    r"(?:\+|00)41[ ./-]?(?:\(0\)[ ./-]?)?\d{2}(?:[ ./-]?\d){7}"
    r"|0\d{2}(?:[ ./-]?\d){7}"
    r"|(?:\+|00)(?!41)[1-9]\d(?:[ ./-]?\d){6,13}"
    r")(?!\d)"
)
_PHONE_WORD = r"(?:telephones?|tel|natels?|mobiles?|portables?|gsm)"
_PHONE_START = re.compile(rf"(?:n[o°] de )?{_PHONE_WORD}(?![a-z])")
_PHONE_FIELD = re.compile(rf"(?:n[o°] de )?{_PHONE_WORD}\.?(?: (?:prive|portable|mobile|fixe))? ?:")
# « Elle est joignable au … », « on peut l'appeler au … » ; jamais « me rappeler au … ».
_REACHED = re.compile(
    r"\b(?:joignables?|atteignables?|(?:l'|la |le |les |leur |lui )(?:appeler|atteindre|joindre|"
    r"rappeler|contacter|telephoner)|(?:appeler|atteindre|joindre|rappeler|contacter) "
    r"(?:la |le |les )?locataires?|(?:son|leur) (?:numero|telephone|portable|natel|mobile))"
    r"(?![a-z])[^\d+]{0,40}"
)
# Lignes de la régie, d'un bureau ou d'un fax : leurs numéros ne sont jamais ceux du contact.
_OTHER_LINE = re.compile(
    r"\b(?:regie|gerance|gerante?|gestionnaire|bureau|fax|secretariat|centrale|administration|"
    r"direct|voisine?|proprietaire|technicien|entreprise)(?![a-z])"
)
_QUALIFIER = rf"\b{_PHONE_WORD}\.?(?: (?:du|de la|de l'|des|de|d'))? ?"
_QUALIFIED = tuple(
    re.compile(_QUALIFIER + words + r"(?![a-z])")
    for words in (
        "(?:contact sur place|personne sur place|personne a contacter|contact)",
        "(?:locataires?|occupante?)",
        "concierge",
    )
)

# Étage et logement -------------------------------------------------------------------------
_FLOOR_VALUE = (
    r"(-?\d{1,2} ?(?:eme|ere|nde|er|nd|e)?\.?|rez-de-chaussee|rez de chaussee|rez-inferieur|"
    r"rez inferieur|rez-superieur|rez superieur|rez|rdc|sous-sol|sous sol|entresol|attique|"
    r"combles)(?![a-z0-9])"
)
_ORDINALS = {
    "premier": "1er", "premiere": "1er", "deuxieme": "2e", "second": "2e", "seconde": "2e",
    "troisieme": "3e", "quatrieme": "4e", "cinquieme": "5e", "sixieme": "6e", "septieme": "7e",
    "huitieme": "8e", "neuvieme": "9e", "dixieme": "10e",
}  # fmt: skip
_SIDE = r"(?:gauche|droite|milieu|centre|face|fond)"
_NTH = r"(?:(?<![a-z0-9.)])(?<![a-z0-9] )-)?\b\d{1,2} ?(?:eme|ere|nde|er|nd|e)"
_FLOORS = (
    re.compile(r"\b(?:etage|niveau) ?:? ?" + _FLOOR_VALUE),
    re.compile(rf"({_NTH})\.? etage(?![a-z])"),
    re.compile(rf"({_NTH})\.? {_SIDE}(?![a-z])"),
    re.compile(r"\b(" + "|".join(_ORDINALS) + r") etage(?![a-z])"),
    re.compile(r"\b(rez-de-chaussee|rez de chaussee)(?![a-z])"),
)
_BASEMENT = re.compile(r"(?:^|, ?)(sous-sol|sous sol)(?= ?(?:[.,;]|$))")
# « Appartement 42 », « N° d'appartement : 21 », « app. 3B » ; jamais « appartement 3 pièces »
# ni « appartement 2e étage ».
_LODGING = re.compile(
    r"\b(?:(?:n[o°]|numero) (?:de |d'|du )?(?:appartement|logement)|appartement|appart|appt|app|"
    r"apt|logement)\.? ?:? ?(?:n[o°]\.? ?)?(\d{1,4}(?:[.-]\d{1,3})?(?: ?[a-d])?)"
    r"(?![a-z0-9])(?! ?(?:/ ?\d)? ?(?:pieces?|pces?|p\b|m2|er|eme|e|chambres?))"
)
_DOOR = re.compile(r"\b(porte (?:n[o°]\.? ?)?\d{1,4}[a-d]?)(?![a-z0-9])")
_BESIDE_FLOOR = re.compile(
    rf"(?:\betage|\brez|chaussee|\b{_NTH}|\bporte|\bappartement|\blogement)\.?[ ,-]{{1,3}}"
    rf"(?:(?:a|de|au|en|cote|porte|d') ?){{0,2}}(?:la |le )?({_SIDE})(?![a-z])"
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


def _capital(word: str) -> bool:
    """« Exemple », « d'Exemple », « l'Exemple »."""
    return any(part[:1].isupper() for part in re.split(r"['’/-]", word))


def _particle(word: str) -> bool:
    """Mot court en minuscules au milieu d'un nom : « de », « van », « der », « dos », « y »."""
    plain = fold(word)
    return word.islower() and plain.isalpha() and len(plain) <= 5 and plain not in _FUNCTION_WORDS


def _name_at(line: str, folded: str, start: int, *, field: bool) -> tuple[str, int] | None:
    """Nom écrit à partir d'une position : civilité, puis 1 à 5 mots à majuscule, petits mots
    entre eux compris (« Mme Ana dos Exemple »). ``field`` : valeur d'un champ, où une suite
    en minuscules non comprise fait renoncer au nom entier (R01-3). Rend (nom, fin) ou rien."""
    civility = _CIVILITY.match(folded, start)
    if civility and civility.group(0) == "m " and line[start] != "M":
        civility = None
    first = civility.end() if civility else start
    couple = civility is not None and bool(_COUPLE.match(civility.group(0)))
    stop = _NAME_STOP.search(line, first)
    tokens = list(_TOKEN.finditer(line, first, stop.start() if stop else len(line)))
    taken: list[tuple[int, int]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        word = token.group(0)
        initials = bool(_INITIALS.fullmatch(word))
        ended = word.endswith(".") and not initials
        word = word.rstrip(".") if ended else word
        plain = fold(word).rstrip(".")
        if plain in _NAME_BREAK or (taken and plain in _PLACE_BREAK):
            break
        if plain == "et" and taken:
            if index + 1 < len(tokens):
                following = tokens[index + 1]
                if _CIVILITY.match(folded, following.start()) and following.group(0)[:1] in "MF":
                    other = _name_at(line, folded, following.start(), field=field)
                    if other is not None:
                        return " ".join(line[start : other[1]].split()), other[1]
                elif couple and _capital(following.group(0)):
                    taken.append(token.span())
                    index += 1
                    continue
            break
        if not initials and not _NAME_WORD.fullmatch(word):
            break
        if _capital(word) or (civility and not taken and not _particle(word) and len(word) > 3):
            taken.append((token.start(), token.start() + len(word)))
            index += 1
            if ended:
                break
            continue
        last = index
        while (
            last < len(tokens) and last - index < MAX_PARTICLES and _particle(tokens[last].group(0))
        ):
            last += 1
        name = tokens[last].group(0).rstrip(".") if index < last < len(tokens) else ""
        if name and _capital(name) and fold(name) not in _NAME_BREAK | _PLACE_BREAK:
            taken += [(small.start(), small.end()) for small in tokens[index:last]]
            index = last
            continue
        if plain not in _AFTER_NAME and (field or len(taken) < 2):
            return None  # « Mme Rosa fuente » : la suite n'est pas comprise, le nom non plus
        break
    if not taken or len(taken) > (MAX_PAIR_WORDS if couple else MAX_NAME_WORDS):
        return None
    if fold(line[slice(*taken[0])]) in EMPTY_WORDS | _FUNCTION_WORDS:
        return None
    return " ".join(line[start : taken[-1][1]].split()), taken[-1][1]


def _name_after(line: str, folded: str, end: int, chez: bool) -> tuple[str, int] | None:
    """Nom écrit après le mot du contact (R4) : deux-points, ou une civilité."""
    label = None if chez else _LABEL_END.match(folded, end)
    if label is not None:
        return _name_at(line, folded, label.end(), field=True)
    start = _BEFORE_CIVILITY.match(folded, end).end()
    if _CIVILITY.match(folded, start) is None:
        return None
    return _name_at(line, folded, start, field=False)


def _name_key(name: str) -> frozenset:
    return frozenset(normalize.text(name).split()) - _CIVILITY_WORDS


def same_name(one: str, other: str) -> bool:
    """Même personne écrite deux fois (« Mme Anne Exemple », « Mme Exemple »)."""
    first, second = _name_key(one), _name_key(other)
    return bool(first and second) and (first <= second or second <= first)


def same_person(one: Contact, other: Contact) -> bool:
    return same_name(one.name, other.name)


def _single(found: dict[frozenset, Contact]) -> tuple[Contact | None, bool]:
    """Le nom le plus complet d'une même personne ; deux personnes : aucune (FR-003)."""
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


def _in_group(text: Lines, group: int) -> tuple[Contact | None, bool]:
    """Contact écrit avec les mots d'un groupe, et vrai si un nom y est écrit."""
    role, pattern = _CONTACT_GROUPS[group]
    found: dict[frozenset, Contact] = {}
    for number, (line, folded) in enumerate(zip(text.lines, text.folded, strict=True)):
        for match in pattern.finditer(folded):
            named = _name_after(line, folded, match.end(), match.group(0) == "chez")
            if named and _name_key(named[0]):
                contact = Contact(named[0], role, group, number, named[1], match.start())
                found.setdefault(_name_key(contact.name), contact)
    return _single(found)


def _in_sentences(text: Lines) -> tuple[Contact | None, bool]:
    """« Le chauffe-eau de Mme Exemple », « M. et Mme Exemple, 2e étage » dans le texte d'un
    e-mail (R04-5) : la seule personne nommée avec sa civilité, qui n'est ni un voisin, ni un
    propriétaire, ni la régie, ni la personne saluée."""
    found: dict[frozenset, Contact] = {}
    for number, (line, folded) in enumerate(zip(text.lines, text.folded, strict=True)):
        position = 0
        while match := _CIVILITY.search(folded, position):
            position = match.end()
            start = match.start()
            if start and folded[start - 1].isalnum() or not line[start].isupper():
                continue
            named = _name_at(line, folded, start, field=False)
            if named is None or not _name_key(named[0]):
                continue
            position = max(position, named[1])
            before = folded[max(0, start - _BEFORE_PERSON) : start]
            # « Concierge : M. Exemple » : le mot juste avant les deux-points compte (R04-T1).
            before = re.split(r"[.;!?:]", before.rstrip(" :"))[-1]
            after = folded[named[1] : named[1] + _BEFORE_PERSON]
            role = re.match(r"[ ,(-]{1,3}(?:l'|la |le |notre |votre )?(?=[a-z])", after)
            if _OTHER_PERSON.search(before) or (role and _OTHER_PERSON.match(after, role.end())):
                continue
            if number == 0 and folded.rstrip(" ,!") == folded[start : named[1]]:
                continue  # « Monsieur Exemple, » : la personne à qui l'e-mail est écrit
            contact = Contact(named[0], ContactRole.OCCUPANT, TENANT_GROUP, number, named[1], start)
            found.setdefault(_name_key(contact.name), contact)
    return _single(found)


def main_contact(text: Lines, *, mail: bool = False) -> tuple[Contact | None, bool]:
    """Contact du groupe de mots le plus prioritaire écrit, et vrai si un contact est écrit ;
    dans le texte d'un e-mail, aussi une personne nommée avec sa civilité."""
    for group in range(len(_CONTACT_GROUPS)):
        if group == CONCIERGE_GROUP and mail:
            contact, written = _in_sentences(text)
            if written:
                return contact, True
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


# Téléphone ---------------------------------------------------------------------------------


def digits_of(value: str) -> str:
    """Chiffres d'un numéro, indicatif suisse ramené au 0 (« +41 (0)79 … » = « 079 … »)."""
    value = value.replace("(0)", "")
    digits = "".join(char for char in value if char.isdigit())
    if value.startswith("+"):
        digits = f"00{digits}"
    return f"0{digits[4:]}" if digits.startswith("0041") else digits


def phone_spans(line: str) -> list[tuple[int, int]]:
    return [match.span() for match in _PHONE.finditer(line)]


def numbers_in(line: str) -> list[str]:
    """Tous les numéros de téléphone d'une ligne, tels qu'écrits."""
    return [line[start:end] for start, end in phone_spans(line)]


def persons_at(line: str, folded: str) -> list[tuple[int, int]]:
    """Positions de « chez Mme Exemple » dans une phrase, mot « chez » compris."""
    found = []
    for match in re.finditer(r"\bchez ", folded):
        if named := _name_after(line, folded, match.end() - 1, chez=True):
            found.append((match.start(), named[1]))
    return found


def _only_numbers(line: str) -> bool:
    """Une ligne qui ne porte que des numéros de téléphone."""
    return (
        len(line) <= NEAR_NAME
        and _PHONE.search(line) is not None
        and not _PHONE.sub("", line).strip(" /;,.-")
    )


class _Phones:
    """Numéros du contact dans un texte, sans celui de la régie ni ceux d'un autre contact."""

    def __init__(self, text: Lines, contact: Contact | None, requester, others) -> None:
        self.text = text
        self.contact = contact
        self.others = others
        self.banned = ""
        if requester is not None and requester.phone:
            self.banned = digits_of(requester.phone)
        self.numbers: dict[str, str] = {}
        self.other_lines = {other.line for other in others}
        self.other_groups = {other.group for other in others}
        if contact is not None:
            # « Tél. concierge » n'est jamais au locataire, même sans concierge nommé, ni l'inverse.
            of_concierge = contact.group == CONCIERGE_GROUP
            self.other_groups.add(TENANT_GROUP if of_concierge else CONCIERGE_GROUP)

    def take(self, index: int, start: int = 0, limit: int | None = None) -> None:
        """Numéros d'une ligne, jusqu'à un mot de la régie, d'un bureau ou d'un voisin."""
        other = _OTHER_LINE.search(self.text.folded[index], start)
        if other is not None and (limit is None or other.start() < limit):
            limit = other.start()
        for match in _PHONE.finditer(self.text.lines[index], start):
            if limit is not None and match.start() > limit:
                break
            if (key := digits_of(match.group(0))) != self.banned:
                self.numbers.setdefault(key, match.group(0))

    def other_group(self, folded: str) -> bool:
        return any(_QUALIFIED[group].search(folded) for group in self.other_groups)

    def near(self) -> None:
        """Sur la ligne du contact, après son nom, puis sous elle derrière un mot du téléphone."""
        contact = self.contact
        limit = contact.end + NEAR_NAME
        for other in self.others:
            if other.line == contact.line and other.start >= contact.end:
                limit = min(limit, other.start)
        self.take(contact.line, contact.end, limit)
        told = contact.line if self.numbers else -1  # dernière ligne d'un téléphone du contact
        last = min(contact.line + 1 + LINES_BELOW, len(self.text.lines))
        for index in range(contact.line + 1, last):
            folded = self.text.folded[index]
            if index in self.other_lines or index in self.text.gaps:
                break
            if self.other_group(folded):
                continue
            if labels.PROBLEM_START.match(folded) or _other_start(folded):
                break
            if told == index - 1 and _only_numbers(self.text.lines[index]):
                self.take(index)  # le second numéro, seul sur la ligne du dessous (R01-10)
                told = index
                continue
            for begin, end in sentences(self.text.lines[index], folded):
                if _PHONE_START.match(folded, begin):
                    before = len(self.numbers)
                    self.take(index, begin, end)
                    told = index if len(self.numbers) > before else told

    def reached(self) -> None:
        """« Elle est joignable au … », sur la ligne du contact ou plus bas."""
        for index in range(self.contact.line, len(self.text.lines)):
            folded = self.text.folded[index]
            start = self.contact.end if index == self.contact.line else 0
            for match in _REACHED.finditer(folded, start):
                if _PHONE.match(self.text.lines[index], match.end()):
                    end = next(
                        end for first, end in sentences(folded, folded) if match.end() <= end
                    )
                    self.take(index, match.end(), end)

    def qualified(self, groups) -> None:
        """« Tél. locataire : … » ; une ligne qualifiée s'arrête au mot qualifié d'un autre groupe
        (« Tél. locataire : … Tél. concierge : … » ; revue de recette-corrections, n° 3)."""
        for group in groups:
            for index, folded in enumerate(self.text.folded):
                if match := _QUALIFIED[group].search(folded):
                    after = [
                        found.start()
                        for other in range(len(_QUALIFIED))
                        if other != group
                        and (found := _QUALIFIED[other].search(folded, match.end()))
                    ]
                    self.take(index, match.end(), min(after) if after else None)
            if self.numbers:
                return

    def fields(self) -> None:
        """« Téléphone : … » dans un bloc de champs de l'e-mail, sans régie juste au-dessus."""
        for index, folded in enumerate(self.text.folded):
            match = _PHONE_FIELD.match(folded)
            if match is None or self.other_group(folded):
                continue
            above = index - 1
            while above >= 0 and above + 1 not in self.text.gaps:
                if above in self.other_lines or _other_start(self.text.folded[above]):
                    break
                above -= 1
            else:
                self.take(index, match.end())


def _other_start(folded: str) -> bool:
    match = _OTHER_LINE.search(folded)
    return match is not None and (match.start() == 0 or not _PHONE_START.match(folded))


def phones_of(
    text: Lines, contact: Contact | None, requester, others=(), *, mail: bool = False
) -> list[str]:
    """Numéros du contact (R4, R04-5) : sur sa ligne, après son nom ; dessous, derrière un mot du
    téléphone ; « joignable au … » ; après un mot du téléphone qualifié par son groupe (« Tél.
    locataire »). Jamais sur une ligne de régie, de bureau ou de fax, jamais le numéro de la régie
    proposée. Sans contact : le premier groupe qualifié qui en donne ; dans un e-mail, le
    « Téléphone : » de son bloc de champs.

    ``others`` : autres contacts nommés dans ce texte (le concierge en plus du locataire,
    D-618) ; jamais leur numéro : la ligne de l'un s'arrête où l'autre commence, les lignes
    suivantes s'arrêtent à la sienne, une ligne qualifiée par son groupe n'est pas lue."""
    phones = _Phones(text, contact, requester, others)
    if contact is not None and contact.line >= 0:
        phones.near()
        if not phones.numbers:
            phones.reached()
    if contact is not None:
        groups = [contact.group]
    else:
        groups = [group for group in range(len(_QUALIFIED)) if group not in phones.other_groups]
    phones.qualified(groups)
    if mail and not phones.numbers:
        phones.fields()
    return list(phones.numbers.values())


def joined(numbers: list[str]) -> str:
    """Un ou deux numéros (fixe et mobile), « / » entre eux ; plus de deux : rien (FR-003)."""
    value = " / ".join(numbers)
    return value if len(numbers) <= 2 and len(value) <= MAX_PHONES else ""


# Étage et logement -------------------------------------------------------------------------


def written_floor(text: Lines) -> tuple[str, bool]:
    """Étage tel qu'écrit (« premier » : « 1er »), et vrai si un étage est écrit ; deux étages
    différents : rien."""
    values: dict[str, str] = {}
    # « Rue …, sous-sol. » (R04-T1) : seulement quand aucun étage n'est écrit autrement, jamais
    # au milieu d'une phrase (« cave au sous-sol inondée »).
    for patterns in (_FLOORS, (_BASEMENT,)):
        for line, folded in zip(text.lines, text.folded, strict=True):
            for pattern in patterns:
                for match in pattern.finditer(folded):
                    value = line[match.start(1) : match.end(1)].rstrip(". ")
                    value = _ORDINALS.get(fold(value), value)
                    values.setdefault(normalize.floor_key(value), value)
        if values:
            break
    if not values:
        return "", False
    return (next(iter(values.values())) if len(values) == 1 else ""), True


def written_lodging(text: Lines) -> str:
    """Logement (R01-5) : son numéro (« 42 »), sinon la porte (« porte 12 »), sinon le côté
    (« gauche ») ; deux valeurs différentes : rien."""
    for pattern in (_LODGING, _DOOR, _BESIDE_FLOOR):
        values = {
            fold(match.group(1)): line[match.start(1) : match.end(1)]
            for line, folded in zip(text.lines, text.folded, strict=True)
            for match in pattern.finditer(folded)
        }
        if values:
            return next(iter(values.values())) if len(values) == 1 else ""
    return ""


def elsewhere(contact: Contact) -> Contact:
    """Le même contact, cherché dans un autre texte : son nom n'y a pas de place."""
    return replace(contact, line=-1, end=0, start=0)


def name_spans(line: str, folded: str) -> list[tuple[int, int]]:
    """Positions des personnes nommées avec leur civilité (« Mme Exemple »), « chez » compris."""
    found = persons_at(line, folded)
    position = 0
    while match := _CIVILITY.search(folded, position):
        position = match.end()
        start = match.start()
        if (start and folded[start - 1].isalnum()) or not line[start].isupper():
            continue
        if named := _name_at(line, folded, start, field=False):
            found.append((start, named[1]))
            position = max(position, named[1])
    return found
