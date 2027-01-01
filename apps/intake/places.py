"""Adresse des travaux lue dans un bon (FR-011, D-173 ; recette du 22.12.2026, D-742, D-745).

Un bon porte souvent plusieurs adresses : celle de la régie, celle de l'entreprise à qui il est
écrit, celle de la facture, celle du propriétaire. Une adresse fausse envoie un ouvrier au mauvais
endroit : chaque adresse est donc rangée par le mot qui la nomme (« Immeuble », « chez », « Facture
à »…), le plus proche avant elle, sur sa ligne ou les quatre du dessus. Dans le doute, rien n'est
rempli et chacune est proposée en un toucher.
"""

import re
from dataclasses import dataclass, replace

from apps.directory import normalize

from .body import is_politeness
from .words import LEGAL_FORMS, MIN_NAME, Lines, fold, lines_of, sentences

# Rue et numéro ---------------------------------------------------------------------------
TYPE = (
    r"(?:grand[ '-]?rue|rue|avenue|ave|av|chemin|chem|ch|route|rte|boulevard|boul|bld|bd|place|pl|"
    r"quai|promenade|prom|allee|impasse|imp|passage|sentier|ruelle|rampe|square|esplanade|cours|"
    r"clos|parc|voie|montee|faubourg|fbg|cite|carrefour|rond-point|terrasse|plateau)"
)
_MONTH = r"(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)"
_DATE = rf"\d{{1,2}}(?:er)?[ -]{_MONTH}(?![a-z])"
# Nom de la voie, sans chiffre sauf une date (« rue du 31-Décembre ») : 60 signes au plus.
_WAY = rf"\b{TYPE}(?:\. ?| )(?:[^\d,;:()]|(?<=[ -]){_DATE}){{1,60}}?"
_STREET = re.compile(rf"({_WAY}),? ?(?=\d)(?!{_DATE})")
_GRAND_RUE = re.compile(r"\b(grand[ '-]?rue),? (?=\d)")
# « 14, chemin du Modèle – 1090 … », « au 42 rue du Courriel à … » : le numéro d'abord.
_NUMBER_FIRST = re.compile(
    rf"(?<![\d.,/'-])(?<!\d )(\d{{1,3}}(?:[a-z]| ?(?:bis|ter|quater))?),? ({_WAY})"
    r"(?=$|[,;(]| -|\. |\.$| a (?=[a-z])| [1-9]\d{3} )"
)
# « 12 », « 12bis », « 24 A », puis « 12-14 », « 16/18 », « 12 et 14 ».
_FIRST_NUMBER = re.compile(
    r"(\d{1,4})(?:[a-z](?![a-z0-9'])| ?(?:bis|ter|quater)(?![a-z])|"
    r" [a-f](?=$|[,;)]| -| \d{4} |\. |\.$))?(?![a-z0-9])"
)
_NEXT_NUMBER = re.compile(r"(?: ?[-/] ?| et )(\d{1,3})[a-z]?(?![a-z0-9'.])")
# Un étage, un nombre de pièces, une date ou une durée n'est pas un numéro de rue.
_UNIT = re.compile(
    rf" ?(?:(?:er|ere|e|eme|nd|nde)?\.? ?etages?|pieces?|pces?|heures?|h|jours?|{_MONTH})(?![a-z])"
)
_INNER_TYPE = re.compile(rf"(?<=[ '-]){TYPE}(?:\. ?| )")
_ARTICLE_BEFORE = re.compile(r"(?:\b(?:du|de|des|la|le|les|au|aux)[ -]|\b[dl]'|-)$")
# Mots qui commencent comme une voie sans en être une.
_NOT_A_WAY = re.compile(
    r"places? de (?:parc|stationnement|parking|jeux?|travail)\b|parc (?:immobilier|de )|"
    r"chemin de fer\b|cours (?:d'|de (?:route|travaux|bail)\b)|voie (?:publique|d')|"
    r"passage (?:du |de l'|d'un )(?:technicien|plombier|monteur|ouvrier)"
)
_SMALL_WORDS = frozenset({
    "a", "au", "aux", "d", "de", "des", "du", "en", "et", "l", "la", "le", "les", "sous", "sur",
})  # fmt: skip

