"""Groupe « Documents » de la recherche globale (lot F8 ; R6, R7, FR-020, D-283).

Le prédicat de la vue « Tous les fichiers » de la rubrique, filtrée par le texte, vers
laquelle mène « Voir tout » : chaque mot commence un mot du libellé ou du nom d'un fichier,
accents ignorés, pour les quatre sortes de fichiers et avec leurs droits (R3). Le nombre est
celui de cette vue (somme des comptages des branches, mêmes filtres) ; les dix premiers dans
son ordre.
"""

from django.urls import reverse
from django.utils import timezone

from apps.core.search import SHOWN, Group, Hit

from . import catalog


class DocumentSearch:
    title = "Documents"

    def search(self, user, text: str) -> Group | None:
        filters = catalog.Filters(view=catalog.VIEW_ALL, text=text)
        found = catalog.page(user, filters, 1, size=SHOWN)
        if not found.total:
            return None
        hits = [
            Hit(
                row.title,
                " · ".join(
                    filter(
                        None,
                        (
                            row.nature_label,
                            row.target_label,
                            row.street,
                            f"{timezone.localtime(row.at):%d.%m.%Y}",
                        ),
                    )
                ),
                row.url,
                row.icon,
            )
            for row in found.rows
        ]
        return Group(self.title, found.total, hits, f"{reverse('documents:list')}{filters.query()}")
