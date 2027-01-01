"""Fichiers de chantiers restés sans ligne (D-907, TM-170).

Un fichier est écrit avant sa ligne. Si la page échoue après l'enregistrement, la base annule la
ligne et le fichier reste, sans que personne puisse l'ouvrir. La purge de nuit l'efface, avec
quatre garde-fous, puisqu'un fichier effacé ne revient que d'une sauvegarde :

- seulement les deux dossiers des chantiers, et les noms que Fildeau y écrit lui-même ;
- seulement après un jour : un envoi en cours n'est jamais touché ;
- jamais un fichier nommé par un champ de fichier, de n'importe quelle application ;
- rien du tout si une lecture échoue (l'erreur remonte avant le premier effacement), ou si aucune
  ligne ne nomme un fichier de chantier (mauvaise base, restauration à moitié faite).
"""

import re
from datetime import datetime, timedelta

from django.apps import apps
from django.core.files.storage import default_storage
from django.db.models import FileField
from django.utils import timezone

from .files import DOCUMENTS, PHOTOS

AGE = timedelta(days=1)
ROOT = "chantiers/"
YEAR = re.compile(r"\d{4}")
NAME = re.compile(r"[0-9a-f]{32}\.[a-z0-9]{2,5}")  # ``core.uploads.generated_name``


def _old_files(now: datetime) -> list[str]:
    found = []
    for folder in (PHOTOS, DOCUMENTS):
        try:
            years, _ = default_storage.listdir(folder)
        except FileNotFoundError:
            continue  # aucun fichier de cette sorte encore
        for year in filter(YEAR.fullmatch, years):
            _, names = default_storage.listdir(f"{folder}/{year}")
            paths = [f"{folder}/{year}/{name}" for name in names if NAME.fullmatch(name)]
            found += [path for path in paths if _written_before(path, now - AGE)]
    return found


def _written_before(path: str, limit: datetime) -> bool:
    try:
        return default_storage.get_modified_time(path) < limit
    except FileNotFoundError:
        return False  # retiré entre-temps par son auteur


def _named() -> set[str]:
    """Chaque fichier de chantier nommé en base, lignes retirées comprises."""
    found = set()
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, FileField):
                rows = model._base_manager.filter(**{f"{field.name}__startswith": ROOT})
                found.update(rows.values_list(field.name, flat=True))
    return found


def purge(now: datetime | None = None) -> str:
    """Efface les fichiers sans ligne ; rend la ligne du compte rendu, vide s'il n'y en a pas."""
    old = _old_files(now or timezone.now())
    named = _named()  # lu après les fichiers : une ligne arrivée entre-temps compte
    if not named:
        return ""
    lost = [path for path in old if path not in named]
    for path in lost:
        default_storage.delete(path)
    return f"Chantiers : {len(lost)} fichier(s) sans ligne effacé(s)." if lost else ""
