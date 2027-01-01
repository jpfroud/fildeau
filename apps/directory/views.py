"""Répertoire : recherche, fiches et corrections (FR-023, FR-029, FR-053).

Réservé au Bureau et à la Direction (FR-005). Chaque correction est journalisée ; les
coordonnées le sont sans leurs valeurs (D-027).
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models.functions import Substr
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import Company
from apps.core import back
from apps.core.policies import access_policy
from apps.core.seen import locked
from apps.core.templatetags.texts import de

from . import history, normalize, ordering, pickers, removal, search, services
from .closest import closest
from .forms import (
    BuildingForm,
    CompanyForm,
    LocationForm,
    OccupancyForm,
    OccupantForm,
    PersonForm,
    RequesterForm,
    leaving_already,
)
from .models import OFFICES, Building, Location, Occupancy, Person, Requester

office = access_policy("office")

SEARCH_RESULTS = 20
# Sans recherche (V15, R-9, D-533) : les dix premiers de chaque sorte, par ordre alphabétique ;
# « Voir tout » les écrit tous, par pages de cinquante (décision 9 du plan du bureau).
BROWSE_SHOWN = 10
BROWSE_PAGE = 50
BROWSE = {
    "clients": "requesters",
    "immeubles": "buildings",
    "personnes": "persons",
    "entreprises": "companies",
}
# Au-delà de dix pages, une lettre mène à ses noms (R56-13, D-769) ; les noms qui commencent par un
# chiffre vont ensemble.
LETTER_PAGES = 10
DIGITS = "0-9"


def _browsed() -> dict:
    """Chaque sorte du répertoire, dans l'ordre de sa recherche, et la clé dont vient sa lettre :
    celle de la rue, de l'entreprise, ou du nom de famille d'une personne (D-783)."""
    buildings = Building.objects.select_related("managing_agency")
    return {
        "requesters": (Requester.objects.listed(), ordering.family(whole=OFFICES)),
        "buildings": (buildings.listed(), "normalized_key"),
        "persons": (Person.objects.listed(), ordering.family()),
        "companies": (Company.objects.order_by("name_key", "pk"), "name_key"),
    }


def _at_letter(rows, key, asked: str) -> tuple[Paginator, list[str], str]:
    """Pages d'une sorte, et les premières lettres à proposer quand elle dépasse dix pages ; une
    lettre choisie ne garde que ses noms. ``key`` : la clé de tri, sans accents ni majuscules."""
    pages = Paginator(rows, BROWSE_PAGE)
    if pages.num_pages <= LETTER_PAGES:
        return pages, [], ""
    rows = rows.annotate(sign=Substr(key, 1, 1))
    signs = rows.order_by().values_list("sign", flat=True).distinct()
    letters = sorted(
        {DIGITS if sign.isdigit() else sign.upper() for sign in signs if sign.isalnum()}
    )
    letter = asked.upper()
    if letter not in letters:
        return pages, letters, ""
    start = {"sign__in": "0123456789"} if letter == DIGITS else {"sign": letter.lower()}
    return Paginator(rows.filter(**start), BROWSE_PAGE), letters, letter


def _browse(request) -> dict:
    """Le répertoire sans recherche : les premiers de chaque sorte et leur nombre, ou toute une
    sorte (``tout``), page par page, au besoin à une lettre (``lettre``) ; vide, rien de plus (la
    page dit comment il se remplit)."""
    found = _browsed()
    kind = BROWSE.get(request.GET.get("tout", ""))
    page = None
    if kind is not None:
        pages, letters, letter = _at_letter(*found[kind], request.GET.get("lettre", ""))
        page = pages.get_page(_page_number(request.GET.get("page")))
    # Une sorte vide (« ?tout=clients » sans client) montre tout le répertoire : jamais
    # « Le répertoire est vide » quand d'autres sortes ont des fiches.
    if page is not None and page.paginator.count:
        asked = {"tout": request.GET["tout"]}
        context = {
            kind: list(page.object_list),
            f"{kind}_total": page.paginator.count,
            "browse": asked["tout"],
            "browse_page": page,
            "browse_query": urlencode({**asked, "lettre": letter.lower()} if letter else asked),
            "letters": letters,
            "letter": letter,
        }
    else:
        context = {}
        for name, (rows, _) in found.items():
            context[name], context[f"{name}_total"] = search.first(rows, BROWSE_SHOWN)
    if "persons" in context:
        search.with_roles(context["persons"])
    context["found"] = any(context.get(f"{name}_total") for name in found)
    context["browsing"] = True
    return context


def _page_number(value) -> int | None:
    """Numéro de page tapé dans l'adresse : des chiffres ASCII seulement, sinon la première."""
    text = value or ""
    return int(text) if text.isascii() and text.isdigit() and len(text) <= 6 else None


