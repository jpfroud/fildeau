"""Pages de la rubrique « Documents » (lot F8, spec 016 ; contracts/routes.md).

Droits d'abord, à chaque requête : une personne qui ne peut pas ouvrir un document reçoit 404
(D-280) ; un rôle sans accès à la page reçoit 403.
"""

import re

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_safe

from apps.core import back, office_files, ranges, spreadsheet, uploads, video
from apps.core.policies import access_policy
from apps.core.seen import locked
from apps.core.templatetags.french import count_text
from apps.directory.models import Building, Location
from apps.interventions.access import interventions_visible_to
from apps.interventions.converters import NumberConverter
from apps.interventions.models import Intervention
from apps.worksites.access import worksites_visible_to
from apps.worksites.converters import WorksiteNumberConverter
from apps.worksites.files import CANCELLED

from . import catalog, services, sheets, targets
from .access import documents_visible_to
from .forms import AddForm, EditForm
from .models import Document

office = access_policy("office")
everyone = access_policy("authenticated")
files_policy = access_policy("office_or_field")
BACK_LABEL = "Retour aux documents"

# Message du service → champ du formulaire qui le montre ; les autres vont aux fichiers (ajout)
# ou en tête du formulaire (modification).
_FIELD_OF = {
    services.LABEL_FOR_ONE: "libelle",
    services.LABEL_TOO_LONG: "libelle",
    office_files.VIDEO_NOT_PLAN: "plan",
    office_files.SPREADSHEET_NOT_PLAN: "plan",
    office_files.SPREADSHEET_OFFICE_ONLY: "visibilite",
    services.PRICES_STAY_IN_OFFICE: "prix",
    services.TARGET_GONE: "rattachement",
    CANCELLED: "recherche",
}


class _Origin:
    """Page d'où vient l'ajout : objet de la fiche, ses parents proposés, retour."""

    def __init__(self, *, places=(), back_url="", back_label="", worksite_add_url=""):
        self.places = list(places)
        # Depuis un chantier (R-4, D-538) : l'ajout au chantier lui-même, sur sa fiche.
        self.worksite_add_url = worksite_add_url
        self.back_url = back_url or reverse("documents:list")
        self.back_label = back_label or "Documents"


def _digits(value) -> bool:
    """Des chiffres de 0 à 9 seulement : ``str.isdigit`` admet aussi « ² », qu'``int`` refuse."""
    return bool(value) and value.isascii() and value.isdigit()


def _id(value: str) -> int:
    """Identifiant tapé dans l'adresse ; 0 (introuvable) s'il n'en a pas la forme."""
    return int(value) if _digits(value) and len(value) <= 18 else 0


def _origin(request) -> _Origin:
    """Rattachement prérempli par l'adresse (``intervention=<numéro>``, ``immeuble=<id>``,
    ``lieu=<id>`` ou ``chantier=<numéro>``) ; objet introuvable : 404."""
    params = request.GET
    if number := params.get("intervention"):
        found = get_object_or_404(
            Intervention.objects.select_related("location__building"), number=number
        )
        return _Origin(
            places=targets.with_parents(found),
            back_url=targets.url(found),
            back_label=f"Intervention {found.number}",
        )
    if value := params.get("immeuble"):
        found = get_object_or_404(Building, pk=_id(value))
        return _Origin(places=[found], back_url=targets.url(found), back_label=str(found))
    if value := params.get("lieu"):
        found = get_object_or_404(Location.objects.select_related("building"), pk=_id(value))
        return _Origin(
            places=targets.with_parents(found),
            back_url=targets.url(found),
            back_label=str(found),
        )
    if number := params.get("chantier"):
        # Un chantier ne propose que son immeuble : ses plans et documents restent dans le
        # chantier (D-289).
        site = get_object_or_404(
            worksites_visible_to(request.user).select_related("building"), number=number
        )
        return _Origin(
            places=[site.building],
            # Retour à l'onglet où le bloc de l'immeuble montre le document rangé.
            back_url=reverse("worksites:detail", args=[site.number]) + "?onglet=documents",
            back_label=f"Chantier {site.number} · {site.name}",
            worksite_add_url=reverse("worksites:document_add", args=[site.number]),
        )
    return _Origin()


def _sent(data):
    """D-071 : une page ouverte avant D-692 envoie « Intervention (n°) » et son numéro ; ils se
    lisent comme le texte tapé d'aujourd'hui, et rien n'est refusé."""
    if data.get("rattachement") != targets.OLD_NUMBER:
        return data
    data = data.copy()
    data["rattachement"], data["recherche"] = targets.SEARCH, data.get("numero", "")
    return data


