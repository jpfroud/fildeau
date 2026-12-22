"""Photos du terrain : tournées, réduites et réenregistrées en JPEG sans métadonnées (D-038).

Le fichier reçu est d'abord contrôlé comme une pièce jointe (20 Mo au plus, JPEG, PNG ou WebP
reconnu sur le contenu ; une photo HEIC est refusée avec un message qui dit quoi faire), puis
d'après son en-tête seul (``check``) : dimensions, couleurs et type de JPEG. La photo est
ensuite tournée selon son orientation, réduite à 2048 px au plus sur son grand côté et
réenregistrée en JPEG : ni position GPS ni autre métadonnée n'est gardée, ni l'original
(Assumptions de la spec). Seul le profil de couleur est conservé, pour des couleurs justes.

Décoder une image demande de la mémoire : une photo fabriquée pouvait en demander 1 Go
(revue de sécurité de L6, M1), puis encore 680 Mo avec 38 octets de WebP (revue de la PR 14).
D'où des plafonds par format lus dans l'en-tête, calculés sur le coût réel du décodage, un
seul décodage à la fois dans tout le conteneur, et aucun décodage avant le jeton d'envoi et le
contrôle « intervention ouverte » (``fieldwork.add_photos_from``) (D-065).
"""

import contextlib
import hashlib
import io
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from django.core.cache import caches
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.http import Http404, HttpResponse
from PIL import Image

from apps.core.uploads import IMAGES, CheckedFile, check_file, image_type

from .models import MAX_ATTACHMENT_SIZE

try:
    import fcntl  # Serveur, conteneurs et CI (Linux).
except ImportError:  # pragma: no cover — poste Windows : verrou du processus seulement
    fcntl = None

LONGEST_SIDE = 2048
QUALITY = 82
JPEG = "image/jpeg"
# Plafonds lus dans l'en-tête, avant tout décodage (revue de sécurité de L6, M1, et revue de la
# PR 14, mesures dans l'image : D-065).
#
# JPEG : décodé directement à une taille proche de la cible par draft() quand ses deux côtés
# dépassent 4096 points. Une photo de téléphone de 48 Mpx (8064 × 6048) reste admise.
MAX_PIXELS = 50_000_000
# Un JPEG progressif, ou dont le premier balayage ne couvre pas toutes les composantes (non
# entrelacé), garde tous ses coefficients en pleine taille quel que soit draft() (environ
# 6 octets par point) : plafond plus bas.
MAX_PROGRESSIVE_PIXELS = 24_000_000
# Un JPEG que draft() ne peut pas réduire (un côté de moins de 4096 points) est décodé en entier.
MAX_FULL_DECODE_PIXELS = 40_000_000
# PNG et WebP se décodent toujours en entier. Mesuré à 40 Mpx : WebP + 682 Mo (décodeur
# d'animations de libwebp, environ 17 octets par point), PNG avec transparence + 373 Mo, PNG
# sans transparence + 219 Mo.
MAX_WEBP_PIXELS = 10_000_000
MAX_PNG_PIXELS = 20_000_000
MAX_PNG_ALPHA_PIXELS = 10_000_000
# Couleurs ordinaires d'une photo ; le CMJN (et le YCCK, lu en CMJN) coûte plus à décoder.
JPEG_MODES = ("RGB", "L")
# Marqueurs JPEG d'en-tête d'image (SOF) ; C4, C8 et CC sont d'autres segments.
FRAME_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
PROGRESSIVE_MARKERS = frozenset({0xC2, 0xC6, 0xCA, 0xCE})
START_OF_SCAN = 0xDA
# Orientation de l'appareil (EXIF, ou son équivalent XMP, que Pillow lit au même endroit) et
# mouvement qui redresse l'image ; 1, ou toute autre valeur : déjà droite.
ORIENTATION = 0x0112
UPRIGHT = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}
# Un seul décodage à la fois dans le conteneur : les fils d'un processus attendent leur tour
# (sémaphore), les processus se le passent par un verrou de fichier dans /tmp. La mémoire du
# décodage ne dépend plus du nombre de processus ni d'envois simultanés.
DECODING = threading.BoundedSemaphore(1)
DECODING_LOCK = Path(tempfile.gettempdir()) / "fildeau-decodage.lock"
# Attente de son tour au plus, en secondes : une photo se décode en moins d'une seconde
# d'ordinaire. Au-delà, l'envoi est refusé avec un message, sans rien enregistrer.
DECODING_WAIT = 30.0
DECODING_POLL = 0.05
BUSY = "busy"


