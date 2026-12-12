"""Historique des demandes d'un immeuble ou d'un lieu, sur sa fiche (FR-029, CA-9).

Le répertoire ne connaît pas les demandes (frontière directory ← interventions) : l'app qui
les gère enregistre au démarrage une fonction qui rend cet historique en HTML, dans le
respect des droits de la personne connectée.
"""

from collections.abc import Callable

from django.utils.safestring import SafeString

Provider = Callable[..., SafeString]

_providers: list[Provider] = []


def register(provider: Provider) -> Provider:
    """Appelée au démarrage par l'app qui fournit l'historique (une seule fois par fonction)."""
    if provider not in _providers:
        _providers.append(provider)
    return provider


def blocks(request, *, building=None, location=None) -> list[SafeString]:
    """Blocs HTML à afficher sur la fiche, déjà rendus et échappés par leurs gabarits."""
    return [provider(request, building=building, location=location) for provider in _providers]