def _form_page(request, form, origin: _Origin, document=None):
    context = {
        "form": form,
        "origin": origin,
        "document": document,
        "max_total": video.MAX_TOTAL_SIZE,
        "max_video": video.VIDEO_MAX_SIZE,
        "max_file": office_files.DOCUMENT_MAX_SIZE,
        # Les phrases du serveur, dites par la page dès le choix du fichier (constat R52-3).
        "too_large": {
            "total": video.TOO_LARGE,
            "video": video.TOO_LARGE_VIDEO,
            "file": uploads.TOO_LARGE_FILE.format(
                name="{name}", limit=f"{office_files.DOCUMENT_MAX_SIZE // uploads.MEGABYTE} Mo"
            ),
        },
        "old_excel": spreadsheet.OLD_EXCEL,
    }
    return render(request, "documents/form.html", context)


@office
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def add(request):
    """Ajouter 1 à 10 fichiers (FR-004, D-285). Hors de la transaction de la requête : le
    service ouvre la sienne pour les lignes et le journal, et efface les fichiers écrits si
    elle échoue (comme les photos du terrain, D-065)."""
    origin = _origin(request)
    if request.method != "POST":
        return _form_page(request, AddForm(user=request.user, places=origin.places), origin)
    form = AddForm(_sent(request.POST), request.FILES, user=request.user, places=origin.places)
    if not form.is_valid():
        return _form_page(request, form, origin)
    data = form.cleaned_data
    try:
        added = services.add(
            data["fichiers"],
            target=data["target"],
            actor=request.user,
            label=data["libelle"],
            is_plan=data["plan"],
            team_visible=form.team_visible,
            has_prices=data["prix"],
        )
    except ValidationError as error:
        for message in error.messages:
            form.add_error(_FIELD_OF.get(message, "fichiers"), message)
        return _form_page(request, form, origin)
    count = len(added)
    messages.success(request, f"{count} documents ajoutés." if count > 1 else "Document ajouté.")
    return redirect(origin.back_url)


def _page_number(value) -> int:
    return int(value) if _digits(value) and len(value) <= 6 else 1


@everyone
@require_GET
@back.remembered(BACK_LABEL)
def documents(request):
    """La rubrique (FR-009 à FR-011) : documents rangés ou tous les fichiers, filtres et pages
    dans l'adresse ; chaque personne n'y trouve que ce qu'elle peut ouvrir (R3)."""
    filters = catalog.Filters.from_query(request.GET)
    found = catalog.page(request.user, filters, _page_number(request.GET.get("page")))
    views = [
        {
            "label": label,
            "selected": key == filters.view,
            "url": filters.query(
                vue="" if key == catalog.VIEW_DOCUMENTS else key,
                nature=filters.nature if key == catalog.VIEW_ALL or filters.nature != "bon" else "",
            ),
        }
        for key, label in catalog.VIEWS.items()
    ]
    natures = [
        (key, label)
        for key, label in catalog.NATURES.items()
        if key != "bon" or filters.view == catalog.VIEW_ALL
    ]
    word = "fichier" if filters.view == catalog.VIEW_ALL else "document"
    context = {
        "filters": filters,
        "page": found,
        "office": request.user.allows("office"),
        "views": views,
        "natures": natures,
        "targets": list(catalog.TARGETS.items()),
        "periods": [(key, label) for key, (label, _) in catalog.PERIODS.items()],
        "count_label": f"{count_text(found.total)} {word}{'s' if found.total > 1 else ''}",
        "clear_url": filters.query(nature="", rattachement="", periode="", q=""),
        "clear_search_url": filters.query(q=""),
        # Filtres sans « ? » ni page, pour le gabarit commun des pages (D-606).
        "page_query": filters.query().removeprefix("?"),
    }
    return render(request, "documents/list.html", context)


def _readable(user):
    """Les documents que cette personne peut ouvrir, avec ce que leurs pages en lisent."""
    return documents_visible_to(user).select_related(
        "building", "location__building", "intervention", "uploaded_by"
    )


def _visible(user, pk):
    """Le document, s'il est vivant et que cette personne peut l'ouvrir ; 404 sinon (D-280)."""
    return get_object_or_404(_readable(user), pk=pk)


def _number(request, name: str, converter) -> str:
    """Numéro donné par l'adresse de la page ; vide s'il n'en a pas la forme."""
    value = request.GET.get(name, "")
    return value if re.fullmatch(converter.regex, value) else ""