# NPA et localité --------------------------------------------------------------------------
_POSTAL = re.compile(r"(?:^|(?<=[ ,;(-]))(?:ch ?- ?)?([1-9]\d{3}) (?=[a-z])")
_MONTH_BEFORE = re.compile(rf"{_MONTH}\.? $")
# NPA cherché juste après le numéro de la rue, sinon au début des lignes suivantes.
PLACE_WINDOW = 60
_POSTAL_LABEL = re.compile(
    r"(?:npa|code postal|localite|ville|lieu)"
    r"(?: ?[/,&-]? ?(?:et )?(?:npa|localite|ville|lieu))? ?:? "
)
_BETWEEN = re.compile(
    r"(?:case postale|cp|c/o|entree|escalier|allee|batiment|appartement|etage|"
    r"\d{1,2} ?(?:e|er|eme) etage)(?![a-z])"
)
_CITY_END = re.compile(r"[,;:()\[\]/|!?\"«»]| -")
_CITY_LINKS = frozenset({"la", "le", "les", "de", "du", "des", "sur", "sous", "en", "et"})
# Premiers mots d'une localité en plusieurs mots (« Le Grand-Saconnex », « Petit Lancy »).
_CITY_OPENERS = frozenset({
    "le", "la", "les", "grand", "grande", "petit", "petite", "haut", "haute", "bas", "basse",
    "saint", "sainte", "st", "ste", "plan", "chene", "mont", "tour", "croix", "vieux", "villars",
    "bourg", "val", "aire", "crans",
})  # fmt: skip
_NOT_A_CITY = frozenset({
    "m", "mm", "mme", "mmes", "mr", "mlle", "madame", "monsieur", "famille", "chez", "tel", "fax",
    "telephone", "natel", "mobile", "portable", "email", "e-mail", "www", "case", "cp", "suisse",
    "switzerland", "etage", "rez", "locataire", "concierge", "immeuble", "batiment", "appartement",
    "contact", "proprietaire", "regie", "gerance", "probleme", "travaux", "objet", "concerne",
    "adresse", "date", "delai", "ref", "reference", "bon", "ordre", "urgent", "merci", "litres",
    "watts", "francs", "fr", "chf", "kg", "exemplaires", "heures", "pieces",
})  # fmt: skip

# À qui est l'adresse ------------------------------------------------------------------------
EXCLUDED, DOUBT, FREE, NAMED, PLACE = range(5)
_OF = r"(?:(?:de|du|des|d') ?(?:l'|la )?)"
_OWNERS = re.compile(
    r"\b(?:"
    r"(?P<other>adresse (?:de |d'|pour (?:la )?)?(?:facturation|facture|correspondance|envoi)|"
    r"adresse postale|(?:a )?factur\w*|correspondance|proprietaires?|bailleur\w*|mandante?s?|"
    r"maitre (?:de l'|d')ouvrage|a l'attention|att\.|attn|destinataire|mandataire|entreprise|"
    r"fournisseur|prestataire|sous-traitant|regies?|gerances?|gerante?s?|immobili\w+|fiduciaire|"
    r"service technique|siege social|case postale|administration|payeur|debiteur|expediteur|"
    r"ancien(?:ne)? (?:locataire|adresse)|nouvelle adresse|assurance|architecte|syndic)|"
    rf"(?P<tenant>(?:adresse|nom(?: et prenom)?) ?{_OF}?locataires?|locataires?|"
    r"occupant(?:es?|s|\(e\))?|chez|habitante?s?|contact sur place|personne sur place)|"
    rf"(?P<place>adresse {_OF}(?:travaux|intervention|immeuble|chantier|execution|batiment|objet|"
    rf"logement|appartement)|lieux?(?: {_OF}(?:travaux|intervention|chantier|execution))?|"
    r"immeubles?|batiments?|chantier|objet loue|logement|appartement|situation|localisation|"
    r"emplacement|residence|villa)|"
    r"(?P<doubt>concierges?|gardien(?:ne)?s?|voisine?s?|clients?|livraison|cles?)|"
    r"(?P<weak>adresse|objet|concerne|concernant|sise?|situee?s?)"
    r")(?![a-z])"
)
_RANKS = {"other": EXCLUDED, "doubt": DOUBT, "tenant": NAMED, "weak": NAMED, "place": PLACE}
LINES_ABOVE = 4
# Début du bon lui-même : au-dessus, sans autre mot, c'est l'en-tête (la régie, l'entreprise).
_TITLE = re.compile(
    r"\b(?:bons? (?:de |d'|n)|ordres? (?:de |d'|n)|commande|mandat|demande (?:de |d')|concerne|"
    r"objet|avis (?:de |d')|n[o°] (?:de|du) bon)"
)
GREETING = re.compile(
    r"(?:bonjour|madame|monsieur|mesdames|messieurs|chere?s?)"
    r"(?:[ ,]+(?:et|a tous|madame|monsieur|mesdames|messieurs))*[ ,!.]*$"
)
_LABEL_END = re.compile(r"[ a-z'()-]{0,25}:")
# Mots du lieu qui servent aussi à nommer une société (« Fondation pour le logement ») : au
# milieu d'une ligne du dessus, sans deux-points, ils ne disent rien.
_LOOSE_PLACES = frozenset({
    "logement", "appartement", "situation", "localisation", "emplacement", "residence", "villa",
})  # fmt: skip
MAX_OFFERED = 4


