"""Décoder une image reçue sans mettre le serveur en danger (D-065), pour toute l'application.

Décoder une image demande de la mémoire : une photo fabriquée pouvait en demander 1 Go. Un seul
décodage à la fois dans tout le conteneur : photos du terrain et des fiches, logo de l'entreprise
(envoi, écran et rapport PDF), lecture des bons PDF et relève de la boîte des bons (spec 009, R2).
Chacun garde ses propres plafonds, lus dans l'en-tête avant tout décodage.
"""

import contextlib
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from django.core.exceptions import ValidationError
from PIL import Image

from .uploads import IMAGES

try:
    import fcntl  # Serveur, conteneurs et CI (Linux).
except ImportError:  # pragma: no cover — poste Windows : verrou du processus seulement
    fcntl = None

# Les fils d'un processus attendent leur tour (sémaphore), les processus se le passent par un
# verrou de fichier dans /tmp. La mémoire du décodage ne dépend plus du nombre de processus ni
# d'envois simultanés.
DECODING = threading.BoundedSemaphore(1)
DECODING_LOCK = Path(tempfile.gettempdir()) / "fildeau-decodage.lock"
# Attente de son tour au plus, en secondes : une photo se décode en moins d'une seconde
# d'ordinaire. Au-delà, l'envoi est refusé avec un message, sans rien enregistrer.
DECODING_WAIT = 30.0
DECODING_POLL = 0.05
BUSY = "busy"


class ImageTooLarge(ValueError):
    """Image écartée avant tout décodage : trop de points pour la mémoire du serveur."""


# Tout ce que Pillow lève sur une image abîmée, incomplète ou trop grande.
UNREADABLE = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def _busy(name: str) -> ValidationError:
    return ValidationError(
        f"La photo « {name} » n'a pas pu être traitée : le serveur traite d'autres photos en ce "
        "moment. Réessayez dans une minute.",
        code=BUSY,
    )


@contextlib.contextmanager
def decoding_turn(name: str, wait: float | None = None) -> Iterator[None]:
    """Tour de décodage : un seul à la fois dans le conteneur, et entre les conteneurs qui
    partagent /tmp (D-065, T1 D-157).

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


def reduced(stream, *, longest: int, transparent: bool, max_pixels: int) -> Image.Image:
    """Image RGB réduite à ``longest`` points sur son grand côté ; RGBA si elle a de la
    transparence et que ``transparent`` la garde.

    Seuls JPEG, PNG et WebP sont essayés, comme à l'envoi : aucun autre décodeur de Pillow n'est
    exposé. Lève une erreur de ``UNREADABLE`` si l'image ne peut pas être lue.
    """
    with Image.open(stream, formats=list(IMAGES)) as image:
        if image.width * image.height > max_pixels:
            raise ImageTooLarge(f"{image.width} × {image.height} points")
        image.draft("RGB", (longest, longest))  # JPEG : décodé directement plus petit
        keeps_alpha = transparent and (
            image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
        )
        picture = image.convert("RGBA" if keeps_alpha else "RGB")
    picture.thumbnail((longest, longest))
    return picture
