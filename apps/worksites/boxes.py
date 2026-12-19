"""Encadrés des apps du dessus sur la fiche d'un chantier (lot F8 ; contracts/routes.md, D-289).

Les chantiers ne connaissent ni la rubrique « Documents » ni le dépôt (tests/test_boundaries.py) :
chacun inscrit au démarrage une fonction qui rend son encadré en HTML, dans le respect des droits
de la personne connectée, pour les onglets où il se montre : les documents de l'immeuble sous
« Plans » et « Documents » (lot F8), le matériel pris au dépôt sous « Étapes » (lot F9). Sans
inscription, la fiche reste celle du lot F5.
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager

from django.utils.safestring import SafeString

Maker = Callable[..., SafeString]

# Onglets des plans et documents (lot F8) : ceux d'une inscription sans onglet précisé.
PAPERS = ("plans", "documents")

_makers: list[tuple[Maker, tuple[str, ...]]] = []


def register(maker: Maker, *, tabs: Iterable[str] = PAPERS) -> Maker:
    """Appelée au démarrage par l'app qui fournit l'encadré (une seule fois par fonction)."""
    if all(known is not maker for known, _ in _makers):
        _makers.append((maker, tuple(tabs)))
    return maker


def boxes(request, worksite, tab: str) -> list[SafeString]:
    """Encadrés HTML de l'onglet affiché, déjà rendus et échappés par leurs gabarits ; seules les
    fonctions inscrites pour cet onglet sont appelées (aucune lecture pour les autres)."""
    return [maker(request, worksite) for maker, tabs in _makers if tab in tabs]


@contextmanager
def use(makers: Iterable[Maker | tuple[Maker, Iterable[str]]] = ()) -> Iterator[None]:
    """Remplace les inscriptions le temps d'un bloc (tests) : une fonction seule se montre sous
    les plans et documents, un couple ``(fonction, onglets)`` sous ces onglets."""
    saved = list(_makers)
    _makers[:] = [
        (item[0], tuple(item[1])) if isinstance(item, tuple) else (item, PAPERS) for item in makers
    ]
    try:
        yield
    finally:
        _makers[:] = saved