@dataclass(frozen=True)
class Address:
    street: str
    number: str
    postal_code: str = ""
    city: str = ""
    rank: int = FREE
    # Ce qui suit le NPA : la localité du répertoire y est cherchée d'abord (R04-1).
    tail: str = ""
    line: int = -1  # sa ligne dans le texte lu

    @property
    def key(self) -> str:
        return normalize.building_key(self.street, self.number, self.postal_code, self.city)

    @property
    def street_key(self) -> str:
        """Rue et numéro seuls, écrits comme dans la clé d'un immeuble."""
        return normalize.building_key(self.street, self.number, "", "")

    def as_dict(self) -> dict:
        """Forme gardée d'une adresse proposée en un toucher."""
        return {
            "street": self.street[:200],
            "number": self.number[:20],
            "postal_code": self.postal_code,
            "city": self.city[:100],
        }


@dataclass(frozen=True)
class _Way:
    """Rue et numéro trouvés sur une ligne, avec leurs positions."""

    street: str
    number: str
    start: int
    end: int


@dataclass(frozen=True)
class _Word:
    """Mot qui dit à qui est l'adresse qui suit ; ``label`` : suivi de deux-points."""

    kind: str
    start: int
    end: int
    label: bool
    text: str


def _house_number(line: str, folded: str, start: int) -> tuple[str, int] | None:
    """Numéro écrit et sa fin : « 12-14 » entier si le second suit le premier ; rien pour un
    étage, une date ou un NPA (« 1090 Exemplebourg »)."""
    first = _FIRST_NUMBER.match(folded, start)
    if first is None:
        return None
    end = first.end()
    if not line[start:end].isascii():
        end = first.end(1)  # « 12 à … » : une préposition, pas la lettre du numéro
    if _UNIT.match(folded, end) or (len(first.group(1)) == 4 and folded[end : end + 1] == " "):
        return None
    last = int(first.group(1))
    while following := _NEXT_NUMBER.match(folded, end):
        value = int(following.group(1))
        if value <= last or _UNIT.match(folded, following.end()):
            break
        last, end = value, following.end()
    return line[start:end], end


def _is_named(street: str) -> bool:
    """Vraie rue, même sans NPA pour le confirmer : son nom porte une majuscule."""
    first, *words = re.split(r"[ '’.-]+", street)
    return any(word[:1].isupper() for word in words)


def _has_name(folded: str) -> bool:
    """« cours du 12 » ne nomme rien : il faut un vrai mot après la voie."""
    words = re.split(r"[ '.-]+", folded)[1:]
    return folded.startswith("grand") or any(word not in _SMALL_WORDS for word in words if word)


