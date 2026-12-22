#!/usr/bin/env python3
"""Fabrique les icônes de Fildeau : écran d'accueil du téléphone et onglet du navigateur (D-728).

Un dessin fait maison : la goutte de l'application (« --i-drop » de site.css), bleu lumineux, sur
son fond noir. Ni image ni nom du client (D-029, D-041). Cinq fichiers dans
apps/core/static/core/icons/ :
  icon-512.png, icon-192.png    Android et ordinateur. La 512 sert aussi d'icône « maskable » :
                                la goutte tient dans le cercle de 80 % qu'aucun téléphone ne coupe ;
  apple-touch-icon.png          iPhone et iPad (180 px) : pleine, iOS arrondit les coins lui-même ;
  favicon.svg, favicon-32.png   onglet : la goutte plus grande, sur un carré arrondi.

Seule dépendance : Pillow, celle de l'application.
  uv run python scripts/build_icons.py           écrit les cinq fichiers ;
  uv run python scripts/build_icons.py --check   les compare à ceux du dépôt (sinon, code 1).
"""

import argparse
import io
import math
import sys
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ICONS = Path(__file__).resolve().parents[1] / "apps" / "core" / "static" / "core" / "icons"
SIZE = 2048  # tout est dessiné à cette taille, puis réduit : des bords lisses partout

# Fond de l'application au téléphone (« --bg ») ; le manifeste et la barre du navigateur le
# reprennent, pour un lancement sans changement de couleur.
BACKGROUND = "#03070a"
GLOW = "#0076ff"
RIM = "#96f0ff"
SHINE = "#ebfcff"
# De la pointe au fond : les bleus du nom sans logo (#6fdcff → #0a6cff), avec une pointe plus
# claire et un ventre plus profond, comme la lumière des maquettes.
LIGHT = (
    (0.0, "#d6faff"),
    (0.16, "#7ee2ff"),
    (0.38, "#34b0ff"),
    (0.62, "#0c76ff"),
    (0.84, "#064ae0"),
    (1.0, "#0a68f6"),
)


def drop(height, middle=0.5):
    """Masque de la goutte ; ``height``, sa hauteur, et ``middle``, son milieu : parts du carré."""
    # Le dessin de « --i-drop » (carré de 24) : pointe en (12 ; 2,5), ventre de rayon 6,5.
    side = []
    for t in (n / 200 for n in range(201)):
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3
        side.append((3.6 * b + 6.5 * c + 6.5 * d, 2.5 * a + 7.1 * b + 10.6 * c + 14 * d))
    belly = [
        (6.5 * math.cos(angle), 14 + 6.5 * math.sin(angle))
        for angle in (math.pi * n / 200 for n in range(1, 200))
    ]
    unit = SIZE * height / 18
    mask = Image.new("L", (SIZE, SIZE))
    ImageDraw.Draw(mask).polygon(
        [
            (SIZE / 2 + x * unit, SIZE * middle + (y - 11.5) * unit)
            for x, y in [*side, *belly, *((-x, y) for x, y in reversed(side))]
        ],
        fill=255,
    )
    return mask


def column(mode, colour_at):
    """Image faite de lignes unies : ``colour_at`` reçoit la hauteur, de 0 à 1."""
    line = Image.new(mode, (1, SIZE))
    for y in range(SIZE):
        line.putpixel((0, y), colour_at(y / SIZE))
    return line.resize((SIZE, SIZE))


def light(height, middle):
    """Dégradé ``LIGHT``, du haut au bas de la goutte."""

    def colour_at(y):
        t = min(max((y - middle) / height + 0.5, 0), 1)
        (t0, first), (t1, second) = next(pair for pair in pairwise(LIGHT) if t <= pair[1][0])
        part = (t - t0) / (t1 - t0)
        channels = zip(bytes.fromhex(first[1:]), bytes.fromhex(second[1:]), strict=True)
        return tuple(round(a + (b - a) * part) for a, b in channels)

    return column("RGB", colour_at)


