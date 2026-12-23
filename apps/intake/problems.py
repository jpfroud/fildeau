"""Problème écrit dans un bon (spéc. 026, R4, D-444 ; recette du 22.12.2026, D-743).

Ce texte devient la description que le technicien lit : aucun montant, aucune facture, aucun nom,
adresse ou numéro de la régie n'y entre. Le PDF et l'e-mail suivent la même règle. Rien de sûr :
rien, et le bureau lit le bon à côté.
"""

import re

from . import labels
from .body import KEPT, clean, is_politeness
from .people import CIVILITY, digits_of, numbers_in, persons_at, phone_spans
from .places import GREETING, address_spans, name_pattern, own_streets, ways_in
from .words import Lines, fold, sentences

PASSAGE_LINES = 12  # un passage « Problème : » : 12 lignes, 2 000 caractères au plus
PASSAGE_CHARS = 2000

# Ce qui ne regarde pas le technicien ---------------------------------------------------------
_AMOUNT = re.compile(
    r"(?<![a-z])(?:chf|sfr|frs?|francs?|eur|euros?)\b\.? ?\d|€ ?\d|"
    r"\d ?(?:[.,](?:-+|\d\d))? ?(?:€|(?:chf|sfr|frs?|francs?|eur|euros?|ttc|ht)(?![a-z]))|"
    r"\d[.,]-"
)
_MONEY = re.compile(
    r"\b(?:budgets?|factur\w*|proprietaires?|bailleur\w*|montants?|prix|tarifs?|couts?|tva|"
    r"hors taxes?|rabais|honoraires|a (?:la|notre|votre|sa|leur) charge|paiement|payer|"
    r"conditions generales|delai (?:d'execution|de paiement))(?![a-z])"
)
_WEB = re.compile(r"\bwww\.|https?:|[a-z0-9]@[a-z0-9]")
_REGIE_WORD = re.compile(
    r"\b(?:regies?|gerances?|agence|fiduciaire|immobili(?:er|ere|ers|eres))(?![a-z]) ?"
)
# « Dupont Fictif SA » : la forme juridique se lit en majuscules (« sa vanne » n'en est pas une).
_COMPANY = re.compile(
    r"\b[^\W\d_a-zà-ÿ][\w&'’-]* (?:SA|S\.A\.|S[àa]rl|S[ÀA]RL|S\.à r\.l\.|AG|GmbH)(?!\w)"
)
_AFTER_REGIE = frozenset({
    "a", "au", "apres", "avant", "dans", "de", "des", "du", "en", "est", "et", "la", "le", "les",
    "ou", "par", "pour", "sera", "si", "sur", "tel", "sans", "avec", "qui",
})  # fmt: skip
_REGIE_PHONE = re.compile(
    r"\b(?:regie|gerance|gerante?|gestionnaire|secretariat|centrale|administration|fax|direct)"
    r"(?![a-z])"
)
# Une ligne qui commence ainsi finit la description, même sans montant.
_STOP = re.compile(
    r"(?:[-*•·] ?)?(?:(?:delai|date|echeance|a (?:executer|effectuer|faire) (?:avant|sous|d'ici)|"
    r"signature|visa|timbre|conditions generales|conditions|annexes?|copie a|cc|page \d)(?![a-z])|"
    r"\d{1,2} ?/ ?\d{1,2}$|telephone|tel(?![a-z])|fax|e-?mail|natel|mobile|portable(?![a-z]))"
)
_CLAUSE = re.compile(r"[,;:(] ?| - ")