def _ways(line: str, folded: str) -> list[_Way]:
    """Rues suivies (ou précédées) de leur numéro sur une ligne, dans l'ordre."""
    found: list[_Way] = []
    for pattern in (_STREET, _GRAND_RUE):
        for match in pattern.finditer(folded):
            number = _house_number(line, folded, match.end())
            if number is None:
                continue
            start, end = match.span(1)
            # « travaux en cours Rue des Essais 12 » : la voie est la dernière nommée.
            for inner in _INNER_TYPE.finditer(folded, start + 1, end):
                if not _ARTICLE_BEFORE.search(folded[start : inner.start()]):
                    start = inner.start()
            if _has_name(folded[start:end]) and not _NOT_A_WAY.match(folded, start):
                found.append(_Way(line[start:end].strip(" -"), number[0], start, number[1]))
    for match in _NUMBER_FIRST.finditer(folded):
        number = line[slice(*match.span(1))]
        if number.startswith("0") or not number.isascii():
            continue
        if any(way.start < match.end() and match.start() < way.end for way in found):
            continue
        start, end = match.span(2)
        if _has_name(folded[start:end]) and not _NOT_A_WAY.match(folded, start):
            found.append(_Way(line[start:end].strip(" -"), number, match.start(), end))
    ways: list[_Way] = []
    for way in sorted(found, key=lambda way: (way.start, -way.end)):
        if not ways or way.start >= ways[-1].end:
            ways.append(way)
    return ways


# NPA et localité --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Place:
    postal_code: str
    city: str
    tail: str
    start: int
    end: int


def _city(line: str, folded: str, start: int) -> tuple[str, int]:
    """Localité écrite après le NPA (R04-1) : jusqu'à la ponctuation, la fin de la ligne ou le
    premier mot qui n'est ni une liaison (« sur », « les ») ni la suite d'un nom composé."""
    stop = _CITY_END.search(folded, start)
    segment = line[start : stop.start() if stop else len(line)]
    words: list[str] = []
    waiting: list[str] = []
    for token in segment.split():
        word = token.rstrip(".")
        plain = fold(word)
        if not word or plain in _NOT_A_CITY or any(char.isdigit() for char in word):
            break
        if not words:
            words.append(word)
        elif plain in _CITY_LINKS and word.islower():
            waiting.append(word)
        elif (word[0].isupper() or words[0].islower()) and (
            waiting or fold(words[-1]) in _CITY_OPENERS
        ):
            words += [*waiting, word]
            waiting = []
        else:
            break
        if token.endswith(".") and plain not in ("st", "ste"):
            break
    city = " ".join(words)
    if fold(city) in _CITY_LINKS:
        return "", start  # « 1018 La locataire signale… » : pas une localité
    return city, start + len(city)


def _place(line: str, folded: str, start: int, end: int) -> _Place | None:
    """Premier NPA suivi d'une localité entre deux positions d'une ligne."""
    for match in _POSTAL.finditer(folded, start, end):
        before = folded[: match.start()]
        if before.endswith("-") and before[-2:-1].isalpha():
            continue  # « BT-2026 Régie… » : une référence
        if _MONTH_BEFORE.search(before):
            continue
        city, stop = _city(line, folded, match.end())
        if city:
            tail = line[match.end() : match.end() + PLACE_WINDOW]
            return _Place(match.group(1), city, tail, match.start(), stop)
    return None


def _place_before(line: str, folded: str, start: int, end: int) -> _Place | None:
    """« 1005 Exempleville, Rue des Essais 12 » : NPA et localité juste avant la rue."""
    place = _place(line, folded, max(start, end - PLACE_WINDOW), end)
    if place is not None and not folded[place.end : end].strip(" ,;-/:"):
        return place
    return None


