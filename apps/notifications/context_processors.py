"""Pastille de la cloche (FR-002) : nombre de notifications non lues de la personne connectée ;
avec elle, la pastille rouge du menu « Groupes de discussion » et de sa tuile (spec 012,
FR-018) : les deux nombres viennent d'une seule lecture de la base (D-042).

Objets paresseux : comptés seulement si la page affiche la cloche ou le menu (une page sans
en-tête ne lance aucune requête) ; jamais pour un visiteur non connecté.
"""

from dataclasses import dataclass
from functools import cache

from django.utils.functional import SimpleLazyObject

from apps.chat.access import menu_badge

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
    counts = cache(lambda: services.shell_counts(user))
    return {
        "nav_bell": SimpleLazyObject(lambda: Bell(counts()[0])),
        "nav_chat": SimpleLazyObject(lambda: menu_badge(counts()[1])),
    }
