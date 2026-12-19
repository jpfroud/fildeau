"""Recherche des bons reçus (lot F8 ; R5, R7, FR-020) : une seule règle pour la liste « Bons
reçus » et pour son groupe de la recherche globale.

Le texte tapé est un morceau d'un des champs (expéditeur, objet, nom du fichier, propositions
de rattachement), accents et majuscules ignorés. Le groupe cherche dans tous les bons, quel que
soit leur état ; « Voir tout » ouvre la liste sur « Tous » (``ALL``), filtrée de même.
"""

from urllib.parse import urlencode

from django.db.models import Count, Q, Window
from django.urls import reverse
from django.utils import timezone

from apps.core.search import SHOWN, Group, Hit, containing
from apps.directory.models import Requester

from .models import ReceivedOrder

ALL = "tous"
SEARCHED = (
    "sender",
    "sender_name",
    "subject",
    "original_name",
    "proposed_reference",
    "proposed_street",
    "proposed_city",
)


def searched(orders, text: str):
    """Bons dont un champ contient le texte ; la régie proposée est lue par une sous-requête
    (un bon sans proposition reste trouvé par ses autres champs)."""
    if not text:
        return orders
    found = Q(proposed_requester__in=Requester.objects.filter(containing("name", text)))
    for name in SEARCHED:
        found |= containing(name, text)
    return orders.filter(found)


class ReceivedOrderSearch:
    title = "Bons reçus"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        found = searched(ReceivedOrder.objects.all(), text).order_by("-received_at", "-pk")
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        hits = [
            Hit(
                order.title,
                f"Reçu le {timezone.localtime(order.received_at):%d.%m.%Y} · "
                f"{order.get_status_display()}",
                reverse("intake:detail", args=[order.pk]),
                "i-image" if order.is_photo else "i-file",
            )
            for order in rows
        ]
        more = f"{reverse('intake:inbox')}?{urlencode({'etat': ALL, 'q': text})}"
        return Group(self.title, rows[0].found_total, hits, more)
