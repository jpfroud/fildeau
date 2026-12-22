"""Encadrés des apps du dessus sur la fiche d'un chantier (lot F8 ; contracts/routes.md, D-289).

Les chantiers ne connaissent ni la rubrique « Documents » ni le dépôt (tests/test_boundaries.py) :
chacun inscrit au démarrage une fonction qui rend son encadré en HTML, dans le respect des droits
de la personne connectée, pour les onglets où il se montre : les documents de l'immeuble sous
« Plans » et « Documents » (lot F8), le matériel pris au dépôt sous « Étapes » (lot F9). Sans
inscription, la fiche reste celle du lot F5.

Un sous-traitant (lot F11, revue R3) ne reçoit que les encadrés inscrits avec
``subcontractors=True`` : les autres ne sont même pas appelés pour lui. Aucun ne l'est encore.
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager

from django.utils.html import format_html_join
from django.utils.safestring import SafeString

Maker = Callable[..., SafeString]

# Onglets des plans et documents (lot F8) : ceux d'une inscription sans onglet précisé.
PAPERS = ("plans", "documents")

_makers: list[tuple[Maker, tuple[str, ...]]] = []
# Encadrés montrés aussi aux sous-traitants (lot F11) : les autres leur sont refusés.
_shared: list[Maker] = []


def register(maker: Maker, *, tabs: Iterable[str] = PAPERS, subcontractors: bool = False) -> Maker:
    """Appelée au démarrage par l'app qui fournit l'encadré (une seule fois par fonction) ;
    ``subcontractors`` : montré aussi aux sous-traitants (refusé par défaut, lot F11)."""
    if all(known is not maker for known, _ in _makers):
        _makers.append((maker, tuple(tabs)))
        if subcontractors:
            _shared.append(maker)
    return maker


def boxes(request, worksite, tab: str) -> list[SafeString]:
    """Encadrés HTML de l'onglet affiché, déjà rendus et échappés par leurs gabarits ; seules les
    fonctions inscrites pour cet onglet, et pour un sous-traitant celles qui lui sont ouvertes,
    sont appelées (aucune lecture pour les autres)."""
    subcontractor = request.user.is_subcontractor
    return [
        maker(request, worksite)
        for maker, tabs in _makers
        if tab in tabs and (not subcontractor or any(known is maker for known in _shared))
    ]


def open_to_subcontractors() -> list[Maker]:
    """Encadrés inscrits pour les sous-traitants (aucun dans le lot F11 : test)."""
    return list(_shared)


@contextmanager
def use(makers: Iterable[Maker | tuple[Maker, Iterable[str]]] = ()) -> Iterator[None]:
    """Remplace les inscriptions le temps d'un bloc (tests) : une fonction seule se montre sous
    les plans et documents, un couple ``(fonction, onglets)`` sous ces onglets."""
    saved, saved_shared = list(_makers), list(_shared)
    _makers[:] = [
        (item[0], tuple(item[1])) if isinstance(item, tuple) else (item, PAPERS) for item in makers
    ]
    _shared[:] = []
    try:
        yield
    finally:
        _makers[:] = saved
        _shared[:] = saved_shared


# Lot F13 (revue RV7) : notes d'une app du dessus, chacune muette sans inscription.
# - « Chantiers terminés » de « À facturer » : une note par chantier (numéro) ;
# - carte « Suivi financier » : une note par acompte ;
# - « Nouveau chantier » : un bloc au-dessus du formulaire.
_invoice_notes: list[Maker] = []
_deposit_notes: list[Maker] = []
_creation_blocks: list[Maker] = []


def register_invoice_notes(maker: Maker) -> Maker:
    if maker not in _invoice_notes:
        _invoice_notes.append(maker)
    return maker


def invoice_notes(request, number: str) -> SafeString:
    notes = ((maker(request, number=number),) for maker in _invoice_notes)
    return format_html_join("", "{}", notes)


def register_deposit_notes(maker: Maker) -> Maker:
    if maker not in _deposit_notes:
        _deposit_notes.append(maker)
    return maker


def deposit_notes(request, deposit_pk: int) -> SafeString:
    return format_html_join(
        "", "{}", ((maker(request, deposit_pk=deposit_pk),) for maker in _deposit_notes)
    )


def register_creation_block(maker: Maker) -> Maker:
    if maker not in _creation_blocks:
        _creation_blocks.append(maker)
    return maker


def creation_blocks(request) -> list[SafeString]:
    return [block for block in (maker(request) for maker in _creation_blocks) if block]