@dataclass(frozen=True)
class ReducedPhoto:
    """Photo prête à enregistrer : son contenu JPEG et sa description contrôlée."""

    content: bytes
    checked: CheckedFile

    def as_file(self) -> ContentFile:
        return ContentFile(self.content, name=self.checked.original_name)


def _upright(image: Image.Image) -> Image.Image:
    """Image redressée selon l'orientation notée par l'appareil. Seule cette valeur est lue : les
    autres informations du fichier, parfois abîmées, ne changent rien au résultat (D-552)."""
    turn = UPRIGHT.get(image.getexif().get(ORIENTATION))
    return image if turn is None else image.transpose(turn)


def _transparent(image: Image.Image) -> bool:
    return image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info


def _on_white(image: Image.Image) -> Image.Image:
    """Image RGB ; une partie transparente devient blanche (le JPEG n'a pas de transparence)."""
    if _transparent(image):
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


def _busy(name: str) -> ValidationError:
    return ValidationError(
        f"La photo « {name} » n'a pas pu être traitée : le serveur traite d'autres photos en ce "
        "moment. Réessayez dans une minute.",
        code=BUSY,
    )


def _next_marker(stream) -> int | None:
    """Code du marqueur JPEG suivant, lu comme libjpeg le lit : octets parasites, FF de
    remplissage et donnée échappée (FF00) ignorés. None à la fin du fichier."""
    while True:
        byte = stream.read(1)
        while byte and byte != b"\xff":
            byte = stream.read(1)
        while byte == b"\xff":
            byte = stream.read(1)
        if not byte:
            return None
        if byte != b"\x00":
            return byte[0]


def _keeps_all_coefficients(stream) -> bool:
    """Vrai si libjpeg gardera en mémoire tous les coefficients du JPEG, en pleine taille :
    JPEG progressif, ou premier balayage qui ne couvre pas toutes les composantes de l'image
    (JPEG non entrelacé ; règle de libjpeg pour décoder en plusieurs passes).

    Seuls les marqueurs sont lus, jusqu'au premier balayage : rien n'est décodé. Marqueurs
    illisibles ou inattendus : vrai, le plafond le plus bas s'applique.
    """
    stream.seek(0)
    if stream.read(2) != b"\xff\xd8":
        return True
    components = None
    while (marker := _next_marker(stream)) is not None:
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            continue  # marqueurs sans longueur (TEM, RSTn)
        size = stream.read(2)
        length = int.from_bytes(size, "big")
        if marker in (0xD8, 0xD9) or len(size) < 2 or length < 2:
            return True  # second début d'image, fin avant le premier balayage, fichier coupé
        end = stream.tell() + length - 2
        if marker in FRAME_MARKERS:
            frame = stream.read(6)  # précision, hauteur, largeur, nombre de composantes
            if marker in PROGRESSIVE_MARKERS or components is not None or len(frame) < 6:
                return True
            components = frame[5]
        elif marker == START_OF_SCAN:
            scan = stream.read(1)
            return components is None or not scan or scan[0] < components
        stream.seek(end)
    return True


def _png_or_webp_limit(image: Image.Image) -> int:
    """Points admis pour une image décodée en entier, selon son format et sa transparence."""
    if image.format == "PNG":
        return MAX_PNG_ALPHA_PIXELS if _transparent(image) else MAX_PNG_PIXELS
    return MAX_WEBP_PIXELS


def _check_header(image: Image.Image, stream, name: str) -> None:
    """Refus d'après l'en-tête seul : rien n'est décodé (revue de sécurité de L6, M1, et revue
    de la PR 14)."""
    pixels = image.width * image.height
    if image_type(image) != JPEG:
        if pixels > _png_or_webp_limit(image):
            raise ValidationError(
                f"La photo « {name} » est trop grande : envoyez-la en JPEG, ou en plus petit."
            )
        return
    if image.mode not in JPEG_MODES:
        raise ValidationError(
            f"Les couleurs de la photo « {name} » ne sont pas celles d'une photo ordinaire "
            "(CMJN) : envoyez une photo prise avec un téléphone."
        )
    if pixels > MAX_PIXELS:
        raise _too_large_jpeg(name)
    if pixels > MAX_PROGRESSIVE_PIXELS and (
        image.info.get("progressive") or _keeps_all_coefficients(stream)
    ):
        raise _too_large_jpeg(name)


def check(uploaded) -> CheckedFile:
    """Photo admise d'après son contenu et son en-tête, sans rien décoder ; ou ValidationError."""
    checked = check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE, images_only=True)
    uploaded.seek(0)
    try:
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            _check_header(image, uploaded, checked.original_name)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise _damaged(checked.original_name) from error
    finally:
        uploaded.seek(0)
    return checked