# Texte libre d'un e-mail ou d'une lettre -----------------------------------------------------
# Mots du métier : une phrase sans aucun d'eux n'est pas un problème (« Merci de passer »).
_TRADE = re.compile(
    r"\b(?:fuit\w*|fuyait|fuyant|coul(?:e|ent|ait|ure)s?|goutt\w+|suint\w+|inond\w+|"
    r"degats? d'eau|degats? des eaux|deborde\w*|refoul\w+|bouch(?:e|es|ee|ees|on|ons)|deboucher|"
    r"obstru\w+|eviers?|lavabos?|wc|toilettes?|cuvettes?|chasses?|robinet\w*|mitigeurs?|"
    r"melangeurs?|batteries?|siphons?|douch\w+|baignoires?|bidets?|vidanges?|ecoulements?|"
    r"canalisations?|conduites?|colonnes?|tuyau\w*|flexibles?|vannes?|chauffe-eaux?|boilers?|"
    r"chaudieres?|bruleurs?|radiateurs?|chauffages?|(?:eau|eaux) (?:chaude|froide|usees)|"
    r"(?:plus|pas|manque) d'eau|arrivee d'eau|compteurs? d'eau|humidite|moisissures?|taches?|"
    r"infiltrations?|(?:les?|des|du|un|\d) joints?(?! a )|lave-(?:linge|vaisselle)|"
    r"machine a laver|thermostats?|odeurs?|entartre\w*|detartr\w+|silicone|pare-douche|"
    r"pompes?|surpresseurs?|adoucisseurs?|gouttieres?|sanitaires?|egouts?)(?![a-z])"
)
_FAULT = re.compile(
    r"\b(?:remplacer|remplacement|reparer|reparation|changer|casse\w*|panne|"
    r"ne (?:fonctionne|marche|chauffe|ferme|s'ouvre|s'arrete|coule|tire)\w*|bloque\w*|fissur\w+)"
    r"(?![a-z])"
)
_FLOOR = (
    r"(?:(?:-?\d{1,2} ?(?:eme|ere|nde|er|nd|e)?|premier|deuxieme|troisieme|quatrieme|cinquieme|"
    r"sixieme|septieme|huitieme)\.? etage|etage ?:? ?-?\d{1,2}(?: ?(?:eme|er|e))?|"
    r"rez(?:[- ]de[- ]chaussee)?|rdc|sous[- ]sol|combles|attique|"
    r"(?:appartement|app|appt|logement|porte|n[o°])\.? ?(?:n[o°]\.? ?)?\d{1,4}[a-d]?|"
    r"(?:cote )?(?:gauche|droite|milieu))"
)
# Une partie de phrase qui ne dit que l'étage ou le logement, déjà lus à part.
_FLOOR_ONLY = re.compile(
    rf"(?:(?:au|a|a l'|de|en|dans l'|dans le) ?)?{_FLOOR}(?: (?:a )?{_FLOOR})*"
)
# Mots du téléphone juste avant un numéro (« tél. », « sur son natel », « ou »).
_PHONE_LEAD = re.compile(
    r"(?<![a-z])(?:(?:sur|au|son|sa|le|tel|telephone|natel|mobile|portable|numero|n[o°]|ou|et|"
    r"prive|prof)\.? ?[:/]? ?){1,4}$"
)
_REQUEST = re.compile(
    r"(?:merci|svp|s'il vous plait|pouvez-vous|pourriez-vous|veuillez|nous vous|je vous|"
    r"bonjour|bonsoir|madame|monsieur|messieurs|(?:tres |c'est )?urgent|"
    r"(?:documents?|photos?|images?|fichiers?|voir|selon|cf)(?![a-z]))"
)
# « Merci de réparer le robinet » : le technicien lit « réparer le robinet ».
_LEAD = re.compile(
    r"(?:(?:bonjour|bonsoir|madame|monsieur|messieurs|(?:tres )?urgent|merci de|merci d'|"
    r"pouvez-vous|pourriez-vous|veuillez|priere de|bien vouloir|"
    r"(?:nous|je) vous (?:prions|prie) de|\d{1,2} ?[).]|[-*•·!]) *)+"
)
# Petits mots laissés en fin de phrase quand l'adresse ou le nom en part : douze au plus.
_TRAILING = re.compile(
    r"(?:(?: |^)(?:au|aux|a|a l'adresse|dans|sis|sise|situee?|chez|de|du|le|la|sur|et|ou|"
    r"n[o°]|voir|concerne|pour)){1,12}$"
)
_SEPARATOR = re.compile(r"[,;:()\x00]+| - ")


def _written(name: str) -> re.Pattern | None:
    """Le nom de celui qui a écrit, ses mots séparés, liés ou à la suite (« regie-exemple » trouve
    « Régie Exemple ») ; rien pour un nom trop court ou un mot du métier (« chauffage »)."""
    plain = fold(name)
    letters = re.sub(r"[^a-z0-9]", "", plain)[:60]
    if len(letters) < 4 or _speaks_of_it(plain):
        return None
    return re.compile(r"(?<![a-z0-9])" + r"[^a-z0-9]{0,2}".join(letters) + r"(?![a-z0-9])")


