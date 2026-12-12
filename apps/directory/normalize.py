"""Normalisation des noms, adresses et lieux (D-023).

Les clés normalisées sont calculées à l'enregistrement, jamais saisies : elles servent à
reconnaître un élément déjà connu (pas de doublon) et à la recherche pendant la frappe.
"""

import re
import unicodedata

# Lettres que la décomposition Unicode ne ramène pas à l'alphabet de base.
_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o"})

# Abréviations courantes des rues (et des localités : « St-Imier »).
_ADDRESS_WORDS = {
    "av": "avenue",
    "ave": "avenue",
    "bd": "boulevard",
    "bld": "boulevard",
    "boul": "boulevard",
    "ch": "chemin",
    "chem": "chemin",
    "fbg": "faubourg",
    "imp": "impasse",
    "pl": "place",
    "rte": "route",
    "st": "saint",
    "ste": "sainte",
}

_GROUND_FLOOR = {"rez", "rdc", "rez de chaussee"}
_BASEMENT = {"ss", "sous sol", "sous sols"}
_ORDINAL_FLOOR = re.compile(r"(?:etage )?0*(\d+)(?: ?(?:e|eme|er|ere|nd|nde))?(?: etage)?")
_NEGATIVE_FLOOR = re.compile(r"-\s*0*(\d+)")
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

# Longueur des clés en base : « œ » devient « oe », une saisie très longue est donc coupée
# ici, pour que la recherche d'un élément connu et l'enregistrement utilisent la même clé.
NAME_KEY_LENGTH = 255
BUILDING_KEY_LENGTH = 400
FLOOR_KEY_LENGTH = 60
DESIGNATION_KEY_LENGTH = 120


def text(value) -> str:
    """Minuscules, sans accents ; ponctuation et espaces réduits à une seule espace."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value).translate(_LIGATURES))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", plain.casefold()))


def name_key(value) -> str:
    """Clé d'un nom de demandeur ou de personne."""
    return text(value)[:NAME_KEY_LENGTH]


def tokens(value) -> list[str]:
    """Mots d'une recherche, sans développer les abréviations (noms de personnes)."""
    return text(value).split()


def address_tokens(value) -> list[str]:
    """Mots d'une adresse, abréviations courantes développées comme dans la clé."""
    return [_ADDRESS_WORDS.get(word, word) for word in tokens(value)]


def house_number(value) -> str:
    """« 12 A » et « 12a » donnent « 12a »."""
    return text(value).replace(" ", "")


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
        elif street_words[-1] == number:
            street_words.pop()
    postal = re.sub(r"\D", "", str(postal_code or ""))
    parts = (*street_words, number, postal, *address_tokens(city))
    return " ".join(part for part in parts if part)[:BUILDING_KEY_LENGTH]


def floor_key(value) -> str:
    """« 2e », « 2ème étage » et « 2 » donnent « 2 » ; « Rez », « RDC » donnent « rez »."""
    raw = str(value or "").strip()
    if negative := _NEGATIVE_FLOOR.fullmatch(raw):
        return f"-{negative.group(1)}"
    words = text(raw)
    if words in _GROUND_FLOOR:
        return "rez"
    if words in _BASEMENT:
        return "ss"
    if ordinal := _ORDINAL_FLOOR.fullmatch(words):
        return ordinal.group(1)
    return words[:FLOOR_KEY_LENGTH]


def designation_key(value) -> str:
    """« App. 12 », « N° 12 » et « 12 » donnent « 12 » ; « 12 A » donne « 12a »."""
    words = tokens(value)
    while len(words) > 1 and words[0] in _DESIGNATION_PREFIXES:
        words = words[1:]
    key = re.sub(r"\b(\d+) ([a-z])\b", r"\1\2", " ".join(words))
    return key[:DESIGNATION_KEY_LENGTH]
