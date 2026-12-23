"""Colonnes et tableaux du bureau (lot F15, data-model.md « Colonnes d'un tableau », D-345).

Chaque tableau déclare ses colonnes une fois ; elles servent à l'écran, au tri et à l'export.
Une colonne ``direction`` est retirée pour le Bureau avant tout le reste : elle n'existe ni à
l'écran, ni dans le fichier, ni comme clé de tri (une clé inconnue ou interdite donne l'ordre
par défaut, comme si elle était absente). Le tri se fait en Python sur les lignes déjà lues :
stable, croissant ou décroissant, valeurs vides toujours en dernier. Une valeur absente s'écrit
« — » à l'écran et laisse la cellule vide dans le fichier, jamais 0.
"""

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from django.core.paginator import Page, Paginator
from django.http import QueryDict

from apps.core.templatetags.french import count_text
from apps.core.templatetags.texts import chf_text
from apps.interventions.models import duration_label

KINDS = frozenset({"text", "link", "int", "money", "minutes", "date", "days", "profit"})
ROLES = frozenset({"office", "direction"})
ORDERS = ("asc", "desc")
PAGE_SIZE = 50
ABSENT = "—"
# Paramètres de l'adresse (contracts/routes.md) : tri, ordre et page.
SORT, ORDER, PAGE = "tri", "ordre", "page"


@dataclass(frozen=True)
class Column:
    """Une colonne : clé stable en anglais, titre en français, sorte, rôle et tri."""

    key: str
    label: str
    kind: str = "text"
    roles: str = "office"
    sortable: bool = True
    note: str = ""  # phrase sous le tableau quand la colonne est montrée (décision 20)
    tone: str | None = None  # valeur montrée dans une pastille de cette couleur (G10, « Retard »)
    wide: bool = False  # nom ou lieu : 16 rem au moins, coupé entre les mots (G8)
    nowrap: bool = False  # numéro : sur une ligne, jamais coupé à ses tirets
    card_label: str = ""  # titre dans la carte jusqu'à 1023 px, s'il dit plus que la colonne
    short_label: str = ""  # titre au téléphone, s'il faut plus court (décision 23, « Suppl. »)
    export_label: str = ""  # titre de l'export, s'il a été décidé autrement (D-470)
    export_key: str = ""  # valeur de l'export, si elle reste celle d'avant (D-586, D-470)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"Sorte de colonne inconnue : {self.kind}")
        if self.roles not in ROLES:
            raise ValueError(f"Colonne pour un rôle inconnu : {self.roles}")


@dataclass(frozen=True)
class Link:
    """Valeur d'une colonne ``link`` : le texte montré et l'adresse de la fiche."""

    text: str
    url: str
    order: str = ""  # ce qui le range, s'il ne se range pas comme il s'écrit


@dataclass(frozen=True)
class Pill:
    """Valeur d'état montrée dans sa pastille, de la couleur de l'état (``ok``, ``warn``,
    ``live``, ``late``, ``off`` ou vide pour le bleu ciel), comme partout ailleurs (G10) ;
    son mot seul dans le fichier."""

    text: str
    tone: str = ""


@dataclass(frozen=True)
class Note:
    """Valeur absente avec sa raison (« Heures pas disponibles ») : écrite à l'écran, cellule
    vide dans le fichier, triée avec les valeurs vides."""

    text: str


@dataclass(frozen=True)
class Table:
    """Un tableau : son nom dans l'adresse de l'export, son titre, ses colonnes, son ordre par
    défaut et les phrases d'un tableau vide (rien pour ces filtres, rien encore)."""

    slug: str
    title: str
    columns: tuple[Column, ...]
    sort: str
    order: str = "asc"
    empty: str = "Aucune ligne ne correspond à ces filtres."
    # Rien du tout encore, quels que soient les filtres (cahier de recette) ; vide : ``empty``.
    nothing: str = ""
    # Par où commencer quand il n'y a rien du tout (recette, P50-9) : nom d'adresse et texte du
    # bouton de la carte vide.
    start: tuple[str, str] | None = None
    # Page de travail du même nom (G9) : nom d'adresse et texte du lien sous le tableau.
    related: tuple[str, str] | None = None
    # Recette R55-4 : sans tri demandé, l'ordre de la source (les chantiers suivis d'abord) ;
    # ``sort`` reste la colonne d'un premier clic.
    source_order: bool = False
    # Recette R37-6 et R55-7 (D-786) : colonnes gardées en vue à gauche quand le tableau glisse,
    # à l'ordinateur ; deux pour « Chantiers » (le nom et le numéro).
    frozen: int = 1
    # Une liste : une carte par ligne jusqu'à 1023 px (R-16, décision 13, R-113). Un tableau de
    # chiffres (« Heures par mois ») reste un tableau, sa première colonne fixe.
    cards: bool = True

    def __post_init__(self):
        default = next((column for column in self.columns if column.key == self.sort), None)
        if default is None or not default.sortable or default.roles != "office":
            raise ValueError(f"Colonne de tri par défaut impossible : {self.sort}")
        if self.order not in ORDERS:
            raise ValueError(f"Ordre inconnu : {self.order}")

    def columns_for(self, user) -> tuple[Column, ...]:
        """Les colonnes que ce compte voit, dans l'ordre du tableau."""
        return tuple(column for column in self.columns if user.allows(column.roles))