def _places_below(text: Lines, index: int, count: int) -> list[_Place | None]:
    """NPA et localité de ``count`` rues écrites sur la ligne ``index``, lus au-dessous : même
    nombre dans le même ordre (deux colonnes), ou le début de la ligne pour une seule rue."""
    nothing: list[_Place | None] = [None] * count
    below = index + 1
    if below < len(text.lines) and _BETWEEN.match(text.folded[below]):
        below += 1
    if below >= len(text.lines):
        return nothing
    line, folded = text.lines[below], text.folded[below]
    code = re.fullmatch(r"(?:npa|code postal) ?:? ?([1-9]\d{3})", folded)
    if code and below + 1 < len(text.lines):
        label = _POSTAL_LABEL.match(text.folded[below + 1])
        line = f"{code.group(1)} {text.lines[below + 1][label.end() if label else 0 :]}"
        folded = fold(line)
    label = _POSTAL_LABEL.match(folded)
    begin = label.end() if label else 0
    found: list[_Place] = []
    position = begin
    while place := _place(line, folded, position, len(line)):
        found.append(place)
        position = place.end
    if len(found) == count:
        if count > 1 or found[0].start == begin:
            return list(found)
    elif count == 1 and found and found[0].start == begin:
        return [found[0]]
    return nothing


# À qui est chaque adresse -------------------------------------------------------------------


def name_pattern(name: str) -> re.Pattern | None:
    """Un nom d'entreprise ou de régie, sans sa forme juridique, cherché dans le texte plié."""
    words = normalize.text(name).split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words = words[:-1]
    if len("".join(words)) < MIN_NAME:
        return None
    return re.compile(r"(?<![a-z0-9])" + r"[^a-z0-9]{1,3}".join(words) + r"(?![a-z0-9])")