def draw(pixels, height, middle=0.5, corner=0):
    """Une icône de ``pixels`` de côté. ``corner`` : rayon des coins (part du côté) ; 0, pleine."""
    shape = drop(height, middle)
    image = Image.new("RGB", (SIZE, SIZE), BACKGROUND)

    def paint(colour, mask, strength):
        image.paste(colour, (0, 0, SIZE, SIZE), mask.point([v * strength for v in range(256)]))

    def blur(mask, radius):
        return mask.filter(ImageFilter.GaussianBlur(SIZE * radius))

    paint(GLOW, blur(shape, 0.15), 0.62)  # halo derrière la goutte, large puis serré
    paint(GLOW, blur(shape, 0.05), 0.55)
    image.paste(light(height, middle), mask=shape)
    paint(RIM, ImageChops.multiply(shape, ImageChops.invert(blur(shape, 0.016))), 1)  # bord éclairé
    # Le reflet : un croissant dans le flanc gauche, effacé aux deux bouts.
    small = drop(height * 0.76, middle + 0.04)
    moved = ImageChops.offset(small, round(SIZE * 0.034), -round(SIZE * 0.012))
    start = middle - height * 0.25
    ends = column("L", lambda y: round(255 * math.sin(math.pi * min(max(y - start, 0) / 0.42, 1))))
    paint(SHINE, ImageChops.multiply(blur(ImageChops.subtract(small, moved), 0.006), ends), 0.8)

    if corner:
        cut = Image.new("L", (SIZE, SIZE))
        box = (0, 0, SIZE - 1, SIZE - 1)
        ImageDraw.Draw(cut).rounded_rectangle(box, SIZE * corner, fill=255)
        image.putalpha(cut)
    return image.resize((pixels, pixels), Image.Resampling.LANCZOS)


def svg():
    """L'icône d'onglet en SVG, sans reflet : à cette taille, il ne se verrait pas."""
    stops = "".join(f'<stop offset="{t:g}" stop-color="{colour}"/>' for t, colour in LIGHT)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><defs>'
        f'<linearGradient id="a" x2="0" y2="1">{stops}</linearGradient>'
        f'<radialGradient id="b" cy=".6"><stop offset=".4" stop-color="{GLOW}" stop-opacity=".6"/>'
        f'<stop offset="1" stop-color="{GLOW}" stop-opacity="0"/></radialGradient></defs>'
        f'<rect width="32" height="32" rx="7" fill="{BACKGROUND}"/>'
        '<rect width="32" height="32" rx="7" fill="url(#b)"/>'
        '<path fill="url(#a)" d="M16 3.2c5.12 6.54 9.24 11.52 9.24 16.36a9.24 9.24 0 0 1-18.48 0'
        'c0-4.84 4.12-9.82 9.24-16.36z"/></svg>\n'
    ).encode()


def png(image):
    target = io.BytesIO()
    image.save(target, "PNG", optimize=True)
    return target.getvalue()


def same(made, kept):
    """Mêmes octets, ou même image à quelques nuances près : d'une version de Pillow à l'autre, la
    compression et le flou changent un peu."""
    if made == kept or b"<svg" in made:
        return made == kept
    first, second = (Image.open(io.BytesIO(data)) for data in (made, kept))
    if (first.mode, first.size) != (second.mode, second.size):
        return False
    extrema = ImageChops.difference(first.convert("RGBA"), second.convert("RGBA")).getextrema()
    return max(high for _low, high in extrema) <= 16


def main():
    parser = argparse.ArgumentParser(description="Icônes de Fildeau")
    parser.add_argument("--check", action="store_true", help="comparer à celles du dépôt")
    check = parser.parse_args().check
    files = {
        "icon-512.png": png(draw(512, 0.6, 0.49)),
        "icon-192.png": png(draw(192, 0.6, 0.49)),
        "apple-touch-icon.png": png(draw(180, 0.64, 0.49)),
        "favicon-32.png": png(draw(32, 0.8, corner=7 / 32)),
        "favicon.svg": svg(),
    }
    different = [
        name
        for name, data in files.items()
        if not (ICONS / name).exists() or not same(data, (ICONS / name).read_bytes())
    ]
    for name in different:
        if not check:
            (ICONS / name).write_bytes(files[name])
        print(name, "différente" if check else "écrite")
    print(f"{len(files) - len(different)} icônes sur {len(files)} déjà conformes.")
    return 1 if check and different else 0


if __name__ == "__main__":
    sys.exit(main())
