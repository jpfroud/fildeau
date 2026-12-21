"""Règle des noms, commune au Répertoire et aux entreprises des comptes (D-023, D-305).

Minuscules, sans accents, ponctuation et espaces réduits : la clé reconnaît un nom déjà connu,
quelle que soit sa saisie (« Sanitaire  Exemple » et « sanitaire exemple »). Elle est calculée à
l'enregistrement, jamais saisie. Le Répertoire la réexporte (``apps.directory.normalize``) ; les
comptes la lisent ici, sans dépendre du Répertoire (tests/test_boundaries.py).
"""

import re
import unicodedata

# Lettres que la décomposition Unicode ne ramène pas à l'alphabet de base.
_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o"})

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
    """Clé d'un nom : demandeur, personne, entreprise."""
    return text(value)[:NAME_KEY_LENGTH]