def _came_from(request) -> tuple[str, str]:
    """« ‹ » de la fiche. L'intervention ou le chantier que nomme l'adresse, si cette personne
    l'ouvre : le document était sur sa fiche. Sinon la page d'où l'on vient, telle qu'on l'a
    laissée (la liste avec ses filtres, la recherche, l'immeuble, l'accueil)."""
    user = request.user
    number = _number(request, "intervention", NumberConverter)
    if number and interventions_visible_to(user).filter(number=number).exists():
        page = "interventions:detail" if user.allows("office") else "field:detail"
        return reverse(page, args=[number]), f"Retour à l'intervention {number}"
    number = _number(request, "chantier", WorksiteNumberConverter)
    if number and worksites_visible_to(user).filter(number=number).exists():
        place = reverse("worksites:detail", args=[number]) + "?onglet=documents"
        return place, f"Retour au chantier {number}"
    return back.back_to(request, reverse("documents:list"), BACK_LABEL)


def _sheet(request, source: str, pk: int):
    """Fiche d'un fichier en cartes C2 (s1-08) : nature, rattachement, ajout, fichier, aperçu ;
    gestes du bureau. Le fichier que cette personne trouve dans la liste ; 404 sinon (D-280)."""
    row = catalog.one(request.user, source, pk)
    if row is None:
        raise Http404
    office = request.user.allows("office")
    back_url, back_label = _came_from(request)
    context = {
        "file": row,
        "links": sheets.links(row, office=office),
        "office": office,
        "back_url": back_url,
        "back_label": back_label,
    }
    return render(request, "documents/detail.html", context)


@everyone
@require_GET
def detail(request, pk):
    """Document de la rubrique."""
    return _sheet(request, catalog.DOC, pk)


# Les trois autres sortes de la liste (R52-5, D-696) : la même fiche, avec les droits de
# l'intervention ou du chantier qui garde le fichier.


@everyone
@require_GET
def attachment(request, pk):
    """Pièce jointe d'une intervention."""
    return _sheet(request, catalog.ATT, pk)


@everyone
@require_GET
def worksite_document(request, pk):
    """Plan ou document d'un chantier."""
    return _sheet(request, catalog.WSDOC, pk)


@everyone
@require_GET
def worksite_photo(request, pk):
    """Photo d'un chantier."""
    return _sheet(request, catalog.WSPHOTO, pk)


@files_policy
@require_safe
def file(request, pk):
    """Le fichier, servi par plages (R5) ; mêmes droits et même 404 que la fiche. Un tableur
    est toujours téléchargé, jamais affiché par le navigateur (D-489)."""
    document = _visible(request.user, pk)
    return ranges.response(
        request,
        document.file,
        content_type=document.content_type,
        filename=document.original_name,
        download=request.GET.get("telecharger") == "1" or document.is_spreadsheet,
    )


@office
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    """Modifier, déplacer ou changer la visibilité d'un document (FR-008). De deux personnes à la
    fois, la seconde est avertie : un document remis au bureau n'est pas remontré (D-661)."""
    document = locked(request, _readable(request.user), pk=pk)
    origin = _Origin(
        back_url=reverse("documents:detail", args=[document.pk]), back_label=document.title
    )
    if request.method != "POST":
        form = EditForm(user=request.user, document=document)
        return _form_page(request, form, origin, document)
    form = EditForm(_sent(request.POST), user=request.user, document=document)
    if form.is_valid() and not form.has_changed():
        messages.info(request, "Aucune modification.")
        return redirect("documents:detail", pk=document.pk)
    if form.is_valid():
        data = form.cleaned_data
        try:
            services.update(
                document,
                actor=request.user,
                target=data["target"],
                label=data["libelle"],
                is_plan=data.get("plan", False),
                team_visible=form.team_visible,
                has_prices=data["prix"],
            )
        except ValidationError as error:
            if services.ALREADY_REMOVED in error.messages:
                messages.info(request, services.ALREADY_REMOVED)
                return redirect("documents:list")
            for message in error.messages:
                form.add_error(_FIELD_OF.get(message), message)
        else:
            messages.success(request, "Document modifié.")
            return redirect("documents:detail", pk=document.pk)
    return _form_page(request, form, origin, document)


@office
@require_http_methods(["GET", "POST"])
def remove(request, pk):
    """Retirer un document (FR-008) : confirmation, puis retrait ; un document retiré
    entre-temps (deux retraits en même temps) reçoit un message, rien d'autre."""
    if request.method != "POST":
        document = _visible(request.user, pk)
        return render(request, "documents/remove.html", {"document": document})
    document = get_object_or_404(Document, pk=pk)
    try:
        services.remove(document, actor=request.user)
    except ValidationError:
        messages.info(request, services.ALREADY_REMOVED)
    else:
        messages.success(request, "Document retiré.")
    return redirect("documents:list")
