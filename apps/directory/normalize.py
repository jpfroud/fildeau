"""Normalisation des noms, adresses et lieux (D-023).

Les clés normalisées sont calculées à l'enregistrement, jamais saisies : elles servent à
reconnaître un élément déjà connu (pas de doublon) et à la recherche pendant la frappe.
"""

import re

# Règle des noms dans le socle (lot F11, revue R1) : mêmes fonctions, réexportées ici.
from apps.core.normalize import _LIGATURES, NAME_KEY_LENGTH, STREET_TYPES, name_key, text

__all__ = ["NAME_KEY_LENGTH", "STREET_TYPES", "_LIGATURES", "name_key", "text"]

# Abréviations courantes des rues (et des localités : « St-Imier »).
_ADDRESS_WORDS = {**STREET_TYPES, "st": "saint", "ste": "sainte"}

_GROUND_FLOOR = {"rez", "rdc", "rez de chaussee"}
_BASEMENT = {"ss", "sous sol", "sous sols"}
_ORDINAL_FLOOR = re.compile(r"(?:etage )?0*(\d+)(?: ?(?:e|eme|er|ere|nd|nde))?(?: etage)?")
# Un signe moins devant le chiffre : « -1 », « étage -1 », « − 1 » (D-896) ; jamais « 1-2 ».
_BELOW_GROUND = re.compile(r"(?:^|\s)[-\u2010-\u2013\u2212]\s*\d")
_DESIGNATION_PREFIXES = {
    "app",
    "appart",
    "appartement",
    "appt",
    "apt",
    "log",
    "logement",
    "n",
    "no",
    "nr",
    "num",
    "numero",
}
_HOUSE_NUMBER = re.compile(r"\d+[a-z]?")

# Longueur des clés en base (NAME_KEY_LENGTH : dans le socle) : une saisie très longue est
# coupée ici, pour que la recherche d'un élément connu et l'enregistrement utilisent la même clé.
BUILDING_KEY_LENGTH = 400
FLOOR_KEY_LENGTH = 60
DESIGNATION_KEY_LENGTH = 120


def tokens(value) -> list[str]:
    """Mots d'une recherche, sans développer les abréviations (noms de personnes)."""
    return text(value).split()


def address_tokens(value) -> list[str]:
    """Mots d'une adresse, abréviations courantes développées comme dans la clé."""
    return [_ADDRESS_WORDS.get(word, word) for word in tokens(value)]


def house_number(value) -> str:
    """« 12 A » et « 12a » donnent « 12a ». Les deux numéros d'une plage restent séparés (D-895) :
    « 1-3 » donne « 1 3 », jamais « 13 », qui est un autre immeuble."""
    return re.sub(r"(?<!\d) | (?!\d)", "", text(value))


def building_key(street, number, postal_code, city) -> str:
    """Clé unique d'un immeuble : rue, numéro, NPA et localité normalisés."""
    street_words = address_tokens(street)
    number = house_number(number)
    # Numéro tapé dans le champ de la rue : « Rue du Rhône 8 » ou « Rue du Rhône 8 a ».
    if len(street_words) > 2 and street_words[-2].isdigit() and len(street_words[-1]) == 1:
        street_words[-2:] = [street_words[-2] + street_words[-1]]
    if len(street_words) > 1 and _HOUSE_NUMBER.fullmatch(street_words[-1]):
        if not number:
            number = street_words.pop()
        elif len(street_words) > len(ends := number.split()) and street_words[-len(ends) :] == ends:
            del street_words[-len(ends) :]
    postal = re.sub(r"\D", "", str(postal_code or ""))
    parts = (*street_words, number, postal, *address_tokens(city))
    return " ".join(part for part in parts if part)[:BUILDING_KEY_LENGTH]


def joined_key(street, number, postal_code, city) -> str:
    """La clé d'avant D-895, aux numéros d'une plage collés (« 1-3 » : « 13 »), pour reconnaître
    un immeuble enregistré avant que sa clé soit recalculée."""
    return building_key(street, re.sub(r"[\W_]+", "", str(number or "")), postal_code, city)


