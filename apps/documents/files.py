"""Nom enregistré des fichiers de la rubrique « Documents » (lot F8 ; R4). Leurs types, leurs
tailles et leur contrôle sont ceux de tout ce que range le bureau (``core.office_files``, D-694)."""

import uuid

from django.utils import timezone

from apps.core import office_files

FOLDER = "documents"


def generated_name(content_type: str) -> str:
    """Chemin sous MEDIA_ROOT : ``documents/<année>/<aléatoire><extension du type reconnu>``,
    jamais le nom envoyé."""
    extension = office_files.extension(content_type)
    return f"{FOLDER}/{timezone.localdate():%Y}/{uuid.uuid4().hex}{extension}"
