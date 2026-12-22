"""Groupe « Interventions » de la recherche globale (lot F8, R6, D-283).

Même prédicat, mêmes droits et même ordre que le suivi dans tous les états, vers lequel mène
« Voir tout » : le nombre du groupe est celui de la liste (revue technique, R5). Le nombre et
les dix premières interventions sont lus en une requête.
"""

from urllib.parse import urlencode

from django.db.models import Count, Window
from django.urls import reverse

from apps.core.search import SHOWN, Group, Hit

from . import tracking
from .access import interventions_visible_to


class InterventionSearch:
    title = "Interventions"

    def search(self, user, text: str) -> Group | None:
        found = tracking.filter_interventions(
            interventions_visible_to(user), {"etat": tracking.ALL, "q": text}
        )
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        hits = [
            Hit(
                title=f"{intervention.number} · {intervention.title}",
                # Nature comme sur les autres écrans (« Dépannage » ou « Entretien », F14).
                detail=" · ".join(
                    (
                        intervention.kind_label,
                        str(intervention.location.building),
                        intervention.get_status_display(),
                    )
                ),
                url=reverse("interventions:detail", args=[intervention.number]),
                icon="i-wrench",
                card="interventions/_search_card.html",
                item=intervention,
            )
            for intervention in rows
        ]
        more = f"{reverse('billing:tracking')}?{urlencode({'etat': tracking.ALL, 'q': text})}"
        return Group(self.title, rows[0].found_total, hits, more)
