"""Encadrés des apps du dessus sur la fiche d'un chantier (lot F8 ; contracts/routes.md, D-289).

Les chantiers ne connaissent pas la rubrique « Documents » (tests/test_boundaries.py) : elle
inscrit au démarrage une fonction qui rend son encadré en HTML (les documents de l'immeuble du
chantier), dans le respect des droits de la personne connectée. Sans inscription, la fiche
reste celle du lot F5.
"""

from collections.abc import Callable

from django.utils.safestring import SafeString

Maker = Callable[..., SafeString]

_makers: list[Maker] = []


def register(maker: Maker) -> Maker:
    """Appelée au démarrage par l'app qui fournit l'encadré (une seule fois par fonction)."""
    if maker not in _makers:
        _makers.append(maker)
    return maker


def boxes(request, worksite) -> list[SafeString]:
    """Encadrés HTML de la fiche, déjà rendus et échappés par leurs gabarits."""
    return [maker(request, worksite) for maker in _makers]
