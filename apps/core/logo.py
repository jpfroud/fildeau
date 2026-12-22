"""Logo de l'entreprise, lisible sur l'écran noir et sur le papier blanc (D-459, D-715).

Un logo est dessiné pour un fond : lettres blanches pour un écran sombre, noires pour un papier à
lettres. L'envoi est gardé tel quel ; l'écran et le rapport PDF en montrent chacun une version,
calculée quand on la demande. Si ce qu'on voit du logo se perdrait dans le fond, ses clairs et ses
sombres s'inversent et ses couleurs restent. Un logo qui a son propre fond, ou qui se lit déjà, ne
change pas : la personne qui l'envoie n'a rien à savoir ni à choisir.

Une version est gardée en mémoire par nom de fichier : le logo est décodé une fois par processus,
pas à chaque page ni à chaque rapport (D-057). Un nouveau logo a toujours un nouveau nom (nom
généré, D-029) ; une erreur n'est jamais gardée (``lru_cache`` ne retient que les résultats).
"""

import functools
import io

from django.core.files.storage import default_storage
from PIL import Image, ImageChops, ImageStat

from .decoding import decoding_turn, reduced

# Assez fin pour l'impression, et pour un écran à trois points par pixel.
LONGEST_SIDE = 600
# Assez pour l'impression, sans excès de mémoire au décodage (D-057) : refusé dès l'envoi au-delà.
MAX_SIDE = 4_000
MAX_PIXELS = MAX_SIDE * MAX_SIDE
# Le navigateur garde le logo un jour. À augmenter dès que le calcul change : l'adresse change avec
# lui, et le logo déjà en ligne est relu aussitôt (``SiteSettings.logo_version``).
RENDERING = 2
# L'en-tête n'attend pas que des photos se décodent : au-delà, l'original se montre cette fois.
SCREEN_WAIT = 2.0
# Clarté d'un point, de 0 (noir) à 255 (blanc) ; une couleur vive est au milieu. Sous le premier
# seuil, il se perd sur un écran noir ; à partir du second, sur du papier (contraste sous 3:1).
DARK, LIGHT = 96, 160


def _seen(alpha: Image.Image, lightness: Image.Image, shades: range) -> float:
    """Ce qu'on voit des points de ces clartés : leur nombre, pesé par leur opacité. Une ombre
    presque transparente autour des lettres compte peu, même large."""
    chosen = lightness.point([255 if shade in shades else 0 for shade in range(256)])
    return ImageStat.Stat(alpha, chosen).sum[0]


def readable(logo: Image.Image, *, on_dark: bool) -> Image.Image:
    """Le logo lisible sur un fond noir (``on_dark``) ou blanc ; le même objet s'il l'est déjà."""
    if logo.mode != "RGBA":
        return logo
    red, green, blue, alpha = logo.split()
    if alpha.histogram()[0] * 4 < logo.width * logo.height:
        return logo  # presque rien de transparent : il a son propre fond
    lightest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
    lightness = ImageChops.add(lightest, darkest, scale=2)
    dark = _seen(alpha, lightness, range(DARK))
    light = _seen(alpha, lightness, range(LIGHT, 256))
    lost, kept = (dark, light) if on_dark else (light, dark)
    if lost <= kept:
        return logo
    # Chaque couleur garde ses écarts entre rouge, vert et bleu ; sa clarté passe à l'opposé.
    room = ImageChops.invert(lightest)
    bands = [
        ImageChops.subtract(ImageChops.add(band, room), darkest) for band in (red, green, blue)
    ]
    return Image.merge("RGBA", (*bands, alpha))


def _read(name: str, wait: float | None = None) -> Image.Image:
    with default_storage.open(name, "rb") as stream, decoding_turn("logo", wait):
        return reduced(stream, longest=LONGEST_SIDE, transparent=True, max_pixels=MAX_PIXELS)


def _png(logo: Image.Image) -> bytes:
    buffer = io.BytesIO()
    logo.save(buffer, format="PNG")
    return buffer.getvalue()


@functools.lru_cache(maxsize=2)
def for_screen(name: str) -> bytes | None:
    """PNG lisible sur le fond noir de l'application ; None si l'original s'y lit déjà : il est
    alors montré tel quel. Erreurs : celles de ``UNREADABLE``, ou BUSY (serveur occupé)."""
    logo = _read(name, SCREEN_WAIT)
    shown = readable(logo, on_dark=True)
    return None if shown is logo else _png(shown)


@functools.lru_cache(maxsize=2)
def for_paper(name: str) -> bytes:
    """PNG lisible sur une page blanche : rapport PDF, et aperçu des « Paramètres »."""
    return _png(readable(_read(name), on_dark=False))