def _saved(form) -> bool:
    """Enregistre la fiche ; faux, avec une phrase, si une autre du même nom de lieu ou de la même
    adresse a été enregistrée entre le contrôle et l'écriture."""
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        form.add_error(None, "Une autre fiche vient de prendre cette adresse : vérifiez-la.")
        return False
    return True


def _edit(request, obj, form_class, *, object_type: str):
    """Correction d'une fiche, verrouillée par la vue : enregistrée et journalisée élément par
    élément ; refusée si elle effaçait la correction de quelqu'un d'autre (D-661)."""
    before = services.snapshot(obj, form_class.Meta.fields)
    form = form_class(request.POST or None, instance=obj)
    if request.method == "POST":
        if form.is_valid() and _saved(form):
            if services.journal_changes(obj, before, actor=request.user, object_type=object_type):
                messages.success(request, "Modifications enregistrées.")
            else:
                messages.info(request, "Aucune modification.")
            return form, True
        # La validation a déjà recopié la saisie dans la fiche : la page montre l'enregistré.
        obj.refresh_from_db()
    return form, False


@office
@require_GET
def index(request):
    query = request.GET.get("q", "").strip()[:100]
    results = None
    if query:
        # Les vingt premiers de chaque type et leur nombre, celui que la recherche globale
        # annonce avant « Voir tout » (lot F8, R5).
        requesters, requesters_total = search.first(search.requesters(query), SEARCH_RESULTS)
        buildings, buildings_total = search.first(search.buildings(query), SEARCH_RESULTS)
        people, people_total = search.first(search.persons(query), SEARCH_RESULTS)
        companies, companies_total = search.first(search.companies(query), SEARCH_RESULTS)
        results = {
            "requesters": requesters,
            "requesters_total": requesters_total,
            "buildings": buildings,
            "buildings_total": buildings_total,
            "persons": search.with_roles(people),
            "persons_total": people_total,
            # Un numéro tapé (R09-8) : chaque ligne montre le sien, tel qu'il est enregistré.
            "by_phone": bool(normalize.phone_parts(query)),
            "companies": companies,
            "companies_total": companies_total,
            # Lot L5 (C-G18) : seuls les groupes trouvés ont leur titre ; les autres tiennent
            # sur une ligne, dans l'ordre de la page.
            "empty": ", ".join(
                name
                for name, total in (
                    ("clients et régies", requesters_total),
                    ("immeubles", buildings_total),
                    ("personnes", people_total),
                    ("entreprises sous-traitantes", companies_total),
                )
                if not total
            ),
            "found": bool(requesters_total or buildings_total or people_total or companies_total),
        }
    context = {"query": query, "results": results or _browse(request)}
    if query and search.enough(normalize.tokens(query)) and not results["found"]:
        context["closest"] = closest(query)
    return render(request, "directory/index.html", context)


@office
@require_GET
@back.remembered("Retour au client ou à la régie")
def requester(request, pk):
    """Fiche en cartes (lot L5, C-G7) : type, coordonnées, puis ses interventions et ses
    chantiers (blocs des apps du dessus, D-490) et ses immeubles ; la correction a sa page."""
    requester = get_object_or_404(Requester, pk=pk)
    context = {
        "requester": requester,
        "buildings": list(requester.managed_buildings.listed()),
        "blocks": history.requester_blocks(request, requester),
        "new_link": history.new_link(requester=requester),
        "removal": removal.Removal(requester),
    }
    return render(request, "directory/requester.html", context)


