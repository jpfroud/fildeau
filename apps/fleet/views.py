"""Pages de la rubrique « Géolocalisation » (lot F12, spec 019 ; contracts/routes.md).

Chaque vue déclare sa politique (apps/core/policies.py) : le bureau pour la carte et les
véhicules, la Direction seule pour la réception des positions ; un technicien reçoit 403 sur
chaque page (FR-029). La réception des positions des traceurs est la seule vue publique de la
rubrique et la seule exemptée du jeton CSRF de toute l'application (revue D7) : POST seul, sans
session, protégée par le secret du fournisseur (contracts/positions.md).
"""

from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.middleware import content_security_policy
from apps.core.policies import access_policy, public_view
from apps.interventions.appointments import long_date

from . import deadlines, geocoding, places, services, tracking
from .forms import FIELDS, ReceptionForm, VehicleForm
from .models import FleetSettings, Outcome, Position, Stage, Vehicle

TEXT = "text/plain; charset=utf-8"


@dataclass(frozen=True)
class Tiles:
    """Fond de carte (research.md R2, D-314) : carte nationale grise de swisstopo, gratuite,
    sans clé ni compte. Seule écriture de l'hôte des tuiles (revue D6) : la page le porte en
    attributs ``data-`` et la politique de contenu de la carte en reçoit l'origine."""

    url: str
    origin: str
    attribution: str
    min_zoom: int
    max_zoom: int
    max_native_zoom: int


TILES = Tiles(
    url=(
        "https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.pixelkarte-grau/default/current/3857/"
        "{z}/{x}/{y}.jpeg"
    ),
    origin="https://wmts.geo.admin.ch",
    attribution="© swisstopo",
    min_zoom=8,
    max_zoom=18,
    # France voisine : tuiles jusqu'au niveau 16 seulement ; au-delà, celles du 16 agrandies.
    max_native_zoom=16,
)


def _positions(request, day):
    """Positions du jour pour la Direction, les deux clés réunies (FR-026) ; ``None`` pour tout
    autre compte ou réception coupée : ni liste ni clé ``vehicles`` (SC-005)."""
    if not request.user.allows("direction") or not tracking.shown():
        return None
    return tracking.of_the_day(day)


# Politique de contenu de la carte (R10, D-319) : celle du socle, plus l'origine des tuiles dans
# img-src ; rien d'autre n'est élargi (les données de la carte viennent de Fildeau).
MAP_POLICY = content_security_policy(img_sources=(TILES.origin,))


@access_policy("office")
@require_GET
def day_map(request):
    """Carte et liste des lieux du jour (US1, FR-001 à FR-007) : la liste est rendue ici, sans
    attendre la conversion des adresses ni le fond de carte (FR-011, SC-010) ; aucun appel
    extérieur. Un lieu dont l'adresse est déjà connue comme pas placée le dit dès la page."""
    day = timezone.localdate()
    found = places.today(day)
    known = geocoding.known(place.key for place in found)
    unplaced = {key for key, row in known.items() if row.outcome != Outcome.PLACED}
    context = {
        "tiles": TILES,
        "day": long_date(day),
        "places": found,
        "unplaced": unplaced,
        "positions": _positions(request, day),
    }
    response = render(request, "fleet/map.html", context)
    response["Content-Security-Policy"] = MAP_POLICY
    return response


@access_policy("office")
@transaction.non_atomic_requests
@require_GET
def map_data(request):
    """Données de la carte (US1, contracts/routes.md) : un repère par adresse convertie avec les
    identifiants de ses lieux (FR-004), les lieux pas placés (FR-006) et le nombre d'adresses
    laissées pour plus tard. Coordonnées et identifiants seulement : aucune adresse, aucun nom,
    aucun texte saisi (TM-078). Hors de la transaction de la requête : les appels aux
    fournisseurs n'en tiennent aucune ouverte (revue D3)."""
    found = places.today(timezone.localdate())
    located = geocoding.locate(place.building for place in found)
    shared: dict[str, list[str]] = {}
    unplaced = []
    for place in found:
        if place.key in located.points:
            shared.setdefault(place.key, []).append(place.id)
        else:
            unplaced.append(place.id)
    markers = [
        {"lat": float(lat), "lon": float(lon), "places": ids}
        for key, ids in shared.items()
        for lat, lon in [located.points[key]]
    ]
    data = {"markers": markers, "unplaced": unplaced, "waiting": located.waiting}
    positions = _positions(request, timezone.localdate())
    if positions is not None:
        # Identifiant, heure et coordonnées seulement (CHK018) : nom et plaque sont dans la page.
        data["vehicles"] = [
            {
                "id": f"vehicule-{position.vehicle_id}",
                "time": f"{timezone.localtime(position.measured_at):%H:%M}",
                "lat": float(position.latitude),
                "lon": float(position.longitude),
            }
            for position in positions
        ]
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response


