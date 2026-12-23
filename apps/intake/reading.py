"""Lecture du texte d'un PDF reçu, dans un processus à part et borné (FR-009, D-170, R2, R8).

Le PDF est un fichier non fiable : il est lu par ``pdftext.py`` dans un processus Python
isolé, sans aucune variable d'environnement (ni clé de l'application, ni mot de passe de la
base ou de la boîte), arrêté au bout du délai. Aucun échec n'empêche la réception du bon :
le résultat est alors « illisible ». Une seule lecture lourde à la fois dans le conteneur :
même tour que le décodage des photos (``apps.interventions.photos.decoding_turn``).
"""

import json
import subprocess  # nosec B404 — programme fixe (Python), arguments fixes, sans shell.
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError

from apps.interventions import photos

SCRIPT = Path(__file__).resolve().with_name("pdftext.py")
TIMEOUT = 15.0
# Le JSON attendu tient en quelques centaines de ko (texte coupé à 50 000 caractères).
MAX_OUTPUT = 1024 * 1024
# En dessous, la lecture ne commence pas : le PDF est reçu sans être lu.
MIN_READ = 1.0

FOUND, NO_TEXT, UNREADABLE = "found", "no_text", "unreadable"
STATUSES = frozenset({FOUND, NO_TEXT, UNREADABLE})


@dataclass(frozen=True)
class PdfText:
    status: str
    text: str = ""
    pages: int = 0
    protected: bool = False  # un mot de passe l'ouvre (R01-20)


NOT_READ = PdfText(UNREADABLE)


def _run(data: bytes, timeout: float) -> PdfText:
    try:
        completed = subprocess.run(  # noqa: S603  # nosec B603 — sans shell, arguments fixes.
            [sys.executable, "-I", "-B", str(SCRIPT)],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env={},
            check=False,
        )
    except subprocess.TimeoutExpired, OSError:
        return NOT_READ
    if completed.returncode != 0 or len(completed.stdout) > MAX_OUTPUT:
        return NOT_READ
    try:
        answer = json.loads(completed.stdout)
        status, text, pages = answer["status"], answer["text"], answer["pages"]
        protected = answer.get("protected") is True
    except ValueError, KeyError, TypeError:
        return NOT_READ
    if status not in STATUSES or not isinstance(text, str) or not isinstance(pages, int):
        return NOT_READ
    return PdfText(status, text if status == FOUND else "", max(0, pages), protected)


def read_pdf(
    data: bytes, *, wait: float | None = None, timeout: float = TIMEOUT, deadline=None
) -> PdfText:
    """Texte du PDF, ou « sans texte », ou « illisible » ; jamais d'exception pour le fichier.

    ``wait`` : attente du tour de décodage ; ``deadline`` (time.monotonic) : fin du budget de
    l'envoi entier (attente et lecture comprises), au-delà le PDF est reçu sans être lu.
    """
    if deadline is not None:
        left = deadline - time.monotonic()
        if left < MIN_READ:
            return NOT_READ
        wait = left if wait is None else min(wait, left)
    try:
        with photos.decoding_turn("bon", wait):
            if deadline is not None:
                timeout = min(timeout, deadline - time.monotonic())
            if timeout < MIN_READ:
                return NOT_READ
            return _run(data, timeout)
    except ValidationError as error:
        # Serveur occupé (autres photos ou bons en cours) : reçu sans être lu.
        if error.code == photos.BUSY:
            return NOT_READ
        raise
