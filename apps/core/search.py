"""Recherche globale (lot F8 ; R6, R7, D-283, D-287) : registre et correspondance du texte.

Le socle ne connaît aucune rubrique. Chaque app inscrit au démarrage (``AppConfig.ready``)
le fournisseur de son groupe de résultats, avec les droits et le prédicat de sa liste « Voir
tout » : le nombre d'un groupe est celui de sa liste (revue technique, R5). L'ordre des
groupes est écrit une seule fois, ici (``ORDER``).

Correspondance : accents, ligatures et majuscules ne comptent pas. ``fold`` (Python) et
``folded`` (SQL) font exactement la même chose, à partir d'une seule table ; les mots tapés
(``words``) sont ceux de ``directory.normalize``. Un test compare les trois.
"""

import functools
import operator
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Protocol

from django.core.exceptions import ImproperlyConfigured
from django.db.models import Case, F, Func, Q, TextField, Value, When
from django.db.models.functions import Concat, Replace
from django.db.models.lookups import Contains, Regex

from .normalize import STREET_TYPES

# Groupes de résultats, dans l'ordre de la page (D-283).
ORDER = (
    "interventions",
    "chantiers",
    "documents",
    "immeubles",
    "demandeurs",
    "personnes",
    "entreprises",
    "employes",
    "depot",
    "bons",
    "groupes",
    "vehicules",
)
MAX_LENGTH = 100
MIN_CHARACTERS = 2
SHOWN = 10


@dataclass(frozen=True)
class Hit:
    """Un résultat : titre, ligne secondaire, adresse de l'objet, classe d'icône ; ``card``, le
    gabarit de la carte de son app, qui reçoit ``item`` (une intervention a la même carte que dans
    ses listes, relecture de l'iPhone, R-131)."""

    title: str
    detail: str
    url: str
    icon: str
    card: str = ""
    item: object = None


@dataclass(frozen=True)
class Group:
    """Un groupe : son nombre est celui de sa liste « Voir tout » (vide : pas de liste)."""

    title: str
    total: int
    hits: list[Hit] = field(default_factory=list)
    more_url: str = ""
    key: str = ""


class Provider(Protocol):
    def search(self, user, text: str) -> Group | None: ...


_providers: dict[str, Provider] = {}


def register(key: str, provider: Provider) -> None:
    """Inscrit le fournisseur d'un groupe ; une clé hors de ``ORDER`` est refusée."""
    if key not in ORDER:
        raise ImproperlyConfigured(f"Groupe de recherche inconnu : {key}")
    _providers[key] = provider


def registered() -> tuple[str, ...]:
    return tuple(_providers)


def providers() -> list[tuple[str, Provider]]:
    return [(key, _providers[key]) for key in ORDER if key in _providers]


_closest = None


def register_closest(find) -> None:
    """Qui propose des noms quand rien n'est trouvé (« Vouliez-vous dire : … ? », R09-9)."""
    global _closest
    _closest = find


def closest(text: str) -> list[str]:
    return _closest(text) if _closest else []


# Correspondance du texte ------------------------------------------------------------------

# Lettres latines accentuées (U+00A0 à U+017F, et « ẞ ») : la lettre de base, comme la
# décomposition de ``directory.normalize`` ; « œ », « æ », « ß », « ½ »… deviennent plusieurs
# lettres. Les accents posés à part (lettres décomposées) sont retirés.
_LIGATURES = {"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o"}
_COMBINING = "".join(chr(code) for code in range(0x300, 0x370))


def _plain(char: str) -> str:
    decomposed = unicodedata.normalize("NFKD", _LIGATURES.get(char, char))
    base = "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", base)


def _tables() -> tuple[dict[str, str], dict[str, str]]:
    single = {chr(code): chr(code + 32) for code in range(ord("A"), ord("Z") + 1)}
    multiple = {}
    for code in [*range(0xA0, 0x180), 0x1E9E]:
        char = chr(code)
        plain = _plain(char)
        if not plain.strip():
            continue
        if len(plain) == 1:
            single[char] = plain
        else:
            multiple[char] = plain
    return single, multiple


_SINGLE, _MULTIPLE = _tables()
FOLDED_CHARACTERS = tuple(char for char in [*_SINGLE, *_MULTIPLE] if not "A" <= char <= "Z")
_PYTHON_TABLE = str.maketrans({**_SINGLE, **_MULTIPLE, **dict.fromkeys(_COMBINING)})
_SQL_FROM = "".join(_SINGLE) + _COMBINING
_SQL_TO = "".join(_SINGLE.values())


def fold(text: str) -> str:
    """Le texte sans accents, ligatures ni majuscules ; le reste est gardé tel quel."""
    return (text or "").translate(_PYTHON_TABLE)


def _replaced(expression):
    """Première moitié de ``folded`` : les lettres qui deviennent plusieurs lettres (« œ »,
    « ß », « ½ »…) remplacées ; peu coûteux (une recherche rapide par lettre de la table)."""
    if isinstance(expression, str):
        expression = F(expression)
    for char, plain in _MULTIPLE.items():
        expression = Replace(expression, Value(char), Value(plain), output_field=TextField())
    return expression


def _translated(expression) -> Func:
    # TRANSLATE retire les caractères de la source qui n'ont pas de correspondant : les accents
    # posés à part, en fin de source. Il relit toute la table pour chaque caractère du texte :
    # c'est la partie chère, que ``matching`` évite (constat R22-1, D-619).
    return Func(
        expression,
        Value(_SQL_FROM),
        Value(_SQL_TO),
        function="TRANSLATE",
        output_field=TextField(),
    )


def folded(expression) -> Func:
    """``fold`` en SQL, sur une colonne (son nom) ou une expression."""
    return _translated(_replaced(expression))


