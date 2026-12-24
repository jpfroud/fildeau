"""Graphiques des statistiques (US5, research.md R6, D-347) : SVG en ligne dessiné par
``tables/_chart.html`` ; toute la géométrie est calculée ici, aucun calcul dans le gabarit.

La plus grande valeur remplit la hauteur ou la largeur du graphique (F14) : aucun axe chiffré,
chaque valeur est écrite au bout de sa barre. Lisible sans couleur : la seconde série est en
hachures (motif SVG, montré dans la légende) ; l'axe zéro est marqué ; une valeur négative part
de l'autre côté de l'axe, son signe écrit. Au lecteur d'écran : ``role="img"``, un titre et une
description, puis le tableau de tous les chiffres (``Figures``), replié sous « Voir les
chiffres ».

Au téléphone (relecture du vrai Safari d'iPhone, R-15), le graphique large rendait ses textes à
6 px environ : chaque graphique a sa variante ``phone``, une rangée par libellé et une barre par
série, 320 de large et des textes de 16 (12 px au moins sur un écran de 320 px). À l'ordinateur
(recette R55-10, D-806), 520 de large, pour deux graphiques par rangée dès 1280 px ; un nom de
personne ou de chantier s'écrit entier au-dessus de sa barre, sur plusieurs lignes au besoin.
"""

import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

WIDTH = 520
WIDE_CHAR = 8.4  # largeur d'un caractère de 14 au plus (0,6 em)
COLUMNS_HEIGHT = 250
ABSENT = "—"
STUB = 2  # hauteur d'une barre d'un zéro mesuré (un délai « le jour même »), sans chiffre
PHONE_WIDTH = 320
PHONE_CHAR = 9.6  # largeur d'un caractère de 16 au plus (0,6 em), pour réserver la place


def scale_of(value: float) -> float:
    """Échelle du graphique : la plus grande valeur elle-même (F14), 1 s'il n'y a rien."""
    return value if value > 0 else 1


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
    # Un zéro est une mesure (un délai « le jour même ») : une barre très courte, sans chiffre,
    # pour ne pas le confondre avec un mois sans valeur (relecture du 22.12.2026). Sinon, un zéro
    # est une barre vide (rien à compter).
    zero_is_value: bool = False


def _length(series: Series, value, length: float) -> float:
    """Longueur d'une barre : un zéro mesuré garde ``STUB``, une valeur absente n'a rien."""
    if value is None or not series.zero_is_value:
        return length
    return max(length, STUB)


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
    phone: Chart | None = None  # même graphique, dessiné pour le téléphone (R-15)

    @property
    def hatched(self) -> bool:
        return any(hatched for _label, hatched in self.legend)


@dataclass(frozen=True)
class Figures:
    """Le tableau des chiffres d'un graphique : 100 % de ses valeurs, avec leurs en-têtes."""

    caption: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    total: tuple[str, ...] = ()  # recette R55-6 : la ligne de toute la période, en pied


def _text(series: Series, value) -> str:
    return ABSENT if value is None else series.text(value)


def _bar_text(series: Series, value) -> str:
    """Valeur au-dessus d'une barre verticale : rien sur une barre vide, zéro ou sans valeur
    (relecture du 22.12.2026) ; le tableau des chiffres les donne toutes."""
    return "" if value is None or float(value) == 0 else series.text(value)


def columns(uid: str, title: str, description: str, labels: Sequence[str], series) -> Chart:
    """Barres verticales, un groupe par mois ; la seconde série en hachures."""
    top, bottom, side = 32, 40, 4
    plot = COLUMNS_HEIGHT - top - bottom
    numbers = [float(value) for item in series for value in item.values if value is not None]
    scale = scale_of(max(numbers, default=0))
    group = (WIDTH - 2 * side) / len(labels)
    width = group * 0.92 / len(series)
    bars, ticks = [], []
    above = None  # hauteur de la valeur voisine, pour que deux nombres ne se touchent pas
    for index, label in enumerate(labels):
        left = side + index * group + group * 0.04
        for rank, item in enumerate(series):
            value = item.values[index]
            height = _length(item, value, 0 if value is None else float(value) / scale * plot)
            x = left + rank * width
            y = top + plot - height
            text = _bar_text(item, value)
            text_y = y - 4
            if text and above is not None and above >= 28 and abs(text_y - above) < 14:
                text_y = above - 14
            above = text_y if len(text) > 2 else None
            bars.append(
                Bar(
                    round(x, 1),
                    round(y, 1),
                    round(width - 2, 1),
                    round(height, 1),
                    rank == 1,
                    False,
                    text,
                    round(x + width / 2 - 1, 1),
                    round(text_y, 1),
                    "middle",
                )
            )
        # Le mois, puis l'année une fois, sous le premier mois et sous chaque nouvelle année.
        month, _space, year = label.rpartition(" ")
        middle = round(side + index * group + group / 2, 1)
        ticks.append(Tick(middle, COLUMNS_HEIGHT - 24, month or label, "middle"))
        if month and (index == 0 or labels[index - 1].rpartition(" ")[2] != year):
            ticks.append(Tick(middle, COLUMNS_HEIGHT - 8, f"20{year}", "middle"))
    legend = (
        tuple((item.label, rank == 1) for rank, item in enumerate(series))
        if len(series) > 1
        else ()
    )
    zero = (side, top + plot, WIDTH - side, top + plot)
    return Chart(
        uid,
        title,
        description,
        WIDTH,
        COLUMNS_HEIGHT,
        tuple(bars),
        tuple(ticks),
        zero,
        legend,
        phone(uid, title, description, labels, series, blank_empty=True),
    )


