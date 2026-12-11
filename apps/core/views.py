from django.conf import settings
from django.db import DatabaseError, connections, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from apps.core.policies import public_view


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
