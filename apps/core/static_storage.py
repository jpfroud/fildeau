"""Fichiers statiques mis en ligne : la feuille de style sans ses commentaires (D-741).

La feuille du projet explique chaque règle : la moitié de son poids ne sert qu'à qui la modifie.
``collectstatic`` garde le fichier du dépôt tel quel et sert, sous son nom à empreinte, la même
feuille sans commentaires. Aucune règle n'est réécrite. Les feuilles des autres (Leaflet,
administration) ne sont pas touchées : leur licence peut être dans un commentaire.
"""

import re

from django.core.files.base import ContentFile
from whitenoise.storage import CompressedManifestStaticFilesStorage

OURS = ("core/site.css", "fleet/fleet.css")

# Une chaîne (une image en « data: » peut contenir « /* ») ou un commentaire.
_TOKEN = re.compile(r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|[ \t]*/\*.*?\*/""", re.DOTALL)
_BLANK_LINES = re.compile(r"\n[ \t]*(?=\n)")


def without_comments(css: str) -> str:
    """La même feuille sans commentaires ni lignes vides. Un commentaire vaut un blanc : deux mots
    qu'il séparait ne se collent pas."""
    kept = _TOKEN.sub(lambda found: found.group(1) or " ", css)
    return _BLANK_LINES.sub("", kept).strip() + "\n"


class _Light:
    """Le dépôt de fichiers d'origine, qui rend nos feuilles sans commentaires."""

    def __init__(self, storage):
        self._storage = storage

    def open(self, path, mode="rb"):
        with self._storage.open(path, mode) as source:
            return ContentFile(without_comments(source.read().decode("utf-8")).encode("utf-8"))


class LightManifestStorage(CompressedManifestStaticFilesStorage):
    """Noms à empreinte et versions compressées de WhiteNoise, avec nos feuilles allégées."""

    def post_process(self, paths, *args, **kwargs):
        light = {
            name: (_Light(storage) if name.replace("\\", "/") in OURS else storage, path)
            for name, (storage, path) in paths.items()
        }
        yield from super().post_process(light, *args, **kwargs)
