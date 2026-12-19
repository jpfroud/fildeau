"""Recherche des véhicules (lot F12, spec 019, FR-019, revue T10) : groupe « Véhicules » de la
recherche de l'en-tête, pour le Bureau et la Direction seulement.

Chaque mot tapé est un morceau du nom ou de la plaque, accents et majuscules ignorés ; la plaque
est comparée sans son espace (« ge12 » trouve « GE 123456 »). Jamais l'identifiant du traceur
(FR-013) ; véhicules du parc seulement. La liste des véhicules n'a pas de recherche : le groupe
n'a pas de « Voir tout », son nombre est celui des véhicules trouvés.
"""

from django.db.models import Count, F, Value, Window
from django.db.models.functions import Replace
from django.urls import reverse

from apps.core.search import SHOWN, Group, Hit, containing, words

from .models import Vehicle


class VehicleSearch:
    title = "Véhicules"

    def search(self, user, text: str) -> Group | None:
        if not user.allows("office"):
            return None
        typed = words(text)
        if not typed:
            return None
        found = Vehicle.objects.in_fleet().annotate(
            compact=Replace(F("plate"), Value(" "), Value(""))
        )
        for word in typed:
            found = found.filter(containing("name", word) | containing("compact", word))
        rows = list(
            found.annotate(found_total=Window(Count("pk"))).order_by("name", "plate", "pk")[:SHOWN]
        )
        if not rows:
            return None
        hits = [
            Hit(vehicle.name, vehicle.plate, reverse("fleet:vehicle", args=[vehicle.pk]), "i-van")
            for vehicle in rows
        ]
        return Group(self.title, rows[0].found_total, hits)
