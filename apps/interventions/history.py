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

# Fiches du répertoire : les 20 interventions les plus récentes, avec leur nombre ; « Voir
# toutes » mène au suivi filtré (lot L5, D-490, I-4 : la fiche d'un immeuble faisait 36 000 px).
LATEST = 20


def _latest(found, filters: dict) -> dict:
    total = found.count()
    ordered = found.select_related("requester", "location__building").order_by("-created_at", "-pk")
    latest = list(ordered[:LATEST])
    query = urlencode({"etat": ALL, **filters})
    return {
        "interventions": latest,
        "total": total,
        "more": total > len(latest),
        "shown": len(latest),
        "tracking_url": f"{reverse('billing:tracking')}?{query}",
    }


def new_link(*, requester=None, building=None, location=None) -> str:
    """« Nouvelle intervention » préremplie depuis une fiche du répertoire (C-G7, D-597) : le lieu,
    sinon l'immeuble, sinon le client ou la régie."""
    for key, target in (("logement", location), ("immeuble", building), ("demandeur", requester)):
        if target is not None:
            return f"{reverse('interventions:create')}?{urlencode({key: target.pk})}"
    return ""


def place_history(request, *, building=None, location=None) -> SafeString:
    """Les demandes d'un lieu, ou de tous les lieux d'un immeuble ; « Voir toutes » : le suivi
    filtré exactement sur ce lieu ou cet immeuble (lot L5, I-4)."""
    found = interventions_visible_to(request.user)
    if location is not None:
        context = _latest(found.filter(location=location), {"lieu": location.pk})
        context["of_place"] = "de ce lieu"
    elif building is not None:
        context = _latest(found.filter(location__building=building), {"immeuble": building.pk})
        context["of_place"] = "de cet immeuble"
    else:
        return SafeString("")
    context["show_place"] = location is None
    return render_to_string("interventions/place_history.html", context, request=request)


def requester_history(request, *, requester) -> SafeString:
    """Les interventions de ce demandeur (lot L5, D-490) : les plus récentes d'abord, avec leur
    nombre et le suivi filtré par son nom pour les autres."""
    found = interventions_visible_to(request.user).filter(requester=requester)
    context = _latest(found, {"demandeur": requester.name})
    return render_to_string("interventions/requester_history.html", context, request=request)