# Règle de ``matching``, lue sur le texte après ``_replaced`` seulement, sans TRANSLATE (T042,
# puis constat R22-1 et D-619 : 4 à 17 s sur dix ans de documents) : chaque lettre tapée avec
# toutes celles que ``fold`` ramène à elle (« e » : « e », « E », « é », « È »…), suivie
# d'accents posés à part ; devant le mot, le début du texte ou un caractère que ``fold`` ne
# change ni en lettre ni en chiffre, puis des accents posés à part (que TRANSLATE retire).
_SOURCES = {
    plain: plain + "".join(raw for raw, folded_char in _SINGLE.items() if folded_char == plain)
    for plain in "abcdefghijklmnopqrstuvwxyz0123456789"
}
_MARKS = f"[{_COMBINING[0]}-{_COMBINING[-1]}]*"
_LETTERS = "".join(sorted({*"abcdefghijklmnopqrstuvwxyz0123456789", *_SINGLE}))
_BOUNDARY = f"(^|[^{_LETTERS}{_COMBINING[0]}-{_COMBINING[-1]}]){_MARKS}"
_END = f"($|[^{_LETTERS}{_COMBINING[0]}-{_COMBINING[-1]}])"
_ANY_MULTIPLE = "[" + "".join(_MULTIPLE) + "]"


def _loose(word: str) -> str | None:
    """Motif d'un mot tapé, lu sur le texte après ``_replaced`` seulement (sans TRANSLATE) ;
    aucun motif pour un mot qui n'est pas fait de lettres et de chiffres ``a-z0-9`` (la règle
    écrite sur le texte entièrement ramené décide alors seule)."""
    if not re.fullmatch(r"[a-z0-9]+", word):
        return None
    return "".join(f"[{_SOURCES[char]}]{_MARKS}" for char in word)


def words(text: str) -> list[str]:
    """Mots tapés : lettres et chiffres, sans accents ni majuscules."""
    return re.findall(r"[a-z0-9]+", fold(text))


# « Av. », « ave » et « avenue » : les écritures d'un même type de voie.
_SPELLINGS = {
    word: tuple(dict.fromkeys((full, *(w for w, other in STREET_TYPES.items() if other == full))))
    for short, full in STREET_TYPES.items()
    for word in (short, full)
}


def street_types(typed_words: list[str]) -> list[tuple[str, ...]]:
    """Pour chaque mot tapé, les écritures à trouver entières si c'est un type de voie suivi d'un
    autre mot : « Rue de l'Exemple » n'est pas « Ruelle de l'Exemple », « Ch. » n'est pas
    « Chauffage » (R22-2, D-795). Vide sinon : le dernier mot n'est peut-être pas fini."""
    followed = len(typed_words) - 1
    return [_SPELLINGS.get(w, ()) if i < followed else () for i, w in enumerate(typed_words)]


def key_patterns(typed_words: list[str]) -> list[str]:
    """Le motif de chaque mot tapé dans une clé normalisée (le nom d'une personne, l'adresse d'un
    immeuble) : la même règle que ``matching``."""
    return [
        f"(^| )({'|'.join(spellings)})( |$)" if spellings else f"(^| ){re.escape(word)}"
        for word, spellings in zip(typed_words, street_types(typed_words), strict=True)
    ]


def enough(text: str) -> bool:
    """Au moins deux lettres ou chiffres (FR-019)."""
    return len("".join(words(text))) >= MIN_CHARACTERS


def full_text(*names: str) -> Concat:
    """Plusieurs colonnes lues comme un seul texte (« objet » et « description »)."""
    parts = []
    for name in names:
        parts += [F(name), Value(" ")]
    return Concat(*parts[:-1], output_field=TextField())


def matching(expression, typed_words: list[str]) -> Q:
    """Chaque mot tapé commence un mot du texte, dans n'importe quel ordre ; un type de voie suivi
    d'un autre mot en est un entier (``street_types``) ; aucun mot : rien."""
    if not typed_words:
        return Q(pk__in=[])
    return functools.reduce(operator.and_, each_matching(expression, typed_words))


def each_matching(expression, typed_words: list[str]) -> list[Q]:
    """La condition de chaque mot tapé, pour qui le cherche aussi ailleurs (D-793).

    Les mots ne viennent jamais tels quels de la personne : ``words`` ne garde que des lettres
    et des chiffres, et chacun est échappé."""
    if isinstance(expression, str):
        expression = F(expression)
    # Les remplacements des lettres multiples seulement si le texte en contient une : ils
    # coûtent une lecture du texte par lettre de la table, et ne changent rien autrement.
    replaced = Case(
        When(Regex(expression, _ANY_MULTIPLE), then=_replaced(expression)),
        default=expression,
        output_field=TextField(),
    )
    conditions = []
    for word, spellings in zip(typed_words, street_types(typed_words), strict=True):
        if spellings:
            whole = "|".join(map(_loose, spellings))
            conditions.append(Q(Regex(replaced, f"{_BOUNDARY}({whole}){_END}")))
        elif loose := _loose(word):
            # Même réponse que ``(^|[^a-z0-9])mot`` sur ``folded`` (essai d'équivalence).
            conditions.append(Q(Regex(replaced, _BOUNDARY + loose)))
        else:
            text = folded(expression)
            conditions.append(Q(Regex(text, rf"(^|[^a-z0-9]){re.escape(word)}")))
    return conditions


def containing(expression, typed: str) -> Q:
    """Le texte contient ce morceau, accents et majuscules ignorés ; ``%`` et ``_`` sont du
    texte (échappés par Django) ; un morceau vide ne trouve rien."""
    part = fold(typed)
    if not part:
        return Q(pk__in=[])
    return Q(Contains(folded(expression), part))