class Screen:
    """Ce que la description et le titre ne disent jamais : l'argent, et ce qui désigne la régie ;
    ``writer`` : les noms de celui qui a écrit l'e-mail, cherchés avec une majuscule."""

    def __init__(self, names=(), phone: str = "", address: str = "", writer=()) -> None:
        self.names = [pattern for name in names if (pattern := name_pattern(name))]
        self.phone = digits_of(phone) if phone else ""
        self.streets = own_streets(address)
        self.writer = [pattern for name in writer if (pattern := _written(name))]

    @classmethod
    def of(cls, requester, writer=()) -> Screen:
        """Avec ce que le répertoire sait de la régie."""
        if requester is None:
            return cls(writer=writer)
        return cls([requester.name], requester.phone, requester.address, writer)

    def refuses(self, line: str, folded: str) -> bool:
        """Vrai si ce morceau de phrase porte un montant, une facture ou la régie."""
        if any(pattern.search(folded) for pattern in (_AMOUNT, _MONEY, _WEB, *self.names)):
            return True
        for pattern in self.writer:
            if any(not line[slice(*m.span())].islower() for m in pattern.finditer(folded)):
                return True
        if not line.isupper() and _COMPANY.search(line):
            return True
        for match in _REGIE_WORD.finditer(folded):
            following = re.match(r"[^\W\d_][\w'’-]*", line[match.end() :])
            name = following.group(0) if following else ""
            if name[:1].isupper() and fold(name) not in _AFTER_REGIE:
                return True
        numbers = {digits_of(number) for number in numbers_in(line)}
        if numbers and (self.phone in numbers or _REGIE_PHONE.search(folded)):
            return True
        return any(key in self.streets for key in ways_in(line, folded))

    def kept(self, line: str) -> tuple[str, bool]:
        """Une ligne sans les phrases refusées, et vrai si elle commence par l'une d'elles (la
        description s'arrête là)."""
        folded = fold(line)
        parts: list[str] = []
        for number, (start, end) in enumerate(sentences(line, folded)):
            text = line[start:end]
            if not self.refuses(text, folded[start:end]):
                parts.append(text)
                continue
            head = self._head(text)
            if number == 0 and not head:
                return "", True
            if head:
                parts.append(head)
        return " ".join(parts), False

    def _head(self, text: str) -> str:
        """« Siphon bouché, budget max. CHF 300.- » : ce qui précède la partie refusée."""
        folded = fold(text)
        for match in reversed(list(_CLAUSE.finditer(folded))):
            head = text[: match.start()].rstrip(" ,;:(-")
            if head and not self.refuses(head, folded[: match.start()]):
                return head if len(head) > 3 else ""
        return ""


def screened(problem: str, screen: Screen) -> str:
    """Un problème déjà lu, relu avec ce qu'on sait maintenant de la régie : sans les phrases qui
    portent un montant ou son nom (R01-2). Sans effet sur un texte déjà propre."""
    lines = (screen.kept(line)[0] for line in problem.splitlines())
    return "\n".join(line for line in lines if line)


def problem_in(text: Lines, screen: Screen) -> str:
    """Passages « Problème : », « Travaux demandés »… : le reste de la ligne et les suivantes
    jusqu'à une ligne vide, une autre ligne « Mot : », une formule de fin, un montant, la régie ou
    12 lignes ; passages différents joints, 5 000 caractères au plus (R4, R01-2)."""
    passages: list[str] = []
    index = 0
    while index < len(text.lines):
        match = labels.PROBLEM_START.match(text.folded[index])
        index += 1
        if match is None:
            continue
        passage, index = _passage(text, index - 1, match.end(), screen)
        if passage and passage not in passages:
            passages.append(passage)
    return clean("\n".join(passages), KEPT)[0]


def _passage(text: Lines, index: int, start: int, screen: Screen) -> tuple[str, int]:
    """Un passage : son texte, et la ligne où la lecture reprend."""
    parts: list[str] = []
    size = 0
    first = text.lines[index][start:].strip()
    if first:
        kept, stopped = screen.kept(first)
        if stopped or not kept:
            return "", index + 1
        parts.append(kept)
        size = len(kept)
    index += 1
    while index < len(text.lines) and len(parts) < PASSAGE_LINES:
        line, folded = text.lines[index], text.folded[index]
        if parts and index in text.gaps:
            break
        if (
            labels.ANY_LABEL.match(folded)
            or labels.is_field(folded)
            or _STOP.match(folded)
            or is_politeness(line)
        ):
            break
        kept, stopped = screen.kept(line)
        if stopped or size + len(kept) > PASSAGE_CHARS:
            break
        parts.append(kept)
        size += len(kept) + 1
        index += 1
    return "\n".join(parts), index


# Texte libre -------------------------------------------------------------------------------


def letter_in(text: Lines) -> Lines:
    """Le texte d'une lettre, de « Madame, Monsieur, » à la formule de fin ; sans l'une ou
    l'autre, ce n'est pas une lettre : rien."""
    greeting = next((n for n, line in enumerate(text.folded) if GREETING.match(line)), None)
    if greeting is None:
        return text.part(0, 0)
    for index in range(greeting + 1, len(text.lines)):
        if is_politeness(text.lines[index]):
            return text.part(greeting + 1, index)
    return text.part(0, 0)


