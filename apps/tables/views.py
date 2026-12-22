"""Vues de la rubrique « Tableaux » (lot F15, contracts/routes.md) : lecture seule, aucun POST.

Chaque vue déclare sa politique : ``office`` pour les tableaux et leurs exports, ``direction``
pour les statistiques et l'import (D-345). Les colonnes réservées à la Direction sont retirées
avant le tri, l'affichage et l'export (apps/tables/columns.py) ; la page et l'export lisent les
mêmes lignes (apps/tables/listings.py).
"""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy, refuse_head

from . import columns, exporting, listings, stats

office = access_policy("office")
direction = access_policy("direction")


@office
@require_GET
def index(request):
    """Rubrique « Tableaux » : son premier tableau, « Chantiers » (contracts/routes.md)."""
    return redirect("tables:worksites")


def _page(request, slug: str):
    listing = listings.LISTINGS[slug]
    reading = listings.read(listing, request)
    page = columns.paginate(reading.rows, request.GET.get(columns.PAGE))
    total = None
    if listing.total is not None and reading.rows:
        total = columns.display_rows([listing.total(reading.rows)], reading.columns)[0]
    query = columns.query_without_page(request.GET)
    form = listing.form.shown(reading.filters)
    return render(
        request,
        "tables/table.html",
        {
            "title": listing.table.title,
            "table": listing.table,
            "listing": listing,
            "form": form,
            # Un filtre ou une recherche choisis (G7) : « Effacer les filtres » s'affiche.
            "filtered": any(request.GET.get(name, "").strip() for name in form.fields),
            # R-17 : le nombre de filtres appliqués, sur « Filtrer » au téléphone.
            "active": sum(
                1
                for name, field in form.fields.items()
                if reading.filters.get(name) not in (None, "", False)
                and reading.filters.get(name) != field.initial
            ),
            "ordering": reading.ordering,
            "heads": columns.heads(reading.columns, reading.ordering, request.GET),
            "rows": columns.display_rows(page.object_list, reading.columns),
            "total": total,
            # Réserves des colonnes montrées, sous le tableau (lot L5, décision 20).
            "notes": [column.note for column in reading.columns if column.note],
            "page": page,
            "count": listing.count_text(page.paginator.count),
            "empty": ""
            if page.paginator.count
            else listing.empty_text(request.user, timezone.localdate()),
            "query": query,
            "export_query": f"?{query}" if query else "",
        },
    )


@office
@require_GET
def worksites(request):
    """Tableau « Chantiers » (US1)."""
    return _page(request, "chantiers")


@office
@require_GET
def no_order(request):
    """Tableau « Sans bon reçu » (US2)."""
    return _page(request, "sans-bon")


@office
@require_GET
def hours(request):
    """Tableau « Heures par mois » (US3)."""
    return _page(request, "heures")


@office
@require_GET
def to_invoice(request):
    """Tableau « À facturer » (US4)."""
    return _page(request, "a-facturer")


@office
@require_GET
def maintenance(request):
    """Tableau « Entretiens à venir » (US4)."""
    return _page(request, "entretiens")


@direction
@require_GET
def statistics(request):
    """Onglet « Statistiques », Direction seulement (US5, D-340)."""
    today = timezone.localdate()
    chosen = stats.period(request.GET.get("periode", ""), today)
    context = stats.page(request.user, chosen, today, timezone.now())
    return render(request, "tables/stats.html", {"title": "Statistiques", **context})


@office
@refuse_head
@require_GET
def export(request, table: str, extension: str):
    """Export d'un tableau (FR-011, D-348) : les lignes de la page, toutes les pages."""
    listing = listings.LISTINGS.get(table)
    if listing is None or extension not in exporting.FORMATS:
        raise Http404
    reading = listings.read(listing, request)
    if len(reading.rows) > exporting.LIMIT:
        messages.error(request, exporting.TOO_MANY)
        query = columns.query_without_page(request.GET)
        url = reverse(listing.view)
        return redirect(f"{url}?{query}" if query else url)
    data = exporting.content(listing, reading, extension)
    exporting.journal(listing, reading, extension, request.user)
    name = exporting.filename(listing, extension, timezone.localdate(), reading.filters)
    return exporting.download(data, extension, name)