def rows(uid: str, title: str, description: str, labels: Sequence[str], series: Series) -> Chart:
    """Barres horizontales, une par nom, le nom entier au-dessus ; une valeur négative part à
    gauche de l'axe zéro, son signe écrit."""
    wide = _bands(uid, title, description, labels, [series], WIDTH, WIDE_CHAR)
    return replace(wide, phone=phone(uid, title, description, labels, [series]))


def phone(
    uid: str, title: str, description: str, labels: Sequence[str], series, *, blank_empty=False
) -> Chart:
    """Variante du téléphone (R-15) : les mêmes rangées, 320 de large, textes de 16."""
    text = _bar_text if blank_empty else _text
    return _bands(
        f"{uid}-tel", title, description, labels, series, PHONE_WIDTH, PHONE_CHAR, text=text
    )


def _bands(
    uid: str,
    title: str,
    description: str,
    labels: Sequence[str],
    series,
    full: int,
    char: float,
    *,
    text=_text,
) -> Chart:
    """Par libellé (mois, personne, chantier), son nom entier puis une barre par série, la seconde
    en hachures. Chaque valeur s'écrit au bout de sa ligne, à droite, sans jamais toucher une
    barre ; le nom se tient du côté le plus large de l'axe zéro, qu'il ne croise jamais. Une
    valeur négative part à gauche de l'axe."""
    texts = [text(item, value) for item in series for value in item.values]
    values = min(200, round(max((len(text) for text in texts), default=1) * char) + 10)
    line, bar, gap, after, top, left = 20, 14, 5, 10, 4, 2
    right = full - values
    numbers = [float(value) for item in series for value in item.values if value is not None]
    positive = scale_of(max(numbers, default=0)) if any(n > 0 for n in numbers) else 0
    negative = scale_of(-min(numbers, default=0)) if any(n < 0 for n in numbers) else 0
    if positive == negative == 0:
        positive = 1
    unit = (right - left) / (positive + negative)
    zero_x = left + negative * unit
    after_axis = full - zero_x >= zero_x
    room = int((max(full - zero_x, zero_x) - 6) // char)
    name_x, anchor = (zero_x + 6, "start") if after_axis else (zero_x - 6, "end")
    bars, ticks = [], []
    y0 = top
    for index, label in enumerate(labels):
        lines = textwrap.wrap(label, room) or [label]
        for rank, words in enumerate(lines):
            ticks.append(Tick(round(name_x, 1), y0 + 15 + rank * line, words, anchor))
        head = y0 + line * len(lines)
        for rank, item in enumerate(series):
            value = item.values[index]
            number = 0.0 if value is None else float(value)
            width = _length(item, value, abs(number) * unit)
            x = zero_x if number >= 0 else zero_x - width
            y = head + rank * (bar + gap)
            bars.append(
                Bar(
                    round(x, 1),
                    y,
                    round(width, 1),
                    bar,
                    rank == 1,
                    number < 0,
                    text(item, value),
                    full - 1,
                    y + 12,
                    "end",
                )
            )
        y0 = head + bar * len(series) + gap * (len(series) - 1) + after
    height = y0 + top
    legend = (
        tuple((item.label, rank == 1) for rank, item in enumerate(series))
        if len(series) > 1
        else ()
    )
    zero = (round(zero_x, 1), top, round(zero_x, 1), height - top)
    return Chart(uid, title, description, full, height, tuple(bars), tuple(ticks), zero, legend)