@office
@require_http_methods(["GET", "POST"])
def requester_update(request, pk):
    requester = locked(request, Requester.objects.all(), pk=pk)
    context = {"requester": requester, "removal": removal.Removal(requester)}
    context["form"], saved = _edit(request, requester, RequesterForm, object_type="requester")
    if saved:
        return redirect("directory:requester", pk=requester.pk)
    return render(request, "directory/requester_form.html", context)


@office
@require_GET
@back.remembered("Retour à l'immeuble")
def building(request, pk):
    building = get_object_or_404(
        Building.objects.select_related("managing_agency", "concierge"), pk=pk
    )
    places = list(search.locations(building))
    # Qui habite où, en une lecture pour toute la page (R09-12).
    occupants = services.current_occupants(places)
    for place in places:
        place.occupancy = occupants.get(place.pk)
    context = {
        "building": building,
        "locations": places,
        "history": history.blocks(request, building=building),
        "new_link": history.new_link(building=building),
        "removal": removal.Removal(building),
    }
    return render(request, "directory/building.html", context)


@office
@require_http_methods(["GET", "POST"])
def building_update(request, pk):
    """Adresse et régie, élément par élément au journal, puis le concierge (D-617) ; refusée
    si elle effaçait la correction de quelqu'un d'autre, concierge compris (D-661)."""
    building = locked(request, Building.objects.select_related("concierge"), pk=pk)
    before = services.snapshot(building, BuildingForm.Meta.fields)
    context = {"building": building, "removal": removal.Removal(building)}
    form = BuildingForm(request.POST or None, instance=building)
    if request.method == "POST":
        if form.is_valid() and _saved(form):
            with transaction.atomic():
                changed = services.journal_changes(
                    building, before, actor=request.user, object_type="building"
                )
                moved = services.set_concierge(building, actor=request.user, **form.concierge())
            if changed or moved:
                messages.success(request, "Modifications enregistrées.")
            else:
                messages.info(request, "Aucune modification.")
            return redirect("directory:building", pk=building.pk)
        # La validation a déjà recopié la saisie dans la fiche : la page montre l'enregistré.
        building.refresh_from_db()
    context |= {"form": form, "concierge": form.concierge_picker()}
    return render(request, "directory/building_form.html", context)


@office
@require_GET
@back.remembered("Retour au lieu")
def location(request, pk):
    location = get_object_or_404(Location.objects.select_related("building"), pk=pk)
    if location.is_unspecified:  # l'adresse seule : sa fiche est celle de l'immeuble (D-737)
        return redirect("directory:building", pk=location.building_id)
    today = timezone.localdate()
    context = {
        "location": location,
        "today": today,
        # Le plus récent d'abord : qui est annoncé, qui habite là ce jour (D-777), les anciens.
        "occupancies": location.occupancies.select_related("person").order_by("-start_date", "-pk"),
        "occupancy": services.current_occupancy(location, today) if location.is_logement else None,
        "history": history.blocks(request, location=location),
        "new_link": history.new_link(location=location),
        "removal": removal.Removal(location),
    }
    return render(request, "directory/location.html", context)


@office
@require_http_methods(["GET", "POST"])
def location_update(request, pk):
    location = locked(request, Location.objects.select_related("building"), pk=pk)
    if location.is_unspecified and request.method == "GET":
        return redirect("directory:building", pk=location.building_id)
    context = {"location": location, "removal": removal.Removal(location)}
    context["form"], saved = _edit(request, location, LocationForm, object_type="location")
    if saved:
        return redirect("directory:location", pk=location.pk)
    return render(request, "directory/location_form.html", context)