def floor_key(value) -> str:
    """« 2e », « 2ème étage » et « 2 » donnent « 2 » ; « Rez », « RDC » donnent « rez » ;
    « -1 », « étage -1 » et « -1er étage » donnent « -1 »."""
    raw = str(value or "").strip()
    words = text(raw)
    if _BELOW_GROUND.search(raw) and (
        below := _ORDINAL_FLOOR.fullmatch(words.removeprefix("niveau "))
    ):
        return f"-{below.group(1)}"
    if words in _GROUND_FLOOR:
        return "rez"
    if words in _BASEMENT:
        return "ss"
    if ordinal := _ORDINAL_FLOOR.fullmatch(words):
        return ordinal.group(1)
    return words[:FLOOR_KEY_LENGTH]


# Ce qu'un numéro de téléphone contient à côté de ses chiffres ; ni « + », ni lettres.
_DIGITS = frozenset("0123456789")
_PHONE_SIGNS = _DIGITS | frozenset(" .-/()'’\u00a0\u202f")


def phone(value) -> str:
    """Un téléphone de neuf chiffres sans 0 devant reçoit son 0 (R56-10, D-732) : Excel retire
    celui d'un numéro qu'il prend pour un nombre, et un numéro suisse ou français en a dix. Tout
    autre texte (« + » ou « 00 » devant, d'autres chiffres, des lettres) reste tel qu'écrit."""
    written = str(value or "")
    places = [place for place, sign in enumerate(written) if sign in _DIGITS]
    if len(places) != 9 or written[places[0]] == "0" or not _PHONE_SIGNS.issuperset(written):
        return written
    return f"{written[: places[0]]}0{written[places[0] :]}"


# Un numéro se cherche dès six chiffres : à moins, ce serait un NPA ou un numéro de rue.
_SEARCHED_DIGITS = 6


def _national(number: str) -> list[str]:
    """Sans son 0 ni son pays : entier, il suffit ; pas encore, il commence un téléphone."""
    return [number] if len(number) > 8 else [f"0{number}", f"41{number}"]


def phone_parts(typed) -> list[str]:
    """Un numéro tapé, tel qu'il peut se lire dans les chiffres d'un téléphone enregistré : « 078 »,
    « +41 78 » et « 0041 78 » commencent le même (R09-8, D-781). Rien si ce n'est pas un numéro."""
    written = str(typed or "").strip()
    if not (_PHONE_SIGNS | {"+"}).issuperset(written):
        return []
    digits = "".join(sign for sign in written if sign in _DIGITS)
    abroad = written.startswith("+") or (digits.startswith("00") and digits[2:3] != "0")
    if abroad:
        digits = digits.removeprefix("00")
    if digits.startswith("41") and (abroad or len(digits) == 11):
        parts = _national(digits[2:].removeprefix("0"))
    elif digits.startswith("0"):
        parts = _national(digits[1:])
    else:
        # Un autre pays : ses neuf derniers chiffres, s'il est entier ; sinon un morceau, tel quel.
        parts = [digits[-9:] if abroad and len(digits) > 10 else digits]
    return parts if len(parts[0]) >= _SEARCHED_DIGITS else []


def same_number(first: str, second: str) -> bool:
    """Deux écritures du même téléphone : « 079 … », « +41 79 … » et « 0041 79 … » ont les mêmes
    neuf derniers chiffres."""
    ends = ["".join(filter(_DIGITS.__contains__, text))[-9:] for text in (first, second)]
    return ends[0] == ends[1]


def designation_key(value) -> str:
    """« App. 12 », « N° 12 » et « 12 » donnent « 12 » ; « 12 A » donne « 12a »."""
    words = tokens(value)
    while len(words) > 1 and words[0] in _DESIGNATION_PREFIXES:
        words = words[1:]
    key = re.sub(r"\b(\d+) ([a-z])\b", r"\1\2", " ".join(words))
    return key[:DESIGNATION_KEY_LENGTH]
