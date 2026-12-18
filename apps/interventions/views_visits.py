"""Passages signés côté bureau (F1, US5, D-195) : l'image d'une signature.

Bureau seulement (``office``) : le technicien n'a aucune adresse qui serve une signature (la
politique répond 403). L'image est un PNG dessiné par le serveur (D-192), lu dans la base,
jamais mis en cache ; 404 pour un passage sans signature ou d'une autre intervention.
"""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy

from .models import VisitSignature
from .views import visible_intervention

office = access_policy("office")


@office
@require_GET
def signature(request, number, visit_id):
    intervention = visible_intervention(request, number)
    found = get_object_or_404(
        VisitSignature.objects.filter(visit__intervention=intervention), pk=visit_id
    )
    response = HttpResponse(bytes(found.image), content_type="image/png")
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Disposition"] = 'inline; filename="signature.png"'
    return response
