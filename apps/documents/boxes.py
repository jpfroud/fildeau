"""Documents de la rubrique montrés sur les fiches des autres apps (lot F8 ; contracts/routes.md
« Registres », R3, R4, D-289).

Les apps du dessous ne connaissent pas la rubrique (tests/test_boundaries.py) : elle s'inscrit
au démarrage dans leurs registres (``DocumentsConfig.ready``). Chaque bloc ne montre que ce
que la personne peut ouvrir (``documents_visible_to``), comme la liste et la fiche.
"""

from datetime import date

from django.db.models import Exists, OuterRef, Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.safestring import SafeString

from apps.directory.models import Location
from apps.interventions.extensions import MORE_ROWS, Box, Tile
from apps.interventions.library import OfficeLibrary
from apps.worksites.boxes import Paper

from . import catalog, targets
from .access import documents_visible_to

# Fiches du répertoire : les plus récents d'abord ; au-delà, la rubrique.
SHOWN_ON_PLACES = 20
ADD_LABEL = "Ajouter un document"
# Sur un chantier, ranger avec l'immeuble (R-4, D-538) : un autre nom que l'ajout au chantier.
BUILDING_ADD_LABEL = "Ajouter à l'immeuble"
# Sur la ligne d'un document de l'immeuble, parmi ceux du chantier (R52-4).
BUILDING = "Immeuble"
# Bloc « Documents récents » du tableau de bord (s1-13) : trois rangées.
RECENT_SHOWN = 3


def _rows(documents) -> list[catalog.Row]:
    """Rangées de la rubrique (``documents/_row.html``) pour ces documents de la rubrique."""
    return [
        catalog.Row(
            source=catalog.DOC,
            id=document.pk,
            title=document.title,
            nature=document.nature,
            at=document.uploaded_at,
            url=reverse("documents:detail", args=[document.pk]),
            target_label=targets.label(document.target),
            author=document.uploaded_by.display_name,
            team_visible=document.team_visible,
            has_prices=document.has_prices,
        )
        for document in documents
    ]


def _box(request, found, *, title: str, empty: str, add_query: str) -> SafeString:
    """Bloc de rangées de la rubrique (``documents/_box.html``) : les plus récents d'abord."""
    found = found.select_related(
        "building", "location__building", "intervention", "uploaded_by"
    ).order_by("-uploaded_at", "-pk")
    total = found.count()
    office = request.user.allows("office")
    context = {
        "title": title,
        "empty": empty,
        "rows": _rows(found[:SHOWN_ON_PLACES]),
        "total": total,
        "shown": min(total, SHOWN_ON_PLACES),
        "office": office,
        "add_url": f"{reverse('documents:add')}?{add_query}" if office else "",
        "add_label": ADD_LABEL,
    }
    return render_to_string("documents/_box.html", context, request=request)


def place_documents(request, *, building=None, location=None) -> SafeString:
    """Bloc « Documents » de la fiche d'un immeuble ou d'un lieu (``directory.history``) :
    les documents qui leur sont rattachés et « Ajouter un document » prérempli (FR-005)."""
    visible = documents_visible_to(request.user)
    if location is not None:
        found, query = visible.filter(location=location), f"lieu={location.pk}"
    elif building is not None:
        found, query = visible.filter(building=building), f"immeuble={building.pk}"
    else:
        return SafeString("")
    return _box(
        request, found, title="Documents", empty="Aucun document rangé ici.", add_query=query
    )


def building_papers(user, worksite) -> list[Paper]:
    """Documents de l'immeuble d'un chantier que cette personne peut ouvrir, et eux seuls
    (``documents_visible_to``) : dans « Plans » et « Documents » du chantier, comptés avec les
    siens (``worksites.boxes.papers`` ; R52-4, D-289). Une lecture ; « ‹ » de leur fiche ramène au
    chantier."""
    found = documents_visible_to(user).filter(building_id=worksite.building_id)
    return [
        Paper(
            pk=document.pk,
            title=document.title,
            original_name=document.original_name,
            look=str(document.nature),
            url=f"{reverse('documents:detail', args=[document.pk])}?chantier={worksite.number}",
            at=document.uploaded_at,
            origin=BUILDING,
            author=document.uploaded_by.display_name,
            has_prices=document.has_prices,
            team_visible=document.team_visible,
        )
        for document in found.select_related("uploaded_by").order_by("-uploaded_at", "-pk")
    ]


def building_add(request, worksite) -> SafeString:
    """« Ajouter à l'immeuble » sous les plans et documents d'un chantier (``worksites.boxes``), au
    bureau : à côté de « Ajouter au chantier » (R-4, D-538) ; l'ajout ne propose que lui (D-289)."""
    if not request.user.allows("office"):
        return SafeString("")
    context = {
        "add_url": f"{reverse('documents:add')}?chantier={worksite.number}",
        "add_label": BUILDING_ADD_LABEL,
    }
    return render_to_string("documents/_building_add.html", context, request=request)


def intervention_tiles(request, intervention, *, for_field: bool = False) -> list[Tile]:
    """Documents de l'intervention, de son lieu et de son immeuble que la personne peut ouvrir
    (``interventions.extensions.file_tiles``) ; au bureau, avec « Ajouter un document »."""
    # Une lecture, que l'intervention vienne avec son lieu ou non (le lieu est obligatoire).
    same_building = Exists(
        Location.objects.filter(pk=intervention.location_id, building_id=OuterRef("building_id"))
    )
    found = (
        documents_visible_to(request.user)
        .filter(
            Q(intervention=intervention)
            | Q(location_id=intervention.location_id)
            | (Q(building__isnull=False) & same_building)
        )
        .order_by("-uploaded_at", "-pk")
    )
    opened_from = f"?intervention={intervention.number}"
    tiles = [
        Tile(
            title=document.title,
            nature=catalog.LABELS[document.nature],
            # « ‹ » de la fiche du document ramène à cette intervention (R52-5).
            url=f"{reverse('documents:detail', args=[document.pk])}{opened_from}",
            icon=catalog.ICONS[document.nature],
        )
        for document in found
    ]
    if not for_field and request.user.allows("office"):
        add_url = f"{reverse('documents:add')}?intervention={intervention.number}"
        tiles.append(Tile(ADD_LABEL, "", add_url, "i-plus", is_action=True))
    return tiles


class Library:
    """Tuile et bloc « Documents récents » du tableau de bord (``interventions.library``) :
    deux lectures, le nombre de la vue « Documents » des sept derniers jours (celle où mène la
    tuile) et ses trois dernières rangées, avec le chantier ou la rue, sans rattachement ni auteur
    (N-F4 : l'heure d'ajout ne disait pas d'où venait le document)."""

    def office(self, user, today: date) -> OfficeLibrary:
        week = catalog.Filters(view=catalog.VIEW_DOCUMENTS, period="7j")
        # Deux rangées de plus pour un écran assez haut (décision 30), marquées par le gabarit.
        documents = catalog.Filters(view=catalog.VIEW_DOCUMENTS)
        rows = catalog.latest(user, documents, RECENT_SHOWN + MORE_ROWS)
        box = Box(
            "documents/_recent_box.html",
            {
                "lines": [{"row": row} for row in rows],
                "list_url": reverse("documents:list"),
                "shown": RECENT_SHOWN,
            },
        )
        return OfficeLibrary(
            recent=catalog.count(user, week),
            recent_url=f"{reverse('documents:list')}{week.query()}",
            recent_box=box,
        )


LIBRARY = Library()