def told_in(text: Lines, screen: Screen) -> str:
    """Le problème raconté dans un e-mail ou une lettre (R04-2) : les phrases qui portent un mot
    du métier, sans l'adresse, la personne, l'étage ni le téléphone, déjà lus à part."""
    found: list[str] = []
    for paragraph in _paragraphs(text):
        folded = fold(paragraph)
        for start, end in sentences(paragraph, folded):
            sentence = paragraph[start:end]
            if labels.ANY_LABEL.match(folded[start:end]) and _other_field(folded[start:end]):
                continue
            told = _told(sentence, screen)
            if told and told not in found:
                found.append(told)
    return clean("\n".join(found[:PASSAGE_LINES]), KEPT)[0]


def _other_field(folded: str) -> bool:
    """« Étage : 3e », « Locataire : … » : un champ, pas une phrase."""
    head = folded.split(":", 1)[0].strip()
    return labels.is_field(head) and not labels.PROBLEM_START.match(folded)


def _paragraphs(text: Lines) -> list[str]:
    """Lignes d'un même paragraphe à la suite quand l'une continue l'autre (texte coupé à la
    marge) ; sinon chacune la sienne."""
    found: list[str] = []
    for index, line in enumerate(text.lines):
        if found and index not in text.gaps and _goes_on(text.lines[index - 1], line):
            found[-1] = f"{found[-1]} {line}"
        else:
            found.append(line)
    return found


def _goes_on(line: str, following: str) -> bool:
    if line[-1:] in ".!?:" or GREETING.match(fold(line)):
        return False
    return line[-1:] == "," or following[:1].islower() or len(line) >= 60


def _told(sentence: str, screen: Screen) -> str:
    """Ce qu'une phrase dit du problème, sans ce qui est déjà lu à part."""
    folded = fold(sentence)
    if not _speaks_of_it(folded):
        return ""
    blank = _blanked(sentence, folded)
    runs: list[list[int]] = []  # parties gardées qui se suivent, reprises telles qu'écrites
    position = 0
    follows = False
    for mark in (*_SEPARATOR.finditer(blank), None):
        start, end = position, mark.start() if mark else len(blank)
        position = mark.end() if mark else end
        part, plain = sentence[start:end], folded[start:end].strip(" .!?")
        kept = (
            _is_real(plain)
            and not screen.refuses(part, folded[start:end])
            and (_speaks_of_it(plain) or bool(runs) and not _REQUEST.match(plain))
        )
        if kept and follows and runs:
            runs[-1][1] = end
        elif kept:
            runs.append([start, end])
        follows = kept and (mark is None or "\x00" not in mark.group(0))
    said = [text for start, end in runs if (text := _trimmed(sentence[start:end]))]
    if not said or not _speaks_of_it(fold(said[0])):
        return ""
    told = ", ".join(said)
    return f"{told}." if sentence.rstrip().endswith((".", "!", "?")) else told


def _speaks_of_it(folded: str) -> bool:
    return bool(_TRADE.search(folded) or _FAULT.search(folded))


def is_floor(plain: str) -> bool:
    """Seulement un étage ou un logement (« 3e étage gauche »)."""
    return bool(_FLOOR_ONLY.fullmatch(plain))


def _is_real(plain: str) -> bool:
    """Ni vide, ni seulement un étage ou une personne."""
    if not re.search(r"[a-z]{2}", plain) or is_floor(plain):
        return False
    return not re.fullmatch(rf"{CIVILITY}[a-z' .-]{{1,60}}", plain) or _speaks_of_it(plain)


def _trimmed(text: str) -> str:
    text = text.strip(" .!?,;:(-")
    text = text[_LEAD.match(fold(text)).end() :] if _LEAD.match(fold(text)) else text
    end = _TRAILING.search(fold(text))
    return (text[: end.start()] if end else text).strip(" .!?,;:(-")


def _blanked(sentence: str, folded: str) -> str:
    """La phrase, l'adresse, « chez Mme … » et les téléphones remplacés par des signes vides."""
    spans = [*address_spans(sentence, folded), *persons_at(sentence, folded)]
    for start, end in phone_spans(sentence):
        lead = _PHONE_LEAD.search(folded, max(0, start - 40), start)
        spans.append((lead.start() if lead else start, end))
    chars = list(folded)
    for start, end in spans:
        chars[start:end] = "\x00" * (end - start)
    return "".join(chars)
