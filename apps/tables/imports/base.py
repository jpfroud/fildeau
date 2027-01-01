"""Ce que déclare une sorte d'import (US6, T035, D-343, D-344 ; data-model.md « Import »).

Une sorte nomme ses colonnes et la lecture de chacune ; ``check`` lit une ligne et note chaque
refus avec sa colonne ; ``key`` donne sa clé de doublon dans le fichier ; ``look_up`` dit, par
lots, si chaque ligne valide est déjà dans Fildeau (``PRESENT``), à créer (``NEW``) ou en
erreur (un ``Problem``) ; ``create`` crée ce qui manque par les fonctions des apps, dont les
refus deviennent des erreurs de la ligne (``problems``). Le déroulé (``flow.py``) enchaîne le
tout. Les clés comparent sans majuscules en Python (``casefold``), pour ne pas dépendre de la
langue de la base.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, time

from django.core.exceptions import ValidationError

from apps.directory import addresses

from . import reading, values

NEW, PRESENT = "new", "present"
# Marque d'une ligne dont la fiche déjà là reçoit ce qui lui manque (R56-1, D-731).
FILLED = "filled"
REQUIRED = "Cette valeur est obligatoire."
EXAMPLE = "C'est la ligne d'exemple du modèle : remplacez-la par vos données ou supprimez-la."


def too_long(limit: int) -> str:
    return f"{limit} caractères au plus."


SHOWN_LINES = 20


def line_numbers(numbers: list[int]) -> str:
    """« 4 », « 2, 5 et 9 » ; au-delà de 20 numéros : « 2, 3, … 21 et 5 autres »."""
    shown = [str(number) for number in numbers[:SHOWN_LINES]]
    rest = len(numbers) - len(shown)
    if rest:
        return f"{', '.join(shown)} et {rest} autre{'s' if rest > 1 else ''}"
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} et {shown[-1]}"


def at_lines(numbers: list[int]) -> str:
    """« Ligne 4 », « Lignes 2, 5 et 9 »."""
    return f"Ligne{'s' if numbers[1:] else ''} {line_numbers(numbers)}"


def address_text(row: dict) -> str:
    """L'adresse d'une ligne sur une seule ligne d'écran ; « » sans adresse."""
    if not row.get("street"):
        return ""
    keys = ("street", "number", "postal_code", "city")
    return addresses.written(**{key: row[key] for key in keys}).replace("\n", ", ")


def same(text: str) -> str:
    """Un texte comparé sans majuscules (règle des noms du dépôt et des chantiers)."""
    return text.casefold()


@dataclass(frozen=True)
class Column:
    title: str
    key: str
    required: bool = False
    read: Callable = values.text
    limit: int | None = None
    example: str = ""
    # Les autres noms sous lesquels un fichier fait à la main l'écrit, le préféré d'abord (D-734).
    names: tuple[str, ...] = ()
    added: bool = False  # venue après les premiers modèles : un modèle d'avant ne l'a pas


@dataclass(frozen=True)
class Problem:
    column: str  # « » : la ligne entière
    reason: str


@dataclass
class Line:
    """Une ligne du fichier : son numéro, ses cellules par titre (``origins`` : le titre du fichier
    d'où vient chacune), ses valeurs, ses refus, ses marques (ce que l'aperçu dit d'elle sans la
    refuser) et ce qui n'en est pas repris (``left``, R56-12, D-734)."""

    number: int
    cells: dict
    values: dict = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    marks: set[str] = field(default_factory=set)
    origins: dict[str, str] = field(default_factory=dict)
    left: list[str] = field(default_factory=list)

    def refuse(self, column: str, reason: str) -> None:
        self.problems.append(Problem(column, reason))

    def leave(self, column: str, why: str) -> None:
        self.left.append(f"la colonne « {column} » n'est pas reprise, {why}.")


