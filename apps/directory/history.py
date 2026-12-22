"""Blocs des apps du dessus sur la fiche d'un immeuble ou d'un lieu : l'historique des
demandes (FR-029, CA-9) et, depuis le lot F8, les documents qui y sont rangés.

Le répertoire ne connaît ni les demandes ni les documents (frontières directory ←
interventions ← documents) : chaque app enregistre au démarrage une fonction qui rend son bloc
en HTML, dans le respect des droits de la personne connectée, dans l'ordre des apps. Le
contrat ne change pas.

Depuis le lot F11, la fiche d'une entreprise a son propre registre (``register_company``) : le
bloc « Sous-traitants » vient de l'app des sous-traitants, que le répertoire n'importe pas.
"""

from collections.abc import Callable

from django.utils.safestring import SafeString

Provider = Callable[..., SafeString]

_providers: list[Provider] = []
_company_providers: list[Provider] = []


def register(provider: Provider) -> Provider:
    """Appelée au démarrage par l'app qui fournit l'historique (une seule fois par fonction)."""
    if provider not in _providers:
        _providers.append(provider)
    return provider


def blocks(request, *, building=None, location=None) -> list[SafeString]:
    """Blocs HTML à afficher sur la fiche, déjà rendus et échappés par leurs gabarits."""
    return [provider(request, building=building, location=location) for provider in _providers]


def register_company(provider: Provider) -> Provider:
    """Bloc de la fiche d'une entreprise (lot F11), enregistré une seule fois par fonction."""
    if provider not in _company_providers:
        _company_providers.append(provider)
    return provider


def company_blocks(request, company) -> list[SafeString]:
    return [provider(request, company=company) for provider in _company_providers]


# Fiche d'un demandeur (lot F13, revue RV7) : le contact bexio vient de l'app bexio, que le
# répertoire n'importe pas. Sans inscription, ou sans activation, la fiche reste la même.
_requester_providers: list[Provider] = []


def register_requester(provider: Provider) -> Provider:
    if provider not in _requester_providers:
        _requester_providers.append(provider)
    return provider


def requester_blocks(request, requester) -> list[SafeString]:
    return [
        block
        for block in (provider(request, requester=requester) for provider in _requester_providers)
        if block
    ]
