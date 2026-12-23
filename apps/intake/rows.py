"""Ce que la liste des bons dit de chacun (recette du 22.12.2026, R01-15, R01-19, R03-4) : le titre
est l'adresse ; à côté, le problème, qui est sur place, la régie et la référence, rien deux fois."""

from django.db.models import Count

from apps.interventions.text import headline

from .already import known_references
from .models import ReceivedOrder, capital

# Deux lignes de la colonne, au plus.
PROBLEM_CHARS = 90


def prepared(orders: list) -> list:
    """Les bons d'une page de la liste, avec ce que leur rangée montre ; deux requêtes en tout."""
    known = known_references(orders)
    companions = ReceivedOrder.objects.filter(main__in=[order.pk for order in orders])
    photos = dict(companions.values_list("main").annotate(Count("pk")))
    for order in orders:
        order.known = order.pk in known
        order.photo_count = photos.get(order.pk, 0) + (1 if order.is_photo else 0)
        problem = capital(headline(order.proposed_problem, PROBLEM_CHARS))
        order.listed_problem = problem if order.proposed_address else ""
        known_requester = order.proposed_requester
        requester = known_requester.name if known_requester else order.read_requester_name
        facts = [order.proposed_contact_name, requester if order.listed_problem else ""]
        order.read_facts = [fact for fact in facts if fact]
    return orders
