"""Règle des noms et des types de voie, commune au Répertoire, aux entreprises des comptes et à la
recherche (D-023, D-305, D-795).

Minuscules, sans accents, ponctuation et espaces réduits : la clé reconnaît un nom déjà connu,
quelle que soit sa saisie (« Sanitaire  Exemple » et « sanitaire exemple »). Elle est calculée à
l'enregistrement, jamais saisie. Le Répertoire la réexporte (``apps.directory.normalize``) ; les
comptes la lisent ici, sans dépendre du Répertoire (tests/test_boundaries.py).
"""

import re
import unicodedata

# Lettres que la décomposition Unicode ne ramène pas à l'alphabet de base.
_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o"})

# Un type de voie et ses abréviations courantes : développées dans l'adresse d'un immeuble, et
# trouvées comme des mots entiers par la recherche (« Rue » n'est pas « Ruelle », D-795).
STREET_TYPES = {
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
    "rue": "rue",
}

# Longueur des clés en base : « œ » devient « oe », une saisie très longue est donc coupée
# ici, pour que la recherche d'un élément connu et l'enregistrement utilisent la même clé.
NAME_KEY_LENGTH = 255


def text(value) -> str:
    """Minuscules, sans accents ; ponctuation et espaces réduits à une seule espace."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value).translate(_LIGATURES))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", plain.casefold()))


def name_key(value) -> str:
    """Clé d'un nom : demandeur, personne, entreprise. Un nom écrit sans aucune lettre latine garde
    ses propres lettres (D-893) : sans clé, deux de ces noms passeraient pour le même. Vide
    seulement pour un texte sans lettre ni chiffre."""
    key = text(value) or " ".join(re.findall(r"[^\W_]+", str(value or "").casefold()))
    return key[:NAME_KEY_LENGTH]