class _Reader:
    """Adresses d'un texte, chacune avec son rang (à qui elle est)."""

    def __init__(self, text: Lines, others: list[re.Pattern], mail: bool) -> None:
        self.text = text
        self.others = others  # l'entreprise des Paramètres, la régie du répertoire
        self.mail = mail
        self.ways = [
            _ways(line, folded) for line, folded in zip(text.lines, text.folded, strict=True)
        ]
        self.closing = len(text.lines)
        for index in range(len(text.lines) - 1, -1, -1):
            if is_politeness(text.lines[index]):
                self.closing = index
                break
        self.words_seen: dict[int, list[_Word]] = {}
        self.title = next(
            (
                index
                for index, folded in enumerate(text.folded)
                if _TITLE.search(folded)
                or GREETING.match(folded)
                or any(
                    word.kind in ("place", "tenant") and (word.label or word.start == 0)
                    for word in self.words(index)
                )
            ),
            None,
        )

    def words(self, index: int) -> list[_Word]:
        """Mots d'une ligne qui disent à qui est une adresse, dans l'ordre."""
        if index not in self.words_seen:
            folded = self.text.folded[index]
            found = [
                _Word(
                    match.lastgroup,
                    match.start(),
                    match.end(),
                    bool(_LABEL_END.match(folded, match.end())),
                    match.group(0),
                )
                for match in _OWNERS.finditer(folded)
                if not any(
                    way.start <= match.start() and match.end() <= way.end
                    for way in self.ways[index]
                )
            ]
            for pattern in self.others:
                found += [
                    _Word("other", match.start(), match.end(), False, match.group(0))
                    for match in pattern.finditer(folded)
                ]
            self.words_seen[index] = sorted(found, key=lambda word: (word.start, word.end))
        return self.words_seen[index]

    def columns(self, index: int) -> list[_Word]:
        """Mots suivis de deux-points, s'il y en a deux au moins sur la ligne : deux colonnes."""
        labels = [word for word in self.words(index) if word.label]
        return labels if len(labels) > 1 else []

    def under_columns(self, index: int) -> bool:
        return any(self.columns(above) for above in range(max(0, index - 3), index))

    def before(self, index: int, start: int) -> int | None:
        """Rang d'après la ligne même, avant l'adresse ; ``None`` : aucun mot."""
        words = [word for word in self.words(index) if word.end <= start]
        if not words:
            return None
        folded = self.text.folded[index]
        begin = max(
            (first for first, _ in sentences(self.text.lines[index], folded) if first <= start),
            default=0,
        )
        near = [word for word in words if word.start >= begin]
        if not near:
            # Le mot est dans la phrase d'avant : celui du lieu vaut encore, un autre non.
            rank = _RANKS[words[-1].kind]
            return rank if rank > FREE else FREE
        kinds = {word.kind for word in near[:-1]}
        last = near[-1]
        if last.kind == "other":
            if kinds & {"place", "tenant"} or self.under_columns(index):
                return DOUBT
            return EXCLUDED
        if self.in_head(index) and not last.label:
            return EXCLUDED
        if last.kind == "weak" and last.text == "adresse":
            if "other" in kinds:
                return EXCLUDED
            return NAMED if kinds else self.entity_above(index)
        return _RANKS[last.kind]

    def entity_above(self, index: int) -> int:
        """« Adresse : » seul : celle de la personne nommée juste au-dessus, s'il y en a une."""
        for above in range(index - 1, max(-1, index - 4), -1):
            if _TITLE.search(self.text.folded[above]):
                break
            words = [word for word in self.words(above) if word.kind != "weak"]
            if words:
                if words[-1].kind != "other":
                    return (
                        max(NAMED, _RANKS[words[-1].kind]) if words[-1].kind != "doubt" else DOUBT
                    )
                return EXCLUDED if self.in_head(index) else DOUBT
        return NAMED

    def in_head(self, index: int) -> bool:
        """En-tête d'un bon (avant son titre) ou bas de page (après les salutations)."""
        if index > self.closing:
            return True
        return not self.mail and self.title is not None and index < self.title

    def above(self, index: int, rank_in_line: int) -> int:
        """Rang d'après les quatre lignes du dessus."""
        for above in range(index - 1, max(-1, index - 1 - LINES_ABOVE), -1):
            folded = self.text.folded[above]
            columns = self.columns(above)
            if columns:
                if len(columns) != len(self.ways[index]):
                    return DOUBT
                return _RANKS[columns[rank_in_line].kind]
            words = [
                word
                for word in self.words(above)
                if word.label or word.start == 0 or word.text not in _LOOSE_PLACES
            ]
            # Une phrase finie au-dessus ne dit pas à qui est l'adresse de la ligne suivante.
            ended = folded.endswith((".", "!", "?")) and len(sentences(folded, folded)) > 0
            if words and not (ended and words[-1].kind in ("other", "doubt") and words[-1].start):
                last = words[-1]
                if last.kind == "other":
                    if last.start == 0 or last.label or self.in_head(index):
                        return EXCLUDED
                    return DOUBT
                if self.in_head(index) and not last.label:
                    return EXCLUDED
                if last.kind == "weak":
                    return NAMED if last.label else self.alone(index)
                return _RANKS[last.kind]
            if _TITLE.search(folded) or GREETING.match(folded) or self.ways[above]:
                break
        return self.alone(index)

    def alone(self, index: int) -> int:
        """Aucun mot autour : l'en-tête et le bas de page ne comptent jamais ; sans titre, on ne
        sait pas où commence le bon."""
        if self.in_head(index):
            return EXCLUDED
        return FREE if self.mail or self.title is not None else DOUBT

    def addresses(self) -> list[Address]:
        found = []
        for index, ways in enumerate(self.ways):
            line, folded = self.text.lines[index], self.text.folded[index]
            places: list[_Place | None] = []
            for number, way in enumerate(ways):
                stop = ways[number + 1].start if number + 1 < len(ways) else len(line)
                begin = ways[number - 1].end if number else 0
                place = _place(line, folded, way.end, min(stop, way.end + PLACE_WINDOW))
                places.append(place or _place_before(line, folded, begin, way.start))
            missing = [number for number, place in enumerate(places) if place is None]
            if missing:
                below = _places_below(self.text, index, len(missing))
                for number, place in zip(missing, below, strict=True):
                    places[number] = place
            for number, (way, place) in enumerate(zip(ways, places, strict=True)):
                if place is None and not _is_named(way.street):
                    continue
                rank = self.before(index, way.start)
                if rank is None:
                    rank = self.above(index, number)
                if place is None:
                    city, tail = self.town(index, way)
                    found.append(Address(way.street, way.number, "", city, rank, tail, index))
                else:
                    found.append(
                        Address(
                            way.street,
                            way.number,
                            place.postal_code,
                            place.city,
                            rank,
                            place.tail,
                            index,
                        )
                    )
        return found

    def town(self, index: int, way: _Way) -> tuple[str, str]:
        """Localité écrite sans NPA : sûre après « à » (« 42 rue du Courriel à Exempleville »),
        à confirmer par le répertoire après une virgule (« Rue du Courriel 41, Exempleville »)."""
        line, folded = self.text.lines[index], self.text.folded[index]
        match = re.compile(r"(, | a )(?=[a-z])").match(folded, way.end)
        if match is None:
            return "", ""
        city, _ = _city(line, folded, match.end())
        if not city[:1].isupper():
            return "", ""
        return (city, "") if match.group(1) != ", " else ("", city)


