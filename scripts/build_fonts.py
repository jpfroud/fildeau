#!/usr/bin/env python3
"""Fabrique « Fildeau Sans », la police de l'application, depuis Inter (lot L8, D-450 et D-451).

Source : paquet Debian fonts-inter-variable 4.1+ds-1, vérifié par sa somme SHA-256. Licence OFL 1.1,
sans nom réservé ; la famille porte quand même un autre nom, car les fichiers sont modifiés.

Deux fichiers variables (graisses 400 à 800), dans apps/core/static/core/fonts/ :
  fildeau-sans.woff2         largeur normale : le téléphone, et les titres du bureau ;
  fildeau-sans-narrow.woff2  contours resserrés à 82 % : les autres textes du bureau. Un contour
                             resserré perd l'épaisseur de ses traits : la graisse la lui rend.
Ce qui est fait à la police : lettres utiles seulement, axe optique fixé, graisses de l'application
calées sur celles des maquettes, crénage gardé, sauf dans un nombre (point, virgule, apostrophe des
milliers), chiffres de même largeur (« tabular-nums ») un peu moins espacés, apostrophe du clavier
montrée courbe comme sur les maquettes, lettres resserrées pour le second fichier. Rien n'est
redessiné.

Rejouer la fabrique depuis zéro (rend les octets du dépôt, sinon code 1) :
  docker run --rm -v "$PWD:/depot" -w /depot python:3.14-slim-trixie sh -c \\
    "pip install -q --require-hashes -r scripts/build_fonts.txt && \\
     python scripts/build_fonts.py --check"
Sans --check, les fichiers sont écrits ; recopier alors les sommes affichées dans
tests/core/test_fonts.py.
"""

import argparse
import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

from fontTools import subset
from fontTools.misc.roundTools import otRound
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools.varLib.models import normalizeValue, piecewiseLinearMap

OUTPUT = Path(__file__).resolve().parents[1] / "apps" / "core" / "static" / "core" / "fonts"
PACKAGE = "fonts-inter-variable_4.1+ds-1_all.deb"
PACKAGE_SHA256 = "c80da73ebe143c303f25e2b455f57deebbc10117da2d7f1c9854119bb0a44eae"
# Le second garde les anciens paquets quand Debian passe à une autre version.
SOURCES = (
    f"https://deb.debian.org/debian/pool/main/f/fonts-inter/{PACKAGE}",
    f"https://snapshot.debian.org/archive/debian/20250301T000000Z/pool/main/f/fonts-inter/{PACKAGE}",
)
FONT_IN_PACKAGE = "./usr/share/fonts/truetype/inter-vf/InterVariable.ttf"
MAX_BYTES = 120_000

# Axe optique d'Inter (14 à 32). À 28, la largeur des textes est celle de la police d'Apple dans
# Safari (écart de 2 % au plus) et l'espacement naturel est celui des maquettes.
OPTICAL_SIZE = 28
NARROW = 0.82
# Graisse demandée par la feuille de style → graisse d'Inter. Fichier normal : les textes des
# maquettes ont des traits un peu plus épais que la graisse 400 d'Inter. Fichier resserré : la
# graisse qui rend, une fois les contours resserrés, la même épaisseur de traits (900 est la plus
# grasse d'Inter : à 800, il manque 5 %).
WEIGHTS = {400: 460, 600: 630, 700: 715, 800: 800}
NARROW_WEIGHTS = {400: 563, 600: 761, 700: 843, 800: 900}