class Kind:
    slug = ""
    title = ""
    one = ""  # « article »
    many = ""  # « articles »
    feminine = False  # accord du résumé : « créées », « déjà présentes »
    columns: tuple[Column, ...] = ()
    named = ""  # la colonne qui dit de qui ou de quoi parle une ligne (R56-7, D-734)
    # Colonnes reconnues dans un fichier, absentes du modèle : titre et autres noms ; ``prepare`` en
    # remplit celles du modèle. ``instead`` : celle qui peut en remplacer une obligatoire.
    extras: dict[str, tuple[str, ...]] = {}
    instead: dict[str, str] = {}
    notes: tuple[str, ...] = ()
    shown: tuple[str, ...] = ()  # titres des lignes montrées à l'aperçu (R56-6, D-733)
    # Après l'import : le lien vers la liste de ce qu'il a créé, ou seulement complété, sa route et
    # les filtres qui la montrent en entier.
    created_link = ""
    completed_link = ""
    list_route = ""
    list_filters = ""
    # Lignes au plus dans un fichier ; une sorte lourde en prend moins, pour que la vérification
    # et l'import restent loin des 60 s du serveur (D-646).
    max_rows = reading.MAX_ROWS

    @property
    def declared(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns)

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns if column.required)

    @property
    def names(self) -> dict[str, tuple[str, ...]]:
        """Chaque titre reconnu dans un fichier, avec ses autres noms."""
        return {column.title: column.names for column in self.columns} | self.extras

    @property
    def needed(self) -> list[tuple[str, ...]]:
        """Chaque colonne obligatoire, avec celle qui peut la remplacer."""
        return [
            (title, self.instead[title]) if title in self.instead else (title,)
            for title in self.required
        ]

    def prepare(self, line: Line) -> None:
        """Les colonnes du modèle remplies d'après ``extras``, avant la lecture de chacune."""

    def check(self, line: Line) -> None:
        """Chaque colonne lue, obligatoire et longueur contrôlées, puis les règles de la sorte."""
        self.prepare(line)
        for column in self.columns:
            cell = line.cells.get(column.title)
            if isinstance(cell, date | time) and column.read is not values.day:
                line.refuse(column.title, values.AS_DATE)  # « 3-5 » tapé dans Excel (D-890)
                continue
            try:
                value = column.read(cell)
            except ValidationError as error:
                line.refuse(column.title, error.messages[0])
                continue
            if value is None or value == "":
                if column.required:
                    line.refuse(column.title, REQUIRED)
            elif column.limit and len(value) > column.limit:
                line.refuse(column.title, too_long(column.limit))
                continue
            line.values[column.key] = value
        self.rules(line)
        if self._is_example(line):
            line.refuse("", EXAMPLE)  # la ligne d'exemple du modèle n'est jamais importée

    def _is_example(self, line: Line) -> bool:
        """L'exemple du modèle d'aujourd'hui, ou d'un modèle d'avant sans ses nouvelles colonnes."""
        return all(
            values.text(line.cells.get(column.title)) == column.example
            for column in self.columns
            if not column.added or column.title in line.cells
        )

    def rules(self, line: Line) -> None:
        """Règles entre colonnes, après la lecture de chacune."""

    def key(self, row: dict) -> tuple:
        raise NotImplementedError

    def look_up(self, lines: list[Line]) -> list:
        raise NotImplementedError

    def announce(self, lines: list[Line], present: Sequence[Line] = ()) -> list[str]:
        """Ce que l'aperçu annonce en plus des lignes (par exemple les familles à créer) ;
        ``lines`` : celles qui seront écrites, ``present`` : celles laissées de côté."""
        return []

    def show(self, line: Line) -> tuple[str, ...]:
        """La ligne telle qu'elle sera enregistrée : un texte par titre de ``shown``, « » si rien
        n'est à écrire là."""
        raise NotImplementedError

    def create(self, row: dict, *, actor) -> None:
        raise NotImplementedError

    def problems(self, error: ValidationError) -> list[Problem]:
        """Les refus d'une fonction d'une app, chacun sous sa colonne (« » sinon)."""
        if not hasattr(error, "error_dict"):
            return [Problem("", message) for message in error.messages]
        titles = {column.key: column.title for column in self.columns}
        return [
            Problem(titles.get(name, ""), message)
            for name, messages in error.message_dict.items()
            for message in messages
        ]