# Choix ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Choice:
    """L'adresse proposée, et celles qui sont possibles quand il y en a plusieurs."""

    address: Address | None = None
    others: tuple[Address, ...] = ()


def _merged(addresses: list[Address]) -> list[Address]:
    """La même adresse écrite deux fois n'en fait qu'une : la plus complète, le meilleur rang."""
    found: dict[str, list[Address]] = {}
    for address in addresses:
        same = found.setdefault(address.street_key, [])
        for place, known in enumerate(same):
            if known.postal_code in ("", address.postal_code) or not address.postal_code:
                full = known if known.postal_code or not address.postal_code else address
                same[place] = replace(full, rank=max(known.rank, address.rank))
                break
        else:
            same.append(address)
    return [address for same in found.values() for address in same]


def ways_in(line: str, folded: str) -> list[str]:
    """Rue et numéro (clé) de chaque adresse d'une ligne."""
    return [Address(way.street, way.number).street_key for way in _ways(line, folded)]


def own_streets(address: str) -> set[str]:
    """Rue et numéro de l'adresse d'une régie du répertoire."""
    return {key for line in lines_of(address) for key in ways_in(line, fold(line))}


def address_spans(line: str, folded: str) -> list[tuple[int, int]]:
    """Positions des adresses d'une phrase, NPA et localité compris."""
    spans = []
    begin = 0
    for way in _ways(line, folded):
        start, end = way.start, way.end
        place = _place(line, folded, end, min(len(line), end + PLACE_WINDOW))
        if place is not None:
            end = place.end
        elif before := _place_before(line, folded, begin, start):
            start = before.start
        elif town := re.compile(r"(?:, | a )(?=[a-z])").match(folded, end):
            city, stop = _city(line, folded, town.end())
            end = stop if city[:1].isupper() else end
        spans.append((start, end))
        begin = end
    return spans


def read_addresses(
    text: Lines, *, company: str = "", regie: str = "", regie_address: str = "", mail: bool = False
) -> Choice:
    """L'adresse des travaux (R01-1) : celle qui porte un mot du lieu, sinon celle du locataire,
    sinon la seule écrite dans le bon lui-même. Jamais celle d'un destinataire, d'une facture, de
    l'en-tête ou du pied de la régie. Plusieurs possibles : aucune, chacune à choisir ; dans un
    e-mail, la première est remplie et toutes sont dites (R04-7)."""
    others = [pattern for name in (company, regie) if (pattern := name_pattern(name))]
    own = own_streets(regie_address)
    possible = []
    for address in _Reader(text, others, mail).addresses():
        if address.street_key in own:
            address = replace(address, rank=DOUBT if address.rank == PLACE else EXCLUDED)
        if address.rank > EXCLUDED:
            possible.append(address)
    possible = _merged(possible)
    if not possible:
        return Choice()
    best = max(address.rank for address in possible)
    if best == DOUBT:
        return Choice(None, tuple(possible[:MAX_OFFERED]))
    top = [address for address in possible if address.rank == best]
    sure = sorted((a for a in possible if a.rank >= FREE), key=lambda a: -a.rank)
    if mail:
        return Choice(top[0], tuple(sure[:MAX_OFFERED]) if len(sure) > 1 else ())
    if len(top) == 1:
        return Choice(top[0])
    return Choice(None, tuple(sure[:MAX_OFFERED]))