@dataclass(frozen=True)
class Ordering:
    key: str
    order: str


def ordering(table: Table, columns: Sequence[Column], params: QueryDict) -> Ordering:
    """Tri demandé dans l'adresse, seulement sur une colonne triable que le rôle voit."""
    key = params.get(SORT, "")
    if key not in {column.key for column in columns if column.sortable}:
        return Ordering("", "asc") if table.source_order else Ordering(table.sort, table.order)
    order = params.get(ORDER, "")
    return Ordering(key, order if order in ORDERS else "asc")


def _empty(value) -> bool:
    return value is None or value == "" or isinstance(value, Note)


def _plain(text: str) -> str:
    """Texte comparé sans majuscules ni accents (« Élise » entre « Denis » et « Fanny »)."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold()


DIGITS = re.compile(r"(\d+)")


def _natural(text: str) -> list:
    """Texte trié comme on le lit : « CH-2026-9 » avant « CH-2026-10 », « 3 / 5 » avant
    « 10 / 12 » (les nombres comparés en nombres, le reste sans accents ni majuscules)."""
    return [int(part) if index % 2 else part for index, part in enumerate(DIGITS.split(text))]


def _sort_value(value):
    if isinstance(value, Pill):
        return _natural(_plain(value.text))
    if isinstance(value, Link):
        return _natural(_plain(value.order or value.text))
    if isinstance(value, str):
        return _natural(_plain(value))
    return value


def sort_rows(rows: Sequence[dict], columns: Sequence[Column], wanted: Ordering) -> list[dict]:
    """Lignes triées sur la colonne demandée ; les égales gardent l'ordre de la source, gardé
    tout entier sans colonne demandée (``Table.source_order``)."""
    if not wanted.key:
        return list(rows)
    present = [row for row in rows if not _empty(row.get(wanted.key))]
    absent = [row for row in rows if _empty(row.get(wanted.key))]
    present.sort(key=lambda row: _sort_value(row[wanted.key]), reverse=wanted.order == "desc")
    return present + absent


def paginate(rows: Sequence[dict], number) -> Page:
    """Page demandée de 50 lignes ; un numéro faux donne la première, trop grand la dernière."""
    return Paginator(rows, PAGE_SIZE).get_page(number)


@dataclass(frozen=True)
class Cell:
    kind: str
    text: str
    url: str = ""
    pill: bool = False
    tone: str = ""
    wide: bool = False
    nowrap: bool = False
    label: str = ""  # titre de la colonne, écrit devant la valeur au téléphone (R-16)

    @property
    def absent(self) -> bool:
        return self.text == ABSENT


def money_text(amount: Decimal) -> str:
    """« CHF 48'763.20 » : même écriture que le devis et le suivi financier (D-391)."""
    return chf_text(amount)


def profit_text(amount: Decimal) -> str:
    """Rentabilité : « CHF 16'504.00 », une perte « Perte de CHF 1'200.50 » (décision 20, D-334,
    écriture de D-391)."""
    return f"Perte de {money_text(-amount)}" if amount < 0 else money_text(amount)


def minutes_text(minutes: int) -> str:
    """« 96 h 30 », « 45 min » ou « 0 h » (même écriture que les heures du lot F6) ; les heures
    groupées par milliers, « 1'964 h 19 » (R-89)."""
    if not minutes:
        return "0 h"
    hours, rest = divmod(minutes, 60)
    if hours < 1000:
        return duration_label(minutes)
    grouped = count_text(hours)
    return f"{grouped} h {rest:02d}" if rest else f"{grouped} h"


def days_text(days: int) -> str:
    """« Aujourd'hui » pour zéro jour (F12), « 1 jour », « 12 jours »."""
    if days == 0:
        return "Aujourd'hui"
    return f"{days} jour" if abs(days) == 1 else f"{count_text(days)} jours"


def steps_text(done: int, total: int) -> str:
    """Avancement d'un chantier en mots (G10) : « 1 étape sur 3 », « Aucune étape »."""
    if not total:
        return "Aucune étape"
    return f"{done} étape{'s' if done > 1 else ''} sur {total}"


TEXTS = {
    "money": money_text,
    "profit": profit_text,
    "minutes": minutes_text,
    "days": days_text,
    "date": lambda day: f"{day:%d.%m.%Y}",
    "int": str,
    "text": str,
    "link": str,  # une ligne de total : « Total » sans lien
}


