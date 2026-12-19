"""Pages de la rubrique « Géolocalisation » (lot F12, spec 019 ; contracts/routes.md).

Chaque vue déclare sa politique (apps/core/policies.py) : le bureau pour la carte et les
véhicules, la Direction seule pour la réception des positions ; un technicien reçoit 403 sur
chaque page (FR-029). La réception des positions des traceurs est la seule vue publique de la
rubrique et la seule exemptée du jeton CSRF de toute l'application (revue D7) : POST seul, sans
session, protégée par le secret du fournisseur (contracts/positions.md).
"""

from dataclasses import dataclass

from django.http import Http404, HttpResponseNotFound, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.middleware import content_security_policy
from apps.core.policies import access_policy, public_view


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
# Politique de contenu de la carte (R10, D-319) : celle du socle, plus l'origine des tuiles dans
# img-src ; rien d'autre n'est élargi (les données de la carte viennent de Fildeau).
MAP_POLICY = content_security_policy(img_sources=(TILES.origin,))


@access_policy("office")
@require_GET
def day_map(request):
    """Carte et liste des lieux du jour (US1)."""
    response = render(request, "fleet/map.html", {"tiles": TILES})
    response["Content-Security-Policy"] = MAP_POLICY
    return response


@access_policy("office")
@require_GET
def map_data(request):
    """Données de la carte (US1) : coordonnées et identifiants seulement, jamais un texte."""
    response = JsonResponse({"markers": [], "unplaced": [], "waiting": 0})
    response["Cache-Control"] = "no-store"
    return response


@access_policy("office")
@require_GET
def vehicles(request):
    """Tuiles et liste des véhicules du parc (US2)."""
    return render(request, "fleet/vehicles.html")


@access_policy("office")
@require_http_methods(["GET", "POST"])
def vehicle_add(request):
    raise Http404


@access_policy("office")
@require_GET
def vehicle(request, pk):
    raise Http404


@access_policy("office")
@require_http_methods(["GET", "POST"])
def vehicle_edit(request, pk):
    raise Http404


@access_policy("office")
@require_POST
def vehicle_retire(request, pk):
    raise Http404


@access_policy("office")
@require_POST
def vehicle_restore(request, pk):
    raise Http404


@access_policy("direction")
@require_GET
def reception(request):
    raise Http404


@access_policy("direction")
@require_POST
def reception_on(request):
    raise Http404


@access_policy("direction")
@require_POST
def reception_off(request):
    raise Http404


@csrf_exempt
@public_view
@require_POST
def tracker(request):
    """Réception des positions des traceurs (US4) : coupée tant que la Direction ne l'a pas
    activée et que le secret du fournisseur n'est pas posé : 404 (contracts/positions.md)."""
    return HttpResponseNotFound()