# Latin de base, latin-1, latin étendu A, virgules souscrites du roumain, espaces fines et
# insécables, tirets, guillemets, exposant n, euro, flèches et signes de calcul. Absents d'Inter :
# U+00AD (césure facultative, invisible, tracée par le navigateur) et U+0149 (abandonné).
CHARACTERS = (
    *range(0x20, 0x7F),
    *range(0xA0, 0xAD),
    *range(0xAE, 0x149),
    *range(0x14A, 0x180),
    0x192,
    *range(0x218, 0x21C),
    *(0x2C6, 0x2DA, 0x2DC, 0x1E9E, 0x2009, 0x200A),
    *range(0x2010, 0x2016),
    *range(0x2018, 0x201F),
    *(0x2020, 0x2021, 0x2022, 0x2026, 0x202F, 0x2030, 0x2032, 0x2033, 0x2039, 0x203A),
    *(0x2044, 0x207F, 0x20AC, 0x2122, 0x2190, 0x2191, 0x2192, 0x2193),
    *(0x2212, 0x2248, 0x2260, 0x2264, 0x2265),
)
# Crénage, chiffres de même largeur. Pas de « calt » : il changerait un « x » entre deux nombres.
FEATURES = ["kern", "tnum"]
# Largeur de ces chiffres (sur 2048) : celle des chiffres d'Apple dans Safari, 4 % de moins que
# chez Inter ; dates, heures et montants tiennent ainsi dans les mêmes colonnes.
FIGURE_WIDTH = 1270
# Les classes de signes d'Inter qui touchent un nombre, et la place à ajouter entre l'apostrophe des
# milliers et le 7 (sur 2048) : l'écart devient celui des autres chiffres, un dixième de cadratin.
FIGURES, POINTS, APOSTROPHES = "0123456789", ".,…", "'’”"
SEVEN_GAP = 86
# L'apostrophe du clavier (U+0027) prend le dessin de l'apostrophe typographique (U+2019), celle des
# maquettes : « Aujourd’hui », « CHF 21’500.00 » (D-605). Les textes ne changent pas : la recherche,
# la copie, les exports et les lecteurs d'écran gardent U+0027.
DRAWN_AS = {0x27: 0x2019}


def source():
    """La police d'origine, prise dans le paquet Debian dont la somme est connue."""
    for url in SOURCES:
        try:
            with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310  # nosec B310
                package = response.read()
        except OSError as error:
            print(f"indisponible : {url} ({type(error).__name__})", file=sys.stderr)
            continue
        if hashlib.sha256(package).hexdigest() != PACKAGE_SHA256:
            sys.exit(f"somme inattendue : {url}")
        return font_of(package)
    sys.exit("aucune source disponible")


def font_of(package):
    """Lit la police dans le paquet : une archive « ar » dont un membre est « data.tar »."""
    position = 8
    while position < len(package):
        header = package[position : position + 60]
        name, size = header[:16].decode().strip().rstrip("/"), int(header[48:58])
        position += 60
        if name.startswith("data.tar"):
            data = io.BytesIO(package[position : position + size])
            with tarfile.open(fileobj=data) as archive:
                return archive.extractfile(FONT_IN_PACKAGE).read()
        position += size + size % 2
    sys.exit("paquet sans données")


def build(original, weights, ratio=1.0):
    """Une police réduite, à axe optique fixé, resserrée de « ratio », graisses de l'application."""
    font = TTFont(io.BytesIO(original), recalcTimestamp=False)
    reduce(font)
    lightest, boldest = weights[min(weights)], weights[max(weights)]
    limits = {"opsz": OPTICAL_SIZE, "wght": (lightest, lightest, boldest)}
    font = instancer.instantiateVariableFont(font, limits)
    tighten_figures(font)
    loosen_numbers(font)
    if ratio != 1:
        squeeze(font, ratio)
    remap(font, weights)
    rename(font, "" if ratio == 1 else " Narrow")
    return font


def reduce(font):
    """Lettres utiles seulement, sans les réglages d'écran d'avant les écrans fins."""
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap |= {code: table.cmap[drawn] for code, drawn in DRAWN_AS.items()}
    figures = {font.getBestCmap()[ord(figure)] for figure in "0123456789"}
    for table in figure_tables(font):  # Inter élargit aussi l'espace, le point et les signes
        table.mapping = {name: to for name, to in table.mapping.items() if name in figures}
    options = subset.Options()
    options.layout_features = FEATURES
    options.hinting = False
    options.notdef_outline = True
    options.drop_tables += ["DSIG", "MVAR", "STAT", "meta"]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=CHARACTERS)
    subsetter.subset(font)


def figure_tables(font):
    """Les remplacements de l'option « tnum » : chaque chiffre → le même, à largeur fixe."""
    gsub = font["GSUB"].table
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag == "tnum":
            for index in record.Feature.LookupListIndex:
                for table in gsub.LookupList.Lookup[index].SubTable:
                    yield getattr(table, "ExtSubTable", table)


def tighten_figures(font):
    """Ramène les chiffres de même largeur à la largeur voulue, le dessin restant au milieu."""
    glyphs, metrics = font["glyf"], font["hmtx"].metrics
    for name in {to for table in figure_tables(font) for to in table.mapping.values()}:
        glyph, shift = glyphs[name], (FIGURE_WIDTH - metrics[name][0]) // 2
        if glyph.isComposite():
            for part in glyph.components:
                part.x += shift
        else:
            glyph.coordinates.translate((shift, 0))
        glyph.recalcBounds(glyphs)
        metrics[name] = (FIGURE_WIDTH, glyph.xMin)


