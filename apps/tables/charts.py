"""Graphiques des statistiques (US5, research.md R6, D-347) : SVG en ligne dessiné par
``tables/_chart.html`` ; toute la géométrie est calculée ici, aucun calcul dans le gabarit.

Lisible sans couleur : chaque valeur est écrite au bout de sa barre ; la seconde série est en
hachures (motif SVG, montré dans la légende) ; l'axe zéro est marqué ; une valeur négative part
de l'autre côté de l'axe, son signe écrit. Au lecteur d'écran : ``role="img"``, un titre et une
description, puis le tableau de tous les chiffres (``Figures``).
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

WIDTH = 640
COLUMNS_HEIGHT = 220
STEPS = (1, 2, 5, 10)
ABSENT = "—"
LABEL_CHARS = 26  # nom plus long : coupé dans le graphique, entier dans le tableau


def nice_max(value: float) -> float:
    """Échelle arrondie : le plus petit 1, 2 ou 5 × 10ⁿ qui contient la valeur (1 si rien)."""
    if value <= 0:
        return 1
    power = 10 ** math.floor(math.log10(value))
    return next(step * power for step in STEPS if step * power >= value)


@dataclass(frozen=True)
class Bar:
    x: float
    y: float
    width: float
    height: float
    hatched: bool  # seconde série
    negative: bool
    text: str  # la valeur, écrite au bout de la barre
    text_x: float
    text_y: float
    anchor: str  # start, middle ou end


@dataclass(frozen=True)
class Tick:
    x: float
    y: float
    text: str
    anchor: str


@dataclass(frozen=True)
class Series:
    """Une série de valeurs : son nom (légende) et l'écriture de ses valeurs."""

    label: str
    values: tuple  # nombres, ou None quand il n'y a rien à compter
    text: Callable[[object], str] = str


@dataclass(frozen=True)
class Chart:
    uid: str  # identifiant unique dans la page : titre, description et motif en dérivent
    title: str
    description: str
    width: int
    height: int
    bars: tuple[Bar, ...]
    ticks: tuple[Tick, ...]
    zero: tuple[float, float, float, float]  # axe zéro : x1, y1, x2, y2
    legend: tuple[tuple[str, bool], ...] = ()  # (nom de la série, hachures)

    @property
    def hatched(self) -> bool:
        return any(hatched for _label, hatched in self.legend)


@dataclass(frozen=True)
class Figures:
    """Le tableau des chiffres d'un graphique : 100 % de ses valeurs, avec leurs en-têtes."""

    caption: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def _text(series: Series, value) -> str:
    return ABSENT if value is None else series.text(value)


def columns(uid: str, title: str, description: str, labels: Sequence[str], series) -> Chart:
    """Barres verticales, un groupe par mois ; la seconde série en hachures."""
    top, bottom, side = 22, 26, 8
    plot = COLUMNS_HEIGHT - top - bottom
    numbers = [float(value) for item in series for value in item.values if value is not None]
    scale = nice_max(max(numbers, default=0))
    group = (WIDTH - 2 * side) / len(labels)
    width = group * 0.7 / len(series)
    bars, ticks = [], []
    for index, label in enumerate(labels):
        left = side + index * group + group * 0.15
        for rank, item in enumerate(series):
            value = item.values[index]
            height = 0 if value is None else float(value) / scale * plot
            x = left + rank * width
            y = top + plot - height
            bars.append(
                Bar(
                    round(x, 1),
                    round(y, 1),
                    round(width - 2, 1),
                    round(height, 1),
                    rank == 1,
                    False,
                    _text(item, value),
                    round(x + width / 2 - 1, 1),
                    round(y - 4, 1),
                    "middle",
                )
            )
        ticks.append(
            Tick(round(side + index * group + group / 2, 1), COLUMNS_HEIGHT - 8, label, "middle")
        )
    legend = (
        tuple((item.label, rank == 1) for rank, item in enumerate(series))
        if len(series) > 1
        else ()
    )
    zero = (side, top + plot, WIDTH - side, top + plot)
    return Chart(
        uid, title, description, WIDTH, COLUMNS_HEIGHT, tuple(bars), tuple(ticks), zero, legend
    )


def _short(label: str) -> str:
    return label if len(label) <= LABEL_CHARS else f"{label[: LABEL_CHARS - 1]}…"


def rows(uid: str, title: str, description: str, labels: Sequence[str], series: Series) -> Chart:
    """Barres horizontales, une par nom ; une valeur négative part à gauche de l'axe zéro et
    s'écrit à droite de l'axe, avec son signe."""
    row, top, bottom, names, values = 26, 6, 6, 180, 100
    height = top + bottom + row * max(len(labels), 1)
    left, right = names, WIDTH - values
    numbers = [float(value) for value in series.values]
    positive = nice_max(max(numbers, default=0)) if any(n > 0 for n in numbers) else 0
    negative = nice_max(-min(numbers, default=0)) if any(n < 0 for n in numbers) else 0
    if positive == negative == 0:
        positive = 1
    unit = (right - left) / (positive + negative)
    zero_x = left + negative * unit
    bars, ticks = [], []
    for index, (label, value, number) in enumerate(
        zip(labels, series.values, numbers, strict=True)
    ):
        y = top + index * row
        width = abs(number) * unit
        x = zero_x if number >= 0 else zero_x - width
        text_x = x + width + 4 if number >= 0 else zero_x + 4
        bars.append(
            Bar(
                round(x, 1),
                round(y + 4, 1),
                round(width, 1),
                row - 8,
                False,
                number < 0,
                series.text(value),
                round(text_x, 1),
                round(y + row / 2 + 4, 1),
                "start",
            )
        )
        ticks.append(Tick(left - 8, round(y + row / 2 + 4, 1), _short(label), "end"))
    zero = (round(zero_x, 1), top, round(zero_x, 1), height - bottom)
    return Chart(uid, title, description, WIDTH, height, tuple(bars), tuple(ticks), zero)