@office
@require_http_methods(["GET", "POST"])
def occupant(request, pk):
    """Nouvel occupant d'un logement (D-024) ; un appel ne remplace jamais l'occupant."""
    location = get_object_or_404(Location.objects.select_related("building"), pk=pk)
    if not location.is_logement:
        raise Http404
    # « ?personne= » : la personne déjà choisie, d'une page ouverte avant la mise en ligne.
    initial = {
        "start_date": timezone.localdate(),
        "contact_id": pickers.parse_id(request.GET.get("personne")),
    }
    form = OccupantForm(request.POST or None, location=location, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                person = (
                    data["person"]
                    or services.find_or_create_person(
                        name=data["contact_name"],
                        phone=data["contact_phone"],
                        location=location,
                        actor=request.user,
                    )[0]
                )
                if form.previous:  # sa date d'entrée, corrigée sur la même page (R09-4)
                    services.correct_occupancy(
                        form.previous,
                        start_date=data["previous_start"],
                        end_date=form.previous.end_date,
                        actor=request.user,
                    )
                there = services.current_occupancy(location, data["start_date"])
                if there and there.person_id == person.pk and there.end_date:
                    raise ValidationError(leaving_already(there))
                services.record_occupant(
                    location=location,
                    person=person,
                    start_date=data["start_date"],
                    actor=request.user,
                )
        except ValidationError as error:
            form.add_error("start_date", error)
        else:
            messages.success(request, f"Occupant enregistré : {person.name}.")
            return redirect("directory:location", pk=location.pk)
    # « occupancy », pas « current » : base.html nomme déjà « current » la vue affichée (menu).
    context = {
        "location": location,
        "form": form,
        "picker": form.picker(),
        "occupancy": services.current_occupancy(location),
        "announced": services.next_occupancy(location),
    }
    return render(request, "directory/occupant_form.html", context)


def _occupancy(request, pk) -> Occupancy:
    """La ligne d'un occupant ; pour un envoi, sous le verrou de son logement, comme « Nouvel
    occupant » : deux corrections au même instant se suivent."""
    place = get_object_or_404(Occupancy.objects.values_list("location_id", flat=True), pk=pk)
    locked(request, Location.objects.all(), pk=place)
    rows = Occupancy.objects.select_related("person", "location__building")
    return get_object_or_404(rows, pk=pk)


@office
@require_http_methods(["GET", "POST"])
def occupancy_update(request, pk):
    """Dates d'un occupant corrigées, ou son départ noté (R09-4, D-782)."""
    occupancy = _occupancy(request, pk)
    form = OccupancyForm(request.POST or None, occupancy=occupancy)
    if request.method == "POST" and form.is_valid():
        changed, before = services.correct_occupancy(
            occupancy,
            start_date=form.cleaned_data["start_date"],
            end_date=form.cleaned_data["end_date"],
            actor=request.user,
        )
        if not changed:
            messages.info(request, "Aucune modification.")
        elif before:
            messages.success(
                request,
                f"Dates enregistrées. Sortie {de(before.person.name)} : "
                f"{before.end_date:%d.%m.%Y}.",
            )
        else:
            messages.success(request, "Dates enregistrées.")
        return redirect("directory:location", pk=occupancy.location_id)
    leaving = "depart" in request.GET and occupancy.end_date is None
    if leaving and not form.is_bound:
        # Proposé, pas encore enregistré : hors de l'empreinte de la page (D-661).
        form.fields["end_date"].widget.attrs["value"] = f"{timezone.localdate():%Y-%m-%d}"
    before, _ = services.neighbours(occupancy)
    context = {
        "occupancy": occupancy,
        "location": occupancy.location,
        "form": form,
        "leaving": leaving,
        # L'occupant d'avant, que cette entrée avait fait sortir (``remove_occupancy``).
        "back_again": before if before and before.end_date == occupancy.start_date else None,
    }
    return render(request, "directory/occupancy_form.html", context)


@office
@require_POST
def occupancy_remove(request, pk):
    """Une ligne enregistrée par erreur, retirée avec une ligne au journal (R09-4, D-782)."""
    occupancy = _occupancy(request, pk)
    name = occupancy.person.name
    before = services.remove_occupancy(occupancy, actor=request.user)
    text = f"{name} n'est plus parmi les occupants de ce logement."
    if before:
        text += f" {before.person.name} reprend sa place."
    messages.success(request, text)
    return redirect("directory:location", pk=occupancy.location_id)


@office
@require_http_methods(["GET", "POST"])
def person(request, pk):
    """Fiche d'une personne en cartes, comme celle d'une régie (C-G7) : coordonnées, remarques,
    « Modifier » sur sa page, puis ses logements et ses interventions (R09-6)."""
    if request.method == "POST":
        # Une page ouverte avant le déploiement envoie encore son formulaire à la fiche (D-071).
        return person_update(request, pk)
    person = get_object_or_404(Person, pk=pk)
    occupancies = person.occupancies.select_related("location__building").order_by(
        "-start_date", "-pk"
    )
    context = {
        "person": person,
        "occupancies": occupancies,
        "today": timezone.localdate(),
        # « Concierge de … » (demande A10, D-616).
        "concierge_of": person.concierge_of.listed(),
        "blocks": history.person_blocks(request, person),
        "new_link": history.new_link(person=person),
        "removal": removal.Removal(person),
    }
    return render(request, "directory/person.html", context)


@office
@require_http_methods(["GET", "POST"])
def person_update(request, pk):
    """Correction d'une personne sur sa page (C-G7) : journalisée sans les valeurs."""
    person = locked(request, Person.objects.all(), pk=pk)
    context = {"person": person, "removal": removal.Removal(person)}
    context["form"], saved = _edit(request, person, PersonForm, object_type="person")
    if saved:
        return redirect("directory:person", pk=person.pk)
    return render(request, "directory/person_form.html", context)


@office
@require_POST
def person_erase(request, pk):
    person = get_object_or_404(Person, pk=pk)
    services.erase_person_details(person, actor=request.user)
    messages.success(request, "Coordonnées effacées : le nom et les interventions liées restent.")
    return redirect("directory:person", pk=person.pk)


@office
@require_POST
def record_remove(request, pk, kind):
    """Une fiche à laquelle rien ne se rattache, supprimée pour de bon (R09-13, D-784)."""
    record = locked(request, removal.KINDS[kind].objects.all(), pk=pk)
    name, building = str(record), getattr(record, "building_id", None)
    if kept := removal.remove(record, actor=request.user):
        many = "nt" if kept.several else ""
        messages.error(request, f"Rien n'est supprimé : {kept.kept} s'y rattache{many}.")
        return redirect(f"directory:{kind}", pk=pk)
    messages.success(request, f"Fiche supprimée : {name}.")
    # Un lieu ramène à son immeuble.
    return redirect("directory:building", pk=building) if building else redirect("directory:index")


@office
@require_GET
def company(request, pk):
    """Fiche d'une entreprise (lot F11, FR-006) et les blocs des apps du dessus (ses
    sous-traitants) ; jamais supprimée."""
    company = get_object_or_404(Company, pk=pk)
    context = {"company": company, "blocks": history.company_blocks(request, company)}
    return render(request, "directory/company.html", context)


@office
@require_http_methods(["GET", "POST"])
def company_update(request, pk):
    """Modification par ``Company.update_from`` : clé du nom recalculée, nom d'une autre
    entreprise refusé avec un message, journal des champs changés."""
    company = locked(request, Company.objects.all(), pk=pk)
    form = CompanyForm(request.POST or None, initial=CompanyForm.initial_for(company))
    if request.method == "POST" and form.is_valid():
        try:
            changed = company.update_from(form.values(), actor=request.user)
        except ValidationError as error:
            form.add_model_errors(error)
        else:
            if changed:
                messages.success(request, "Modifications enregistrées.")
            else:
                messages.info(request, "Aucune modification.")
            return redirect("directory:company", pk=company.pk)
    return render(request, "directory/company_form.html", {"company": company, "form": form})