def loosen_numbers(font):
    """Inter glisse le point sous le 7, et le 7 contre l'apostrophe : « 07.12 » se lisait « 0712 »,
    « 48'763 » se lisait « 48763 ». Le point garde sa place, le 7 a celle des autres (D-605)."""
    for value in [*pairs(font, FIGURES, POINTS), *pairs(font, POINTS, FIGURES)]:
        space(value, 0)
    for value in list(pairs(font, APOSTROPHES, "7")):
        space(value, SEVEN_GAP)


def space(value, advance):
    """La même valeur de crénage à toutes les graisses."""
    value.XAdvance = advance
    if hasattr(value, "XAdvDevice"):
        del value.XAdvDevice


def pairs(font, before, after):
    """Le crénage non nul entre un signe de « before » et un signe de « after »."""
    names = font.getBestCmap()
    before, after = ({names[ord(sign)] for sign in signs} for signs in (before, after))
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            for first, second, value in pair_values(getattr(table, "ExtSubTable", table)):
                if not value.XAdvance and not getattr(value, "XAdvDevice", None):
                    continue
                if before & first and after & second:
                    if not (first <= before and second <= after):
                        sys.exit("crénage inattendu : un autre signe dans la même classe")
                    yield value


def squeeze(font, ratio):
    """Resserre lettres, chasses et crénage ; les hauteurs ne changent pas."""
    glyphs, metrics = font["glyf"], font["hmtx"].metrics
    for name in font.getGlyphOrder():
        glyph = glyphs[name]
        if glyph.isComposite():
            for part in glyph.components:
                part.x = otRound(part.x * ratio)
                if hasattr(part, "transform"):
                    (xx, xy), (yx, yy) = part.transform
                    part.transform = [[xx, xy * ratio], [yx / ratio, yy]]
        elif glyph.numberOfContours > 0:
            glyph.coordinates.scale((ratio, 1))
            glyph.coordinates.toInt()
    for name in font.getGlyphOrder():
        glyphs[name].recalcBounds(glyphs)
        metrics[name] = (otRound(metrics[name][0] * ratio), getattr(glyphs[name], "xMin", 0))
    for variations in font["gvar"].variations.values():
        for variation in variations:
            variation.coordinates = [
                None if delta is None else (otRound(delta[0] * ratio), delta[1])
                for delta in variation.coordinates
            ]
    # Chasses et crénage : que des valeurs horizontales, dans la police et dans ses variations.
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            for _, _, value in pair_values(getattr(table, "ExtSubTable", table)):
                value.XAdvance = otRound(value.XAdvance * ratio)
    for store in (font["HVAR"].table.VarStore, font["GDEF"].table.VarStore):
        for data in store.VarData:
            data.Item = [[otRound(delta * ratio) for delta in row] for row in data.Item]
    font["OS/2"].usWidthClass = 4  # semi-condensé


def pair_values(table):
    """Le crénage, par lettre ou par classe : premières lettres, secondes lettres, valeur."""
    records, covered = [], table.Coverage.glyphs
    if table.Format == 1:
        for first, pairs in zip(covered, table.PairSet, strict=True):
            records += [({first}, {pair.SecondGlyph}, pair) for pair in pairs.PairValueRecord]
    else:
        before, after = table.ClassDef1.classDefs, table.ClassDef2.classDefs
        seconds = [set() for _ in table.Class1Record[0].Class2Record]
        for name, number in after.items():
            seconds[number].add(name)
        for number, row in enumerate(table.Class1Record):
            first = {name for name in covered if before.get(name, 0) == number}
            records += [(first, *pair) for pair in zip(seconds, row.Class2Record, strict=True)]
    for first, second, record in records:
        if record.Value2 is not None or vars(record.Value1).keys() - {"XAdvance", "XAdvDevice"}:
            sys.exit("crénage inattendu : une valeur n'est pas une chasse")
        if hasattr(record.Value1, "XAdvance"):
            yield first, second, record.Value1


def remap(font, weights):
    """Les graisses 400, 600, 700 et 800 du CSS choisissent les graisses voulues d'Inter."""
    axis = font["fvar"].axes[0]
    own = (axis.minValue, axis.defaultValue, axis.maxValue)
    segments = font["avar"].segments["wght"]
    lightest, boldest = min(weights), max(weights)
    font["avar"].segments["wght"] = {-1.0: -1.0} | {
        (asked - lightest) / (boldest - lightest): piecewiseLinearMap(
            normalizeValue(given, own), segments
        )
        for asked, given in weights.items()
    }
    axis.minValue = axis.defaultValue = lightest
    axis.maxValue = boldest
    font["fvar"].instances = []
    names = {400: "Regular", 600: "SemiBold", 700: "Bold", 800: "ExtraBold"}
    values = [{"value": w, "name": names[w], "flags": 2 * (w == lightest)} for w in weights]
    buildStatTable(font, [{"tag": "wght", "name": "Weight", "values": values}])


