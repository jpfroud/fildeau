"""Fragments HTMX : propositions pendant la frappe et sélecteurs (US2-2, FR-024, research.md R4).

Réservés au Bureau et à la Direction, comme tout le répertoire (FR-005). Seuls les types
et préfixes connus sont acceptés : tout autre est refusé (404).
"""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy

from . import addresses, normalize, pickers, search
from .models import Building, Location, Person, Requester
from .services import current_occupancy

MAX_SUGGESTIONS = 8
_int = pickers.parse_id


def _requester_prefix(request) -> str:
    prefix = request.GET.get("prefixe", "")
    if prefix not in pickers.REQUESTER_PREFIXES:
        raise Http404
    return prefix


def _person_prefix(request) -> str:
    """Contact sur place (sans préfixe, comme avant) ou concierge de l'immeuble (D-617)."""
    prefix = request.GET.get("prefixe", "contact")
    if prefix not in pickers.PERSON_PREFIXES:
        raise Http404
    return prefix


def _suggestions(request, prefix, items, *, empty=""):
    context = {
        "prefix": prefix,
        "choose_url": pickers.choose_url(prefix),
        "items": items,
        "empty": empty,
    }
    return render(request, "directory/pickers/suggestions.html", context)


@access_policy("office")
@require_GET
def suggest(request, kind):
    params = request.GET
    if kind == "demandeurs":
        prefix = _requester_prefix(request)
        typed = params.get(f"{prefix}_name", "")
        found = search.requesters(typed)[:MAX_SUGGESTIONS]
        items = [search.Suggestion(r.pk, r.name, r.get_kind_display()) for r in found]
        unknown = "Aucun demandeur connu à ce nom : il sera ajouté au répertoire."
        return _suggestions(request, prefix, items, empty=_if_typed(typed, unknown))
    if kind == "immeubles":
        typed = f"{params.get('street', '')} {params.get('number', '')}"
        items = [
            search.Suggestion(
                b.pk, str(b), f"Régie : {b.managing_agency}" if b.managing_agency else ""
            )
            for b in search.buildings(typed)[:MAX_SUGGESTIONS]
        ]
        unknown = "Adresse inconnue : l'immeuble sera ajouté au répertoire."
        return _suggestions(request, "building", items, empty=_if_typed(typed, unknown))
    if kind == "lieux":
        building = Building.objects.filter(pk=_int(params.get("building_id"))).first()
        found = (
            search.locations(
                building, floor=params.get("floor", ""), designation=params.get("designation", "")
            )[:MAX_SUGGESTIONS]
            if building
            else []
        )
        items = [search.Suggestion(location.pk, location.place) for location in found]
        return _suggestions(request, "location", items)
    if kind == "personnes":
        prefix = _person_prefix(request)
        location = (
            Location.objects.filter(pk=_int(params.get("location_id"))).first()
            if prefix == "contact"
            else None
        )
        typed = params.get(f"{prefix}_name", "")
        found = list(search.persons(typed, location=location)[:MAX_SUGGESTIONS])
        places = search.current_places(found)
        items = [
            search.Suggestion(p.pk, p.name, places[p.pk].place if p.pk in places else "")
            for p in found
        ]
        return _suggestions(request, prefix, items)
    raise Http404


def _if_typed(typed: str, message: str) -> str:
    """Message « élément inconnu » seulement une fois assez de lettres tapées."""
    return message if search.enough(normalize.tokens(typed)) else ""


def _pickers(request, *items):
    return render(request, "directory/pickers/fragment.html", {"pickers": items})


def _own_address(request, requester, building_pk=None) -> list:
    """« Son adresse » (R56-1, D-731), seulement pour la page qui la montre et le demande ; rien si
    l'immeuble qui reste choisi est le sien."""
    if request.GET.get("adresse") != "1":
        return []
    building = Building.objects.filter(pk=building_pk).first() if building_pk else None
    place = building.normalized_key if building else ""
    return [addresses.own_address(requester, place=place, oob=True)]


@access_policy("office")
@require_GET
def choose(request, kind):
    pk = _int(request.GET.get("id"))
    if kind == "demandeurs":
        prefix = _requester_prefix(request)
        selected = Requester.objects.filter(pk=pk).first() if pk else None
        result = [pickers.requester_picker(prefix, selected=selected)]
        if prefix == "requester":
            result += _own_address(request, selected, _int(request.GET.get("building_id")))
        return _pickers(request, *result)
    if kind == "immeubles":
        values = {}
        if pk:
            buildings = Building.objects.select_related("managing_agency", "concierge")
            selected = buildings.filter(pk=pk).first()
        else:  # l'adresse du client, « Choisir » ; sans client, les champs vides
            selected, values = addresses.home(_int(request.GET.get("demandeur")))
        # « Changer » : l'adresse du client est proposée de nouveau.
        client = None if selected or values else _int(request.GET.get("requester_id"))
        owner = Requester.objects.filter(pk=client).first() if client else None
        # Le lieu et le concierge dépendent de l'immeuble : leurs sélecteurs sont remplacés en
        # même temps (hors bande ; spéc. 023, FR-025).
        return _pickers(
            request,
            pickers.building_picker(selected=selected, values=values),
            pickers.location_picker(building=selected, oob=True),
            pickers.person_picker(
                "concierge", selected=selected.concierge if selected else None, oob=True
            ),
            *_own_address(request, owner),
        )
    if kind == "lieux":
        selected = Location.objects.select_related("building").filter(pk=pk).first() if pk else None
        building = (
            selected.building
            if selected
            else Building.objects.filter(pk=_int(request.GET.get("building_id"))).first()
        )
        result = [pickers.location_picker(building=building, selected=selected)]
        # Logement choisi : son occupant actuel est proposé comme contact (US2-2).
        occupancy = current_occupancy(selected) if selected and selected.is_logement else None
        if occupancy:
            result.append(pickers.contact_picker(selected=occupancy.person, oob=True))
        return _pickers(request, *result)
    if kind == "personnes":
        prefix = _person_prefix(request)
        selected = Person.objects.filter(pk=pk).first() if pk else None
        return _pickers(request, pickers.person_picker(prefix, selected=selected))
    raise Http404
