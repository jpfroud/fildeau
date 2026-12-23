"""Recherche des bons reçus (lot F8 ; R5, R7, FR-020) : une seule règle pour la liste « Bons
reçus » et pour son groupe de la recherche globale.

Chaque mot tapé commence un mot de ce qui est lu sur le bon : l'adresse entière (« exemple 97 »),
qui est sur place, la régie, la référence, le problème, l'objet, l'expéditeur, le nom du fichier
(R01-14, R01-15) ; ou le texte tapé est un morceau d'un de ces champs, ou un numéro de téléphone,
sur ses chiffres seuls. Accents et majuscules ignorés. Le groupe cherche dans tous les bons, quel
que soit leur état ; « Voir tout » ouvre la liste sur « Tous » (``ALL``), filtrée de même.
"""

from urllib.parse import urlencode

from django.db.models import Count, Q, Window
from django.db.models.lookups import Regex
from django.urls import reverse
from django.utils import timezone

from apps.core.search import SHOWN, Group, Hit, containing, folded, full_text, matching, words
from apps.directory.search import phone_matches

from .models import ReceivedOrder

ALL = "tous"
SEARCHED = (
    "proposed_street",
    "proposed_number",
    "proposed_postal_code",
    "proposed_city",
    "proposed_contact_name",
    "proposed_requester__name",
    "read_requester_name",
    "proposed_reference",
    "proposed_problem",
    "subject",
    "sender_name",
    "sender",
    "original_name",
)
PHONES = ("proposed_contact_phone", "proposed_concierge_phone", "read_requester_phone")


def _each_word(text: str) -> Q:
    """Chaque mot tapé commence un mot de ce qui est lu, où qu'il soit ; « l'exemple » ou
    « BT-12 » : ses morceaux l'un après l'autre."""
    read = full_text(*SEARCHED)
    typed = [parts for piece in text.split() if (parts := words(piece))]
    if not typed:
        return Q(pk__in=[])
    single = [parts[0] for parts in typed if len(parts) == 1]
    found = matching(read, single) if single else Q()
    for parts in typed:
        if len(parts) > 1:
            pattern = "(^|[^a-z0-9])" + "[^a-z0-9]{1,2}".join(parts)
            found &= Q(Regex(folded(read), pattern))
    return found


def searched(orders, text: str):
    """Bons où se trouve ce qui est tapé (règle en tête du module)."""
    if not text:
        return orders
    found = _each_word(text)
    for name in SEARCHED:
        found |= containing(name, text)
    for name in PHONES:
        found |= phone_matches(name, text)
    return orders.filter(found)


class ReceivedOrderSearch:
    title = "Bons reçus"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        found = searched(ReceivedOrder.objects.orders(), text).order_by("-received_at", "-pk")
        rows = list(found.annotate(found_total=Window(Count("pk")))[:SHOWN])
        if not rows:
            return None
        hits = [
            Hit(
                order.title,
                f"Reçu le {timezone.localtime(order.received_at):%d.%m.%Y} · "
                f"{order.get_status_display()}",
                reverse("intake:detail", args=[order.pk]),
                order.icon,
            )
            for order in rows
        ]
        more = f"{reverse('intake:inbox')}?{urlencode({'etat': ALL, 'q': text})}"
        return Group(self.title, rows[0].found_total, hits, more)
