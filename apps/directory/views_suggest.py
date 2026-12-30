"""Fragments HTMX : propositions pendant la frappe et sélecteurs (US2-2, FR-024, research.md R4).

Réservés au Bureau et à la Direction, comme tout le répertoire (FR-005). Seuls les types
et préfixes connus sont acceptés : tout autre est refusé (404).
"""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy

from . import addresses, normalize, pickers, search
from .models import Building, Location, LocationKind, Person, Requester
from .services import current_occupancy

MAX_SUGGESTIONS = 8
_int = pickers.parse_id


def _requester_prefix(request) -> str:
    prefix = request.GET.get("prefixe", "")
    if prefix not in pickers.REQUESTER_PREFIXES:
        raise Http404
    return prefix


def _person_prefix(request) -> str:
    """Contact sur place (le premier sans préfixe, comme avant) ou concierge (D-617, D-872)."""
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
        street, number = params.get("street", ""), params.get("number", "")
        typed = f"{street} {number}"
        found = search.buildings(street, number=number, postal_code=params.get("postal_code", ""))
        items = [
            search.Suggestion(
                b.pk, str(b), f"Régie : {b.managing_agency}" if b.managing_agency else ""
            )
            for b in found[:MAX_SUGGESTIONS]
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
        return _suggestions(request, "location", pickers.place_suggestions(found))
    if kind == "personnes":
        prefix = _person_prefix(request)
        location = (
            Location.objects.filter(pk=_int(params.get("location_id"))).first()
            if prefix in pickers.CONTACT_PREFIXES
            else None
        )
        typed = params.get(f"{prefix}_name", "")
        found = search.persons(typed, location=location)[:MAX_SUGGESTIONS]
        return _suggestions(request, prefix, pickers.person_suggestions(found, location=location))
    raise Http404


def _if_typed(typed: str, message: str) -> str:
    """Message « élément inconnu » seulement une fois assez de lettres tapées."""
    return message if search.enough(normalize.tokens(typed)) else ""


def _pickers(request, *items):
    return render(request, "directory/pickers/fragment.html", {"pickers": items})


def _shows_proposals(request) -> bool:
    """La page montre « Son adresse » et la régie de l'immeuble, et le demande (R56-1, R09-7)."""
    return request.GET.get("adresse") == "1"


def _from_requester(request, requester) -> list:
    """Demandeur choisi ou « Changer » : son adresse (D-731), sauf si l'immeuble qui reste choisi
    est le sien ; sans demandeur, la régie de cet immeuble (D-740)."""
    if not _shows_proposals(request):
        return []
    pk = _int(request.GET.get("building_id"))
    buildings = Building.objects.select_related("managing_agency")
    building = buildings.filter(pk=pk).first() if pk else None
    place = building.normalized_key if building else ""
    return [
        addresses.own_address(requester, place=place, oob=True),
        pickers.building_agency(building, requester=requester, oob=True),
    ]


def _from_building(request, building, *, filled) -> list:
    """Immeuble choisi : sa régie, tant que « Demandeur » est vide ; « Changer » : l'adresse du
    client est proposée de nouveau (``filled`` : non, elle vient de remplir les champs)."""
    if not _shows_proposals(request):
        return []
    client = _int(request.GET.get("requester_id"))
    owner = None
    if client and not (building or filled):
        owner = Requester.objects.filter(pk=client).first()
    known = client or request.GET.get("requester_name", "").strip()
    return [
        addresses.own_address(owner, oob=True),
        pickers.building_agency(building, requester=known, oob=True),
    ]


def _place(params, building):
    """Le lieu suit l'immeuble, mais ce que la page en sait reste écrit (constat R04-4, D-740) :
    l'étage et le logement tapés ou lus sur le bon, ou ceux du lieu choisi dans l'immeuble d'avant.
    Un lieu connu qui leur correspond est proposé, jamais imposé."""
    before = Location.objects.named().filter(pk=_int(params.get("location_id"))).first()
    if before:
        kind, floor, designation = before.kind, before.floor, before.designation
    else:
        kind, floor, designation = (
            params.get(name, "") for name in ("location_kind", "floor", "designation")
        )
    values = {
        "kind": kind if kind in LocationKind.values else "",
        "floor": floor,
        "designation": designation,
    }
    picker = pickers.location_picker(building=building, values=values, oob=True)
    if building:
        matching = search.locations(building, floor=floor, designation=designation)
        found = pickers.place_suggestions(matching[: pickers.OPTIONS_SHOWN])
        picker.options = found or picker.options
    return picker


def _concierge(params, building):
    """Le concierge suit l'immeuble : le sien est choisi. S'il n'en a pas, la personne choisie ou
    écrite à la main reste. Le nom écrit, ou lu sur le bon, est donné au sélecteur dans tous les
    cas : à lui de dire qu'un autre concierge est nommé (constats R04-4 et R01-13)."""
    selected = building.concierge if building else None
    if selected is None:
        chosen = Person.objects.filter(pk=_int(params.get("concierge_id"))).first()
        before = Building.objects.filter(pk=_int(params.get("building_id")), concierge=chosen)
        if chosen and not before.exists():
            selected = chosen
    values = {name: params.get(f"concierge_{name}", "") for name in ("name", "phone")}
    return pickers.person_picker("concierge", selected=selected, values=values, oob=True)


@access_policy("office")
@require_GET
def choose(request, kind):
    pk = _int(request.GET.get("id"))
    if kind == "demandeurs":
        prefix = _requester_prefix(request)
        selected = Requester.objects.filter(pk=pk).first() if pk else None
        result = [pickers.requester_picker(prefix, selected=selected)]
        if prefix == "requester":
            result += _from_requester(request, selected)
        return _pickers(request, *result)
    if kind == "immeubles":
        values = {}
        if pk:
            buildings = Building.objects.select_related("managing_agency", "concierge")
            selected = buildings.filter(pk=pk).first()
        else:  # l'adresse du client, « Choisir » ; sans client, les champs vides
            selected, values = addresses.home(_int(request.GET.get("demandeur")))
        # Le lieu et le concierge dépendent de l'immeuble : leurs sélecteurs sont remplacés en
        # même temps (hors bande ; spéc. 023, FR-025), avec ce qui y est déjà écrit.
        return _pickers(
            request,
            pickers.building_picker(selected=selected, values=values),
            _place(request.GET, selected),
            _concierge(request.GET, selected),
            *_from_building(request, selected, filled=bool(values)),
        )
    if kind == "lieux":
        selected = Location.objects.select_related("building").filter(pk=pk).first() if pk else None
        building = (
            selected.building
            if selected
            else Building.objects.filter(pk=_int(request.GET.get("building_id"))).first()
        )
        result = [pickers.location_picker(building=building, selected=selected)]
        # Logement choisi : son occupant actuel est proposé comme contact (US2-2), jamais à la
        # place d'un contact déjà écrit ou lu sur le bon (constat R04-4).
        occupancy = current_occupancy(selected) if selected and selected.is_logement else None
        written = any(request.GET.get(f"contact_{name}", "").strip() for name in ("name", "phone"))
        if occupancy and not written:
            result.append(pickers.contact_picker(selected=occupancy.person, oob=True))
        return _pickers(request, *result)
    if kind == "personnes":
        prefix = _person_prefix(request)
        selected = Person.objects.filter(pk=pk).first() if pk else None
        return _pickers(request, pickers.person_picker(prefix, selected=selected))
    raise Http404


@access_policy("office")
@require_GET
def replace_concierge(request):
    """« Remplacer » (constat R01-13, D-754) : la personne écrite à côté du concierge de l'immeuble
    prend sa place dans le formulaire. Rien n'est enregistré ici."""
    values = {name: request.GET.get(f"concierge_{name}", "")[:200] for name in ("name", "phone")}
    return _pickers(request, pickers.person_picker("concierge", values=values))
