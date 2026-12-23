"""Registre des tableaux du bureau (lot F15) et lecture commune à la page et à l'export.

Un tableau : sa déclaration (``columns.Table``), son formulaire de filtres, sa source (une
fonction qui lit les lignes en un nombre fixe de requêtes), la route de sa page et le nom de
ses lignes. La page et l'export lisent les mêmes lignes de la même façon (research.md R8) :
colonnes du rôle, filtres de l'adresse, tri demandé, toutes les pages.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from django.http import HttpRequest
from django.utils import timezone

from apps.core.templatetags.french import count_text

from . import columns
from .columns import Column, Ordering, Table
from .forms import FilterForm
from .sources import hours, maintenance, no_order, to_invoice, worksites


@dataclass(frozen=True)
class Listing:
    table: Table
    form: type[FilterForm]
    # (compte, filtres, jour) -> lignes : dictionnaires indexés par la clé des colonnes.
    source: Callable[..., list[dict]]
    view: str
    noun: tuple[str, str]  # « chantier », « chantiers »
    # Ligne de total sous le tableau (« Heures par mois ») : (lignes) -> valeurs par clé.
    total: Callable[[list[dict]], dict] | None = None
    # (compte, jour) -> y a-t-il quoi que ce soit, sans les filtres ? Lu seulement quand la page
    # est vide, pour dire « rien encore » plutôt que « rien pour ces filtres ».
    anything: Callable[..., bool] | None = None
    # (filtres) -> (dans le nom du fichier, onglet de la feuille) : un tableau d'une période la
    # nomme à la place du jour de l'export (« Heures par mois », recette R44-11, D-654).
    period: Callable[[dict], tuple[str, str]] | None = None
    # Recette R55-4 (D-658) : un tableau qui mêle l'actif et le fini s'ouvre sur l'actif ; sans
    # autre filtre, la ligne du nombre dit aussi le nombre de tout (« 33 chantiers actifs sur
    # 479 ») et mène à tout en un toucher. (compte) -> nombre de tout.
    overall: Callable[..., int] | None = None
    active_noun: tuple[str, str] = ("", "")
    show_all: str = ""  # filtre de l'adresse de « Voir tous »
    # Recherche sans résultat dans l'actif (recette R38-11, suite) : (compte, filtres, jour) -> le
    # filtre où l'on a cherché et le nombre de lignes trouvées dans tout le tableau, ou None.
    elsewhere: Callable[..., tuple[str, int] | None] | None = None

    def empty_text(self, user, today: date) -> str:
        """Phrase d'un tableau vide : rien encore, ou rien pour ces filtres."""
        if self.table.nothing and self.anything is not None and not self.anything(user, today):
            return self.table.nothing
        return self.table.empty

    def count_text(self, count: int, noun: tuple[str, str] | None = None) -> str:
        """« 0 ligne », « 1 ligne », « 2 lignes » (singulier jusqu'à un, en français)."""
        noun = noun or self.noun
        return f"{count_text(count)} {noun[1] if count > 1 else noun[0]}"


LISTINGS: dict[str, Listing] = {
    worksites.TABLE.slug: Listing(
        worksites.TABLE,
        worksites.Filters,
        worksites.rows,
        "tables:worksites",
        worksites.NOUN,
        anything=worksites.anything,
        overall=worksites.overall,
        active_noun=worksites.ACTIVE_NOUN,
        show_all=worksites.SHOW_ALL,
        elsewhere=worksites.elsewhere,
    ),
    no_order.TABLE.slug: Listing(
        no_order.TABLE,
        no_order.Filters,
        no_order.rows,
        "tables:no_order",
        no_order.NOUN,
        anything=no_order.anything,
    ),
    hours.TABLE.slug: Listing(
        hours.TABLE,
        hours.Filters,
        hours.rows,
        "tables:hours",
        hours.NOUN,
        total=hours.total,
        anything=hours.anything,
        period=hours.period,
    ),
    to_invoice.TABLE.slug: Listing(
        to_invoice.TABLE,
        to_invoice.Filters,
        to_invoice.rows,
        "tables:to_invoice",
        to_invoice.NOUN,
        anything=to_invoice.anything,
    ),
    maintenance.TABLE.slug: Listing(
        maintenance.TABLE,
        maintenance.Filters,
        maintenance.rows,
        "tables:maintenance",
        maintenance.NOUN,
        anything=maintenance.anything,
    ),
}


@dataclass(frozen=True)
class Reading:
    columns: tuple[Column, ...]
    filters: dict
    ordering: Ordering
    rows: list[dict]


def read(listing: Listing, request: HttpRequest, today: date | None = None) -> Reading:
    """Les lignes du tableau pour ce compte : colonnes de son rôle, filtres, tri, toutes pages."""
    user = request.user
    shown = listing.table.columns_for(user)
    filters = listing.form(request.GET).filters()
    rows = listing.source(user, filters, today or timezone.localdate())
    wanted = columns.ordering(listing.table, shown, request.GET)
    return Reading(shown, filters, wanted, columns.sort_rows(rows, shown, wanted))
