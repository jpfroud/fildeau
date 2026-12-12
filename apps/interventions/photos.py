"""Photos du terrain : tournées, réduites et réenregistrées en JPEG sans métadonnées (D-038).

Le fichier reçu est d'abord contrôlé comme une pièce jointe (20 Mo au plus, JPEG, PNG ou WebP
reconnu sur le contenu ; une photo HEIC est refusée avec un message qui dit quoi faire), puis
d'après son en-tête seul (``check``) : dimensions, couleurs et type de JPEG. La photo est
ensuite tournée selon son orientation, réduite à 2048 px au plus sur son grand côté et
réenregistrée en JPEG : ni position GPS ni autre métadonnée n'est gardée, ni l'original
(Assumptions de la spec). Seul le profil de couleur est conservé, pour des couleurs justes.

Décoder une image demande de la mémoire : une photo fabriquée pouvait en demander 1 Go
(revue de sécurité de L6, M1, D-065). D'où les plafonds lus dans l'en-tête, un seul décodage
à la fois par processus, et aucun décodage avant le jeton d'envoi et le contrôle
« intervention ouverte » (``fieldwork.add_photos_from``).
"""

import hashlib
import io
import threading
from dataclasses import dataclass
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from apps.core.uploads import IMAGES, CheckedFile, check_file

from .models import MAX_ATTACHMENT_SIZE

LONGEST_SIDE = 2048
QUALITY = 82
JPEG = "image/jpeg"
# Points décodés en entier au plus : PNG et WebP toujours, un JPEG quand draft() ne peut pas le
# réduire (ses deux côtés ne dépassent pas 4096 points). Au-delà, une seule photo demanderait
# plus de 160 Mo (revues de la PR 11 et de L6).
MAX_FULL_DECODE_PIXELS = 40_000_000
# Lus dans l'en-tête, avant tout décodage (revue de sécurité de L6, M1). Une photo de 48 Mpx
# (8064 × 6048) reste admise. Un JPEG progressif garde tous ses coefficients en pleine taille,
# quel que soit draft() : plafond plus bas.
MAX_PIXELS = 50_000_000
MAX_PROGRESSIVE_PIXELS = 24_000_000
# Couleurs ordinaires d'une photo ; le CMJN (et le YCCK, lu en CMJN) coûte plus à décoder.
JPEG_MODES = ("RGB", "L")
# Un seul décodage à la fois par processus : des envois simultanés ne s'additionnent pas.
DECODING = threading.BoundedSemaphore(1)


@dataclass(frozen=True)
class ReducedPhoto:
    """Photo prête à enregistrer : son contenu JPEG et sa description contrôlée."""

    content: bytes
    checked: CheckedFile

    def as_file(self) -> ContentFile:
        return ContentFile(self.content, name=self.checked.original_name)


def _on_white(image: Image.Image) -> Image.Image:
    """Image RGB ; une partie transparente devient blanche (le JPEG n'a pas de transparence)."""
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, "white")
        flat.paste(rgba, mask=rgba.getchannel("A"))
        return flat
    return image.convert("RGB")


def _damaged(name: str) -> ValidationError:
    return ValidationError(
        f"La photo « {name} » est abîmée ou incomplète : reprenez-la ou choisissez-en une autre."
    )


def _too_large_jpeg(name: str) -> ValidationError:
    return ValidationError(
        f"La photo « {name} » est trop grande : prenez-la avec le réglage normal de l'appareil "
        "photo, ou envoyez-la en plus petit."
    )


def _check_header(image: Image.Image, name: str) -> None:
    """Refus d'après l'en-tête seul : rien n'est décodé (revue de sécurité de L6, M1)."""
    pixels = image.width * image.height
    if image.format != "JPEG":
        if pixels > MAX_FULL_DECODE_PIXELS:
            raise ValidationError(
                f"La photo « {name} » est trop grande : envoyez-la en JPEG, ou en plus petit."
            )
        return
    if image.mode not in JPEG_MODES:
        raise ValidationError(
            f"Les couleurs de la photo « {name} » ne sont pas celles d'une photo ordinaire "
            "(CMJN) : envoyez une photo prise avec un téléphone."
        )
    if pixels > MAX_PIXELS or (image.info.get("progressive") and pixels > MAX_PROGRESSIVE_PIXELS):
        raise _too_large_jpeg(name)


def check(uploaded) -> CheckedFile:
    """Photo admise d'après son contenu et son en-tête, sans rien décoder ; ou ValidationError."""
    checked = check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE, images_only=True)
    uploaded.seek(0)
    try:
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            _check_header(image, checked.original_name)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise _damaged(checked.original_name) from error
    finally:
        uploaded.seek(0)
    return checked


def reduce(uploaded) -> ReducedPhoto:
    """Photo contrôlée puis réduite, ou ValidationError en français simple."""
    checked = check(uploaded)
    name = f"{PurePosixPath(checked.original_name).stem}.jpg"
    buffer = io.BytesIO()
    uploaded.seek(0)
    try:
        with DECODING, Image.open(uploaded, formats=list(IMAGES)) as image:
            profile = image.info.get("icc_profile")
            # JPEG : décodé directement à une taille proche de la cible (moins de mémoire).
            image.draft("RGB", (LONGEST_SIDE, LONGEST_SIDE))
            if image.width * image.height > MAX_FULL_DECODE_PIXELS:
                # JPEG très allongé : draft() ne le réduit pas, il serait décodé en entier.
                raise _too_large_jpeg(checked.original_name)
            # Réduite d'abord, tournée ensuite : le cadre est carré, le résultat est le même, et
            # seule l'image réduite est copiée.
            image.thumbnail((LONGEST_SIDE, LONGEST_SIDE), Image.Resampling.LANCZOS)
            upright = ImageOps.exif_transpose(image)
            flat = _on_white(upright)
            # Nouvelle image sans les informations de l'originale (EXIF, GPS, XMP…).
            flat.info = {}
            options = {"icc_profile": profile} if profile else {}
            flat.save(buffer, format="JPEG", quality=QUALITY, optimize=True, **options)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise _damaged(checked.original_name) from error
    finally:
        uploaded.seek(0)
    content = buffer.getvalue()
    return ReducedPhoto(
        content, CheckedFile(JPEG, len(content), hashlib.sha256(content).hexdigest(), name)
    )
