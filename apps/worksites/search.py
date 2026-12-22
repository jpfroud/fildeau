"""Groupe « Chantiers » de la recherche globale (lot F8 ; R6, FR-020, D-283).

Même règle et mêmes droits que la liste des chantiers sur « Tous », vers laquelle mène « Voir
tout » (``forms.search_filter``) : nom, numéro, adresse entière et, pour le bureau seulement
(D-221), client, devis et facture ; accents ignorés. Le nombre et les dix premiers en une
lecture : les chantiers non annulés d'abord, les plus récents en tête (l'état d'un chantier se
calcule sur ses étapes ; la liste, elle, trie par état).
"""

from urllib.parse import urlencode

from django.db.models import Count, F, Window
from django.urls import reverse

from apps.core.search import SHOWN, Group, Hit, fold

from .access import worksites_visible_to
from .forms import search_filter
from .sheets import place_of


def _reference(worksite, text: str) -> str:
    """« facture RE-2027-0031 » ou « devis DE-2026-0147 » quand c'est elle qui a été tapée : le
    bureau voit pourquoi ce chantier est là (R38-11). Jamais appelée pour le terrain."""
    typed = fold(" ".join(text.split()))
    if len(typed) < 3:
        return ""
    for label, reference in (
        ("facture", worksite.invoice_reference),
        ("devis", worksite.quote_reference),
    ):
        if typed in fold(reference):
            return f"{label} {reference}"
    return ""


class WorksiteSearch:
    title = "Chantiers"

    def search(self, user, text: str) -> Group | None:
        # La recherche globale sert le personnel : rien à un sous-traitant, même si une route
        # s'ouvrait par erreur (lot F11, R10).
        if not user.allows("office_or_field"):
            return None
        office = user.allows("office")
        found = (
            worksites_visible_to(user)
            .filter(search_filter(text, office=office))
            .select_related("building", "requester")
            .order_by(F("cancelled_at").desc(nulls_first=True), "-created_at", "-pk")
        )
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        hits = []
        for worksite in rows:
            detail = [place_of(worksite.building)]
            if office:
                detail.append(worksite.requester.name)
                if reference := _reference(worksite, text):
                    detail.append(reference)
            if worksite.cancelled_at:
                detail.append("annulé")
            hits.append(
                Hit(
                    f"{worksite.number} · {worksite.name}",
                    " · ".join(detail),
                    reverse("worksites:detail", args=[worksite.number]),
                    "i-helmet",
                )
            )
        more = f"{reverse('worksites:list')}?{urlencode({'etat': 'tous', 'q': text})}"
        return Group(self.title, rows[0].found_total, hits, more)
