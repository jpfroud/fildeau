"""Photos du terrain : tournées, réduites et réenregistrées en JPEG sans métadonnées (D-038).

Le fichier reçu est d'abord contrôlé comme une pièce jointe (20 Mo au plus, JPEG, PNG ou WebP
reconnu sur le contenu ; une photo HEIC est refusée avec un message qui dit quoi faire). La
photo est ensuite tournée selon son orientation, réduite à 2048 px au plus sur son grand côté
et réenregistrée en JPEG : ni position GPS ni autre métadonnée n'est gardée, ni l'original
(Assumptions de la spec). Seul le profil de couleur est conservé, pour des couleurs justes.
"""

import hashlib
import io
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
# PNG et WebP se décodent en entier, contrairement au JPEG : au-delà, la mémoire demandée par
# une seule photo (plus de 160 Mo) pourrait gêner le serveur (revue de la PR 11).
MAX_FULL_DECODE_PIXELS = 40_000_000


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


def reduce(uploaded) -> ReducedPhoto:
    """Photo contrôlée puis réduite, ou ValidationError en français simple."""
    checked = check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE, images_only=True)
    name = f"{PurePosixPath(checked.original_name).stem}.jpg"
    buffer = io.BytesIO()
    uploaded.seek(0)
    try:
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            if image.format != "JPEG" and image.width * image.height > MAX_FULL_DECODE_PIXELS:
                raise ValidationError(
                    f"La photo « {checked.original_name} » est trop grande : "
                    "envoyez-la en JPEG, ou en plus petit."
                )
            profile = image.info.get("icc_profile")
            # JPEG : décodé directement à une taille proche de la cible (moins de mémoire).
            image.draft("RGB", (LONGEST_SIDE, LONGEST_SIDE))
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
        raise ValidationError(
            f"La photo « {checked.original_name} » est abîmée ou incomplète : "
            "reprenez-la ou choisissez-en une autre."
        ) from error
    finally:
        uploaded.seek(0)
    content = buffer.getvalue()
    return ReducedPhoto(
        content, CheckedFile(JPEG, len(content), hashlib.sha256(content).hexdigest(), name)
    )
