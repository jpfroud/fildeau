"""Blocs des apps du dessus sur la fiche d'un immeuble ou d'un lieu : l'historique des
demandes (FR-029, CA-9) et, depuis le lot F8, les documents qui y sont rangés.

Le répertoire ne connaît ni les demandes ni les documents (frontières directory ←
interventions ← documents) : chaque app enregistre au démarrage une fonction qui rend son bloc
en HTML, dans le respect des droits de la personne connectée, dans l'ordre des apps. Le
contrat ne change pas.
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