def cell(column: Column, value) -> Cell:
    """Cellule montrée : texte écrit selon la sorte, adresse d'un lien, « — » si absente, ou la
    raison de son absence."""
    if isinstance(value, Note):
        return Cell(column.kind, value.text)
    if _empty(value):
        return Cell(column.kind, ABSENT)
    if isinstance(value, Link):
        return Cell(column.kind, value.text or ABSENT, value.url)
    if isinstance(value, Pill):
        return Cell(column.kind, value.text, pill=True, tone=value.tone)
    if column.tone is not None:
        return Cell(column.kind, TEXTS[column.kind](value), pill=True, tone=column.tone)
    return Cell(column.kind, TEXTS[column.kind](value))


def display_rows(rows: Sequence[dict], columns: Sequence[Column]) -> list[list[Cell]]:
    return [[_shown(column, row.get(column.key)) for column in columns] for row in rows]


def _shown(column: Column, value) -> Cell:
    return replace(
        cell(column, value),
        wide=column.wide,
        nowrap=column.nowrap,
        label=column.card_label or column.label,
    )


def file_value(column: Column, value) -> str | date | Decimal:
    """Valeur du fichier (research.md R8) : montants, heures décimales et nombres en vrais
    nombres, dates en dates, textes tels quels (le tableur partagé les neutralise) ; une
    valeur absente laisse la cellule vide."""
    if _empty(value):
        return ""
    if isinstance(value, Link | Pill):
        return value.text
    if column.kind == "minutes":
        # Recette R55-2 (D-659) : la valeur exacte, affichée à deux décimales, comme l'export du
        # mois (D-269) ; la somme faite dans le tableur retombe sur la ligne « Total ».
        return Decimal(value) / Decimal(60)
    if column.kind in {"int", "days"}:
        # Recette R55-3 (D-659) : un nombre de jours ou de travaux s'écrit sans décimales.
        number = Decimal(value)
        return int(number) if number == number.to_integral_value() else number
    if column.kind in {"money", "profit", "date"}:
        return value
    return str(value)


def file_rows(rows: Sequence[dict], columns: Sequence[Column]) -> list[list]:
    return [
        [file_value(column, row.get(column.export_key or column.key)) for column in columns]
        for row in rows
    ]


@dataclass(frozen=True)
class Head:
    column: Column
    url: str
    sort: str  # « ascending », « descending » ou vide (aria-sort)
    width: int = 0  # largeur la plus petite, en rem (tbl-w…), 0 sinon (recette R55-9)


def heads(columns: Sequence[Column], wanted: Ordering, params: QueryDict) -> list[Head]:
    """Titres des colonnes : lien de tri qui garde les filtres et revient à la première page ;
    sur la colonne triée, le lien inverse l'ordre."""
    found = []
    for column in columns:
        if not column.sortable:
            found.append(Head(column, "", ""))
            continue
        current = column.key == wanted.key
        query = params.copy()
        query.pop(PAGE, None)
        query[SORT] = column.key
        query[ORDER] = "desc" if current and wanted.order == "asc" else "asc"
        sort = ""
        if current:
            sort = "ascending" if wanted.order == "asc" else "descending"
        # Recette R55-1 (D-786) : après un tri, la page s'ouvre sur le titre trié.
        found.append(Head(column, f"?{query.urlencode()}#col-{column.key}", sort))
    return found


# Recette R55-9 (D-786) : à l'ordinateur, une colonne de texte est assez large pour que chaque
# texte de la page y tienne en deux lignes, coupées au meilleur espace : par paliers de 2 rem, de
# 8 à 20 rem (tbl-w…). Un texte de plus de 12 caractères en a besoin dès qu'un tableau plus large
# que son cadre serre chaque colonne à son plus long mot.
CHAR_REM = 0.5  # largeur d'un caractère de la police des tableaux, en rem, avec de la marge
PADDING_REM = 1.2


def _two_lines(text: str) -> int:
    """Caractères de la plus longue de deux lignes, coupées au meilleur espace."""
    words = text.split()
    best = len(text)
    for cut in range(1, len(words)):
        best = min(best, max(len(" ".join(words[:cut])), len(" ".join(words[cut:]))))
    return best


def with_widths(heads: list[Head], rows: Sequence[Sequence[Cell]], frozen: int) -> list[Head]:
    """Titres avec la largeur de leur colonne de texte ; jamais pour la première d'un tableau à
    deux colonnes gardées, de largeur fixe (la seconde se place à côté)."""
    found = []
    for index, head in enumerate(heads):
        width = 0
        texts = [row[index].text for row in rows]
        if (
            head.column.kind in {"text", "link"}
            and not head.column.nowrap
            and not (frozen > 1 and index == 0)
            and max(map(len, texts), default=0) > 12
        ):
            wanted = max(map(_two_lines, texts)) * CHAR_REM + PADDING_REM
            width = min(20, max(8, 2 * math.ceil(wanted / 2)))
        found.append(replace(head, width=width))
    return found


def query_without_page(params: QueryDict) -> str:
    """Filtres et tri de l'adresse, sans la page : pour les pages et les liens d'export."""
    query = params.copy()
    query.pop(PAGE, None)
    return query.urlencode()