@contextlib.contextmanager
def decoding_turn(name: str, wait: float | None = None) -> Iterator[None]:
    """Tour de décodage : un seul à la fois dans le conteneur, et entre les conteneurs qui
    partagent /tmp : photos, logo du rapport PDF (D-065, T1 D-157), lecture des bons PDF et
    relève de la boîte des bons (spec 009, R2).

    Après ``wait`` secondes d'attente (par défaut DECODING_WAIT, lu à chaque appel),
    ValidationError de code BUSY : le serveur est occupé."""
    wait = max(0.0, DECODING_WAIT if wait is None else wait)
    deadline = time.monotonic() + wait
    if not DECODING.acquire(timeout=wait):
        raise _busy(name)
    try:
        if fcntl is None:
            yield
            return
        with open(DECODING_LOCK, "a", encoding="utf-8") as lock:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise _busy(name) from None
                    time.sleep(DECODING_POLL)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
    finally:
        DECODING.release()


def reduce(
    uploaded, *, longest_side: int = LONGEST_SIDE, wait: float | None = None
) -> ReducedPhoto:
    """Photo contrôlée puis réduite, ou ValidationError en français simple.

    ``longest_side`` : grand côté au plus (2048 px pour le terrain ; la photo d'une fiche
    d'employé est plus petite, lot F4) ; mêmes contrôles et même garde dans les deux cas.
    ``wait`` : attente du tour de décodage (decoding_turn) ; la relève des bons, que personne
    n'attend, patiente plus longtemps qu'un envoi depuis l'application (spec 009, R7)."""
    checked = check(uploaded)
    name = f"{PurePosixPath(checked.original_name).stem}.jpg"
    buffer = io.BytesIO()
    with decoding_turn(checked.original_name, wait):
        uploaded.seek(0)
        try:
            with Image.open(uploaded, formats=list(IMAGES)) as image:
                profile = image.info.get("icc_profile")
                # JPEG : décodé directement à une taille proche de la cible (moins de mémoire).
                image.draft("RGB", (longest_side, longest_side))
                if image.width * image.height > MAX_FULL_DECODE_PIXELS:
                    # JPEG très allongé : draft() ne le réduit pas, il serait décodé en entier.
                    raise _too_large_jpeg(checked.original_name)
                # Réduite d'abord, tournée ensuite : le cadre est carré, le résultat est le
                # même, et seule l'image réduite est copiée.
                image.thumbnail((longest_side, longest_side), Image.Resampling.LANCZOS)
                flat = _on_white(_upright(image))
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


# Vignettes (D-147) : 480 px au plus sur le grand côté, assez pour une tuile de 125 px sur un
# écran à trois points par pixel ; environ 30 ko.
THUMB_SIDE = 480
THUMB_QUALITY = 70


class ThumbnailError(Exception):
    """Fichier absent ou illisible : pas de vignette."""


def thumbnail(stored) -> bytes:
    """Vignette JPEG d'une photo enregistrée par ``reduce`` (JPEG de 2048 px au plus).

    Sans tour de décodage : un tel fichier, décodé par draft() au quart de sa taille, demande
    moins d'un mégaoctet. Un fichier plus grand que ce que ``reduce`` écrit n'est pas décodé.
    """
    buffer = io.BytesIO()
    try:
        with stored.open("rb") as handle, Image.open(handle, formats=["JPEG"]) as image:
            if image.width > LONGEST_SIDE or image.height > LONGEST_SIDE:
                raise ThumbnailError
            profile = image.info.get("icc_profile")
            image.draft("RGB", (THUMB_SIDE, THUMB_SIDE))
            image.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
            small = image if image.mode in JPEG_MODES else image.convert("RGB")
            options = {"icc_profile": profile} if profile else {}
            small.save(buffer, format="JPEG", quality=THUMB_QUALITY, optimize=True, **options)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise ThumbnailError from error
    return buffer.getvalue()


def thumbnail_response(stored, *, key: str) -> HttpResponse:
    """Vignette servie après le contrôle des droits (D-147 ; revue du plan F5, R5) : faite une
    fois par le serveur puis gardée dans le cache « vignettes » sous ``key`` (qui dit de quel
    fichier il s'agit) ; mêmes en-têtes que les fichiers (``no-store``, ``nosniff``) ; 404 si
    le fichier manque ou ne se lit pas."""
    cache = caches["vignettes"]
    content = cache.get(key)
    if content is None:
        try:
            content = thumbnail(stored)
        except ThumbnailError:
            raise Http404 from None
        cache.set(key, content)
    response = HttpResponse(content, content_type=JPEG)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
