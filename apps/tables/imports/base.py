"""Ce que déclare une sorte d'import (US6, T035, D-343, D-344 ; data-model.md « Import »).

Une sorte nomme ses colonnes et la lecture de chacune ; ``check`` lit une ligne et note chaque
refus avec sa colonne ; ``key`` donne sa clé de doublon dans le fichier ; ``look_up`` dit, par
lots, si chaque ligne valide est déjà dans Fildeau (``PRESENT``), à créer (``NEW``) ou en
erreur (un ``Problem``) ; ``create`` crée ce qui manque par les fonctions des apps, dont les
refus deviennent des erreurs de la ligne (``problems``). Le déroulé (``flow.py``) enchaîne le
tout. Les clés comparent sans majuscules en Python (``casefold``), pour ne pas dépendre de la
langue de la base.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError

from . import reading, values

NEW, PRESENT = "new", "present"
REQUIRED = "Cette valeur est obligatoire."
EXAMPLE = "C'est la ligne d'exemple du modèle : remplacez-la par vos données ou supprimez-la."


def too_long(limit: int) -> str:
    return f"{limit} caractères au plus."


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


@dataclass(frozen=True)
class Problem:
    column: str  # « » : la ligne entière
    reason: str


@dataclass
class Line:
    """Une ligne du fichier : son numéro, ses cellules par titre, ses valeurs et ses refus."""

    number: int
    cells: dict
    values: dict = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)

    def refuse(self, column: str, reason: str) -> None:
        self.problems.append(Problem(column, reason))


class Kind:
    slug = ""
    title = ""
    one = ""  # « article »
    many = ""  # « articles »
    feminine = False  # accord du résumé : « créées », « déjà présentes »
    columns: tuple[Column, ...] = ()
    notes: tuple[str, ...] = ()
    # Lignes au plus dans un fichier ; une sorte lourde en prend moins, pour que la vérification
    # et l'import restent loin des 60 s du serveur (D-646).
    max_rows = reading.MAX_ROWS

    @property
    def declared(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns)

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns if column.required)

    def check(self, line: Line) -> None:
        """Chaque colonne lue, obligatoire et longueur contrôlées, puis les règles de la sorte."""
        for column in self.columns:
            try:
                value = column.read(line.cells.get(column.title))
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
        if all(values.text(line.cells.get(c.title)) == c.example for c in self.columns):
            line.refuse("", EXAMPLE)  # la ligne d'exemple du modèle n'est jamais importée

    def rules(self, line: Line) -> None:
        """Règles entre colonnes, après la lecture de chacune."""

    def key(self, row: dict) -> tuple:
        raise NotImplementedError

    def look_up(self, lines: list[Line]) -> list:
        raise NotImplementedError

    def announce(self, lines: list[Line]) -> list[str]:
        """Ce que l'aperçu annonce en plus des lignes (par exemple les familles à créer)."""
        return []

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
