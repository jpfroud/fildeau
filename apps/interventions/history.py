"""Historique des demandes d'un immeuble ou d'un lieu, affiché sur sa fiche du répertoire.

Enregistré au démarrage auprès de ``apps.directory.history`` (voir apps.py) : la plus récente
d'abord, avec le badge « Urgent » (FR-029, CA-9, D-021), dans les droits de la personne.
"""

from django.template.loader import render_to_string
from django.utils.safestring import SafeString

from .access import interventions_visible_to


def place_history(request, *, building=None, location=None) -> SafeString:
    found = interventions_visible_to(request.user)
    if location is not None:
        found = found.filter(location=location)
    elif building is not None:
        found = found.filter(location__building=building)
    else:
        return SafeString("")
    found = found.select_related("location", "requester").order_by("-created_at", "-pk")
    context = {"interventions": found, "show_place": location is None}
    return render_to_string("interventions/place_history.html", context, request=request)
