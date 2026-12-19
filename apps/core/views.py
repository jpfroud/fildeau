from django.conf import settings
from django.db import DatabaseError, connections, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy, public_view
from apps.core.sections import FOR_EVERYONE, SOON


@public_view
@transaction.non_atomic_requests
@require_GET
def healthz(request):
    """Contrôle de santé (contracts/health.md) : aucune donnée, aucun cookie."""
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        response = JsonResponse({"status": "unavailable"}, status=503)
    else:
        response = JsonResponse({"status": "ok", "version": settings.FILDEAU_VERSION})
    response["Cache-Control"] = "no-store"
    return response


def _soon_page(request, slug):
    return render(request, "core/coming_soon.html", {"soon": SOON[slug]})


@access_policy("authenticated")
@require_GET
def coming_soon(request, slug):
    """Rubrique à venir, ouverte à tous les rôles (D-144) : aucune donnée, rien d'inventé."""
    if slug not in FOR_EVERYONE:
        raise Http404
    return _soon_page(request, slug)


@access_policy("office")
@require_GET
def coming_soon_office(request, slug):
    """Rubrique à venir du bureau (D-144) : un intervenant reçoit un refus, comme ailleurs."""
    if slug in FOR_EVERYONE or slug not in SOON:
        raise Http404
    return _soon_page(request, slug)