@dataclass(frozen=True)
class VehicleRow:
    """Une rangée de la liste des véhicules (FR-015) : nom, plaque, conducteur, état et date."""

    vehicle: Vehicle
    state: deadlines.DeadlineState

    @property
    def driver(self) -> str:
        """Le conducteur habituel, son nom suivi de « (compte désactivé) » si son compte l'est
        (US2, scénario 6 ; comme la fiche du véhicule), ou rien."""
        driver = self.vehicle.driver
        if driver is None:
            return ""
        if driver.is_active:
            return driver.display_name
        return f"{driver.display_name} (compte désactivé)"


def _direction(request) -> bool:
    return request.user.allows("direction")


def _rows(vehicles, today) -> list[VehicleRow]:
    return [VehicleRow(vehicle, deadlines.state(vehicle, today)) for vehicle in vehicles]


@access_policy("office")
@require_GET
def vehicles(request):
    """Tuiles et liste des véhicules du parc (US2, FR-015, FR-016) ; ``?retires=1`` : les
    véhicules retirés du parc (FR-017). Deux lectures de la base, quel que soit leur nombre."""
    today = timezone.localdate()
    retired = request.GET.get("retires") == "1"
    found = Vehicle.objects.select_related("driver").order_by("name", "plate", "pk")
    rows = _rows(found.filter(retired_at__isnull=not retired), today)
    if retired:
        context = {"rows": rows, "retired": True}
    else:
        stages = [row.state.stage for row in rows]
        context = {
            "rows": rows,
            "retired": False,
            "direction": _direction(request),
            # État de la réception des positions, à côté de son lien (Direction seule) : les
            # deux clés réunies, comme la page « Positions des véhicules ».
            "receiving": _direction(request)
            and FleetSettings.load().reception_on
            and tracking.secret_set(),
            # Contrôle des échéances en panne (research.md R8) : la Direction le voit ici.
            "check_late": _direction(request) and deadlines.check_is_late(timezone.now()),
            "tiles": {
                "fleet": len(rows),
                "soon": stages.count(Stage.SOON),
                "overdue": stages.count(Stage.OVERDUE),
            },
            "retired_count": Vehicle.objects.filter(retired_at__isnull=False).count(),
        }
    return render(request, "fleet/vehicles.html", context)


def _form_page(request, form, vehicle=None):
    return render(request, "fleet/vehicle_form.html", {"form": form, "vehicle": vehicle})


def _saved(request, form, save):
    """Enregistre ; une plaque ou un traceur pris entre-temps devient l'erreur du champ."""
    try:
        return save()
    except ValidationError as error:
        for field, problems in error.message_dict.items():
            for problem in problems:
                form.add_error(field if field in form.fields else None, problem)
        return None


@access_policy("office")
@require_http_methods(["GET", "POST"])
def vehicle_add(request):
    """Ajout d'un véhicule (FR-013) ; l'identifiant du traceur pour la Direction seulement."""
    direction = _direction(request)
    if request.method == "POST":
        form = VehicleForm(request.POST, direction=direction)
        if form.is_valid():
            added = _saved(
                request, form, lambda: services.create(form.cleaned_data, actor=request.user)
            )
            if added is not None:
                messages.success(request, "Véhicule ajouté.")
                return redirect("fleet:vehicle", pk=added.pk)
        return _form_page(request, form)
    return _form_page(request, VehicleForm(direction=direction))


@access_policy("office")
@require_GET
def vehicle(request, pk):
    """Fiche du véhicule : identifiant du traceur montré à la Direction seulement (FR-013)."""
    found = get_object_or_404(Vehicle.objects.select_related("driver"), pk=pk)
    row = VehicleRow(found, deadlines.state(found, timezone.localdate()))
    context = {"vehicle": found, "row": row, "direction": _direction(request)}
    return render(request, "fleet/vehicle.html", context)