def rename(font, suffix):
    """Autre nom de famille ; auteurs et licence d'Inter restent dans le fichier (OFL, point 2)."""
    names, family = font["name"], f"Fildeau Sans{suffix}"
    for record in list(names.names):
        if record.nameID in range(1, 13) or record.nameID in (16, 17, 25):
            names.names.remove(record)
    version = "Version 1.0; Inter 4.1"
    postscript = family.replace(" ", "")
    for ident, text in {
        1: family,
        2: "Regular",
        3: f"{version}; {postscript}",
        4: family,
        5: version,
        6: postscript,
        10: "Inter 4.1, reduced and modified for Fildeau (scripts/build_fonts.py)",
        25: postscript,
    }.items():
        names.setName(text, ident, 3, 1, 0x409)


def control(name, data):
    """Contrôle le fichier rendu et donne l'épaisseur du trait de « l » à chaque graisse."""
    font = TTFont(io.BytesIO(data))
    table = font.getBestCmap()
    missing = [f"U+{code:04X}" for code in CHARACTERS if code not in table]
    if missing:
        sys.exit(f"{name} : lettres absentes {' '.join(missing)}")
    if any(table[code] != table[drawn] for code, drawn in DRAWN_AS.items()):
        sys.exit(f"{name} : l'apostrophe du clavier garde son dessin droit")
    if [*pairs(font, FIGURES, POINTS), *pairs(font, POINTS, FIGURES)]:
        sys.exit(f"{name} : un chiffre et le point d'une date sont rapprochés")
    if not all(value.XAdvance > 0 for value in pairs(font, APOSTROPHES, "7")):
        sys.exit(f"{name} : le 7 colle à l'apostrophe des milliers")
    figures = {name: to for part in figure_tables(font) for name, to in part.mapping.items()}
    stems = {}
    for weight in WEIGHTS:
        single = instancer.instantiateVariableFont(TTFont(io.BytesIO(data)), {"wght": weight})
        widths = {single["hmtx"][figures[table[ord(figure)]]][0] for figure in "0123456789"}
        if len(widths) != 1 or len(figures) != 10:
            sys.exit(f"{name} : chiffres de largeurs différentes à la graisse {weight}")
        shapes = single.getGlyphSet()
        pen = BoundsPen(shapes)
        shapes[table[ord("l")]].draw(pen)
        stems[weight] = pen.bounds[2] - pen.bounds[0]
    return stems


def main():
    parser = argparse.ArgumentParser(description="Fabrique « Fildeau Sans » depuis Inter.")
    parser.add_argument("--check", action="store_true", help="compare avec le dépôt, n'écrit rien")
    options = parser.parse_args()
    original, total, stems, same = source(), 0, {}, True
    for name, weights, ratio in (
        ("fildeau-sans.woff2", WEIGHTS, 1.0),
        ("fildeau-sans-narrow.woff2", NARROW_WEIGHTS, NARROW),
    ):
        font, buffer = build(original, weights, ratio), io.BytesIO()
        font.flavor = "woff2"
        font.save(buffer)
        data = buffer.getvalue()
        stems[name] = control(name, data)
        total += len(data)
        print(f"{hashlib.sha256(data).hexdigest()}  {name}  {len(data)} octets")
        print(f"  trait du « l » par graisse (millièmes) : {thousandths(stems[name], font)}")
        path = OUTPUT / name
        if options.check:
            same &= path.is_file() and path.read_bytes() == data
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    normal, narrow = stems.values()
    for weight in (400, 600, 700):
        if abs(narrow[weight] / normal[weight] - 1) > 0.02:
            sys.exit(f"trait resserré mal compensé à la graisse {weight}")
    if total > MAX_BYTES:
        sys.exit(f"trop lourd : {total} octets")
    print(f"total : {total} octets")
    if options.check:
        print("identique au dépôt" if same else "DIFFÉRENT du dépôt")
    return 0 if same else 1


def thousandths(stems, font):
    return {weight: round(1000 * stem / font["head"].unitsPerEm) for weight, stem in stems.items()}


if __name__ == "__main__":
    sys.exit(main())
