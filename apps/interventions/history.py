"""Historique des demandes d'un immeuble ou d'un lieu, affiché sur sa fiche du répertoire, et
interventions d'un demandeur sur la sienne (lot L5, D-490).

Enregistrés au démarrage auprès de ``apps.directory.history`` (voir apps.py) : la plus récente
d'abord, avec le badge « Urgent » (FR-029, CA-9, D-021), dans les droits de la personne.
"""

from urllib.parse import urlencode

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.safestring import SafeString

from .access import interventions_visible_to
from .tracking import ALL

# Fiche d'un demandeur : ses 25 interventions les plus récentes ; les autres par le suivi.
LATEST = 25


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


def requester_history(request, *, requester) -> SafeString:
    """Les interventions de ce demandeur (lot L5, D-490) : les plus récentes d'abord, avec leur
    nombre et le suivi filtré par son nom pour les autres."""
    found = interventions_visible_to(request.user).filter(requester=requester)
    total = found.count()
    latest = list(
        found.select_related("location__building").order_by("-created_at", "-pk")[:LATEST]
    )
    query = urlencode({"etat": ALL, "demandeur": requester.name})
    context = {
        "interventions": latest,
        "total": total,
        "more": total > len(latest),
        "shown": len(latest),
        "tracking_url": f"{reverse('billing:tracking')}?{query}",
    }
    return render_to_string("interventions/requester_history.html", context, request=request)