@access_policy("office")
@require_http_methods(["GET", "POST"])
def vehicle_edit(request, pk):
    """Modification ; le formulaire du Bureau n'a pas l'identifiant du traceur (FR-013)."""
    found = get_object_or_404(Vehicle.objects.select_related("driver"), pk=pk)
    direction = _direction(request)
    if request.method == "POST":
        form = VehicleForm(request.POST, vehicle=found, direction=direction)
        if form.is_valid():
            data = {field: form.cleaned_data[field] for field in FIELDS if field in form.fields}
            saved = _saved(
                request, form, lambda: services.update(found.pk, data, actor=request.user)
            )
            if saved is not None:
                messages.success(request, "Véhicule enregistré.")
                return redirect("fleet:vehicle", pk=found.pk)
        return _form_page(request, form, found)
    form = VehicleForm(initial=VehicleForm.initial_for(found), vehicle=found, direction=direction)
    return _form_page(request, form, found)


@access_policy("office")
@require_POST
def vehicle_retire(request, pk):
    """Retrait du parc, confirmé sur la fiche (FR-017) : rien n'est effacé."""
    found = get_object_or_404(Vehicle, pk=pk)
    services.retire(found.pk, actor=request.user)
    messages.success(request, "Véhicule retiré du parc. Il reste au journal et peut être remis.")
    return redirect("fleet:vehicle", pk=found.pk)


@access_policy("office")
@require_POST
def vehicle_restore(request, pk):
    """Remise au parc, confirmée sur la fiche ; refusée si la plaque ou le traceur est repris."""
    found = get_object_or_404(Vehicle, pk=pk)
    try:
        services.restore(found.pk, actor=request.user)
    except ValidationError as error:
        text = error.messages[0]
        if getattr(error, "code", None) == services.TRACKER_CODE and not _direction(request):
            text = services.TRACKER_REUSED_OFFICE  # le Bureau ne voit pas le traceur (FR-013)
        messages.error(request, text)
    else:
        messages.success(request, "Véhicule remis au parc.")
    return redirect("fleet:vehicle", pk=found.pk)


def _reception_page(request, form, status=200):
    """Page « Positions des véhicules » (US4, FR-024) : les deux clés (secret « posé » ou
    « absent », jamais montré ; activation), qui et quand, dernière position reçue."""
    current = FleetSettings.load()
    last = Position.objects.select_related("vehicle").order_by("-received_at", "-pk").first()
    context = {
        "settings": current,
        "secret": tracking.secret_set(),
        "form": form,
        "last": last,
    }
    return render(request, "fleet/reception.html", context, status=status)


@access_policy("direction")
@require_GET
def reception(request):
    current = FleetSettings.load()
    return _reception_page(request, ReceptionForm(initial={"informed_on": current.informed_on}))


@access_policy("direction")
@require_POST
def reception_on(request):
    form = ReceptionForm(request.POST)
    if not form.is_valid():
        return _reception_page(request, form)
    try:
        services.reception_on(informed_on=form.cleaned_data["informed_on"], actor=request.user)
    except ValidationError as error:
        form.add_error(None, error.messages[0])
        return _reception_page(request, form)
    messages.success(request, "Réception des positions activée.")
    return redirect("fleet:reception")


@access_policy("direction")
@require_POST
def reception_off(request):
    services.reception_off(actor=request.user)
    messages.success(
        request, "Réception des positions coupée : les envois des traceurs sont refusés."
    )
    return redirect("fleet:reception")


@csrf_exempt
@public_view
@transaction.non_atomic_requests
@require_POST
def tracker(request):
    """Réception des positions des traceurs (US4, contracts/positions.md) : seule exemption de
    la protection CSRF de l'application (aucune session, un secret du fournisseur) ; coupée
    (404) tant que la Direction ne l'a pas activée et que le secret n'est pas posé. Les
    contrôles, dans l'ordre du contrat, sont ceux de ``tracking.receive`` ; hors de la
    transaction de la requête : rien n'est lu de la base avant le secret, et l'écriture tient
    sa propre transaction (verrou de la position du jour)."""
    answer = tracking.receive(request)
    response = HttpResponse(answer.body, status=answer.status, content_type=TEXT)
    response["Cache-Control"] = "no-store"
    if answer.retry_after is not None:
        response["Retry-After"] = str(answer.retry_after)
    return response
