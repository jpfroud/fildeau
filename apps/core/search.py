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
from django.db.models import F, Func, Q, TextField, Value
from django.db.models.functions import Concat, Replace
from django.db.models.lookups import Contains, Regex

# Groupes de résultats, dans l'ordre de la page (D-283).
ORDER = (
    "interventions",
    "chantiers",
    "documents",
    "immeubles",
    "demandeurs",
    "personnes",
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
    # c'est la partie chère, que ``matching`` ne fait qu'après son tri rapide.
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


# Tri rapide de ``matching`` (mesure de T042, SC-001) : chaque lettre tapée avec toutes celles
# que ``fold`` ramène à elle (« e » : « e », « E », « é », « È »…), suivie d'accents posés à part.
_SOURCES = {
    plain: plain + "".join(raw for raw, folded_char in _SINGLE.items() if folded_char == plain)
    for plain in "abcdefghijklmnopqrstuvwxyz0123456789"
}
_MARKS = f"[{_COMBINING[0]}-{_COMBINING[-1]}]*"


def _loose(word: str) -> str | None:
    """Motif du tri rapide d'un mot tapé, lu sur le texte après ``_replaced`` seulement (sans
    TRANSLATE) : il trouve tout ce que trouve la règle exacte, et un peu plus (le mot peut être
    au milieu d'un mot) ; aucun motif pour un mot qui n'est pas fait de lettres et de chiffres
    ``a-z0-9`` (la règle exacte décide seule)."""
    if not re.fullmatch(r"[a-z0-9]+", word):
        return None
    return "".join(f"[{_SOURCES[char]}]{_MARKS}" for char in word)


def words(text: str) -> list[str]:
    """Mots tapés : lettres et chiffres, sans accents ni majuscules."""
    return re.findall(r"[a-z0-9]+", fold(text))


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
    """Chaque mot tapé commence un mot du texte, dans n'importe quel ordre ; aucun mot : rien.

    Les mots ne viennent jamais tels quels de la personne : ``words`` ne garde que des lettres
    et des chiffres, et chacun est échappé."""
    if not typed_words:
        return Q(pk__in=[])
    replaced = _replaced(expression)
    text = _translated(replaced)
    # Le tri rapide d'abord : PostgreSQL lit les conditions d'un ET dans l'ordre et s'arrête à
    # la première fausse ; TRANSLATE ne se fait que sur les lignes qui restent (T042).
    quick = [Q(Regex(replaced, loose)) for word in typed_words if (loose := _loose(word))]
    exact = [Q(Regex(text, rf"(^|[^a-z0-9]){re.escape(word)}")) for word in typed_words]
    return functools.reduce(operator.and_, [*quick, *exact])


def containing(expression, typed: str) -> Q:
    """Le texte contient ce morceau, accents et majuscules ignorés ; ``%`` et ``_`` sont du
    texte (échappés par Django) ; un morceau vide ne trouve rien."""
    part = fold(typed)
    if not part:
        return Q(pk__in=[])
    return Q(Contains(folded(expression), part))
