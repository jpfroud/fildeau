"""Pages des sous-traitants (lot F11)."""

from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from apps.core.policies import access_policy


@access_policy("subcontractor")
@require_http_methods(["GET"])
def home(request):
    """Accueil du sous-traitant (s1-07) ; ses chantiers arrivent avec la tranche 7 (T046)."""
    return render(request, "subcontractors/home.html")
