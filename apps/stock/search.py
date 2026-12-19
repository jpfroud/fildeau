"""Groupe « Dépôt » de la recherche globale (spec 017, FR-031 ; règle de F8, D-283).

Même règle et même nombre que la liste du bureau sans filtre (articles actifs, chaque mot est
un morceau du nom, de la famille ou de l'emplacement, accents et majuscules ignorés) ; « Voir
tout » mène à cette liste filtrée par le texte. Réservé au bureau, comme la liste (FR-026) ;
les articles archivés n'y sont jamais. Une lecture.
"""

from urllib.parse import urlencode

from django.db.models import Count, Window
from django.urls import reverse

from apps.core.search import SHOWN, Group, Hit

from . import display, queries
from .models import Article


class ArticleSearch:
    title = "Dépôt"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        found = queries.searched(
            Article.objects.filter(queries.list_filter(queries.DEFAULT_FILTER)), text
        )
        rows = list(
            found.select_related("family")
            .annotate(found_total=Window(Count("pk")))
            .order_by("family__name", "family_id", "name", "pk")[:SHOWN]
        )
        if not rows:
            return None
        hits = [
            Hit(
                article.name,
                f"{article.family.name} · {display.quantity_text(article.quantity)} {article.unit}",
                reverse("stock:article", args=[article.pk]),
                "i-box",
            )
            for article in rows
        ]
        more = f"{reverse('stock:index')}?{urlencode({'q': text.strip()[:100]})}"
        return Group(self.title, rows[0].found_total, hits, more)
