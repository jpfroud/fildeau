"""Répartition des fichiers d'essais en parties jouées en parallèle par la CI (D-873).

Chaque fichier va, entier, dans une seule partie : du plus gros au plus petit, toujours dans la
partie la moins chargée. La taille du fichier sert de mesure : elle suit assez bien la durée, et
aucune liste n'est à tenir à jour. Le même ensemble de fichiers donne toujours la même répartition.
"""

import argparse
from collections.abc import Iterable
from pathlib import Path


def parse(value: str) -> tuple[int, int]:
    """« 2/3 » : la deuxième partie sur trois."""
    number, _, total = value.partition("/")
    if not (number.isdecimal() and total.isdecimal() and 1 <= int(number) <= int(total)):
        raise argparse.ArgumentTypeError("partie attendue : N/TOTAL, par exemple 2/3")
    return int(number), int(total)


def split(files: Iterable[Path], total: int) -> list[set[Path]]:
    """Les fichiers de chaque partie : ensembles disjoints, dont la réunion est ``files``."""
    found: list[set[Path]] = [set() for _ in range(total)]
    loads = [0] * total
    for path in sorted(files, key=lambda path: (-path.stat().st_size, path.as_posix())):
        lightest = loads.index(min(loads))
        found[lightest].add(path)
        loads[lightest] += path.stat().st_size
    return found
