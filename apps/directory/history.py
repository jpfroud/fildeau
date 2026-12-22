"""Blocs des apps du dessus sur la fiche d'un immeuble ou d'un lieu : l'historique des
demandes (FR-029, CA-9) et, depuis le lot F8, les documents qui y sont rangés.

Le répertoire ne connaît ni les demandes ni les documents (frontières directory ←
interventions ← documents) : chaque app enregistre au démarrage une fonction qui rend son bloc
en HTML, dans le respect des droits de la personne connectée, dans l'ordre des apps. Le
contrat ne change pas.

Depuis le lot F11, la fiche d'une entreprise a son propre registre (``register_company``) : le
bloc « Sous-traitants » vient de l'app des sous-traitants, que le répertoire n'importe pas.
Depuis le lot L5 (D-490), la fiche d'un demandeur a le sien (``register_requester`` : ses
interventions, ses chantiers et, quand bexio est activé, son contact bexio : lot F13) et celle
d'un immeuble reçoit aussi ses chantiers (``register``).
"""

from collections.abc import Callable

from django.utils.safestring import SafeString

Provider = Callable[..., SafeString]

_providers: list[Provider] = []
# Blocs longs montrés après les autres (A-G3) : l'historique des demandes, jusqu'à vingt cartes,
# ne repousse plus « Entretiens », « Documents » ni « Chantiers » au bas de la fiche.
_last: set[Provider] = set()
_company_providers: list[Provider] = []
_requester_providers: list[Provider] = []


def register(provider: Provider, *, last: bool = False) -> Provider:
    """Appelée au démarrage par l'app qui fournit un bloc (une seule fois par fonction) ;
    ``last`` : après les blocs des autres apps, quel que soit l'ordre des apps."""
    if provider not in _providers:
        _providers.append(provider)
    if last:
        _last.add(provider)
    return provider


def blocks(request, *, building=None, location=None) -> list[SafeString]:
    """Blocs HTML à afficher sur la fiche, déjà rendus et échappés par leurs gabarits : dans
    l'ordre des apps, les blocs ``last`` à la fin."""
    ordered = sorted(_providers, key=lambda provider: provider in _last)
    return [provider(request, building=building, location=location) for provider in ordered]


def register_company(provider: Provider) -> Provider:
    """Bloc de la fiche d'une entreprise (lot F11), enregistré une seule fois par fonction."""
    if provider not in _company_providers:
        _company_providers.append(provider)
    return provider


def company_blocks(request, company) -> list[SafeString]:
    return [provider(request, company=company) for provider in _company_providers]


def register_requester(provider: Provider, *, first: bool = False) -> Provider:
    """Bloc de la fiche d'un demandeur (lot L5, D-490), enregistré une seule fois par fonction.

    ``first`` : avant les autres, juste après les coordonnées. C'est la place du contact bexio
    (lot F13), qui dit qui est le demandeur et non ce qu'il a demandé.
    """
    if provider not in _requester_providers:
        _requester_providers.insert(0 if first else len(_requester_providers), provider)
    return provider


def requester_blocks(request, requester) -> list[SafeString]:
    """Blocs de la fiche d'un demandeur, dans l'ordre d'inscription ; un bloc vide ne compte pas
    (sans activation, bexio n'écrit rien et la fiche reste la même : lot F13, revue RV7)."""
    return [
        block
        for block in (provider(request, requester=requester) for provider in _requester_providers)
        if block
    ]
