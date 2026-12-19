"""Pastille de la cloche (FR-002) : nombre de notifications non lues de la personne connectée.

Objet paresseux : compté seulement si la page affiche la cloche (une page sans en-tête ne
lance aucune requête) ; jamais pour un visiteur non connecté.
"""

from dataclasses import dataclass

from django.utils.functional import SimpleLazyObject

from . import services

MAX_SHOWN = 9


@dataclass(frozen=True)
class Bell:
    count: int

    @property
    def badge(self) -> str:
        """« 9+ » au-delà de 9 (FR-002)."""
        return f"{MAX_SHOWN}+" if self.count > MAX_SHOWN else str(self.count)

    @property
    def spoken(self) -> str:
        """Texte des lecteurs d'écran (spec 004, US5, scénario 1)."""
        if self.count == 0:
            return "Aucune notification non lue"
        if self.count == 1:
            return "1 notification non lue"
        return f"{self.count} notifications non lues"

    def as_json(self) -> dict:
        return {"unread": self.count, "badge": self.badge, "spoken": self.spoken}


def bell(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"nav_bell": SimpleLazyObject(lambda: Bell(services.unread_count(user)))}
