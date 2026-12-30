"""Historique des demandes d'un immeuble ou d'un lieu, affiché sur sa fiche du répertoire, et
interventions d'un demandeur (lot L5, D-490) ou d'une personne (R09-6) sur la sienne.

Enregistrés au démarrage auprès de ``apps.directory.history`` (voir apps.py) : la plus récente
d'abord, avec le badge « Urgent » (FR-029, CA-9, D-021), dans les droits de la personne.
"""

from urllib.parse import urlencode

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.safestring import SafeString

from . import tracking
from .access import interventions_visible_to
from .tracking import ALL

# Fiches du répertoire : les 20 interventions les plus récentes, avec leur nombre ; « Voir
# toutes » mène au suivi filtré (lot L5, D-490, I-4 : la fiche d'un immeuble faisait 36 000 px).
LATEST = 20
SHEET = "interventions/sheet_history.html"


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


def new_link(*, requester=None, building=None, location=None, person=None) -> str:
    """« Nouvelle intervention » préremplie depuis une fiche du répertoire (C-G7, D-597) : la
    personne et son logement (R09-6), le lieu, l'immeuble, ou le client ou la régie."""
    for key, target in (
        ("contact", person),
        ("logement", location),
        ("immeuble", building),
        ("demandeur", requester),
    ):
        if target is not None:
            return f"{reverse('interventions:create')}?{urlencode({key: target.pk})}"
    return ""


def place_history(request, *, building=None, location=None) -> SafeString:
    """Les demandes d'un lieu, ou de tous les lieux d'un immeuble ; « Voir toutes » : le suivi
    filtré exactement sur ce lieu ou cet immeuble (lot L5, I-4)."""
    found = interventions_visible_to(request.user)
    if location is not None:
        context = _latest(found.filter(location=location), {"lieu": location.pk})
        context["of_what"] = "ce lieu"
    elif building is not None:
        context = _latest(found.filter(location__building=building), {"immeuble": building.pk})
        context["of_what"] = "cet immeuble"
    else:
        return SafeString("")
    context["show_place"] = location is None
    return render_to_string(SHEET, context, request=request)


def requester_history(request, *, requester) -> SafeString:
    """Les interventions de ce demandeur (lot L5, D-490) : les plus récentes d'abord, avec leur
    nombre et le suivi filtré par son nom pour les autres."""
    found = interventions_visible_to(request.user).filter(requester=requester)
    context = _latest(found, {"demandeur": requester.name})
    context |= {"of_what": "ce demandeur", "show_place": True, "show_street": True}
    return render_to_string(SHEET, context, request=request)


def person_history(request, *, person) -> SafeString:
    """Celles où cette personne est un contact sur place, et celles du logement qu'elle habite,
    dites comme telles (R09-6, D-785) ; « Voir toutes » : le suivi filtré exactement sur elle."""
    found = interventions_visible_to(request.user).filter(tracking.of_person(person))
    found = found.prefetch_related("more_contacts")
    context = _latest(found, {"personne": person.pk})
    for intervention in context["interventions"]:
        intervention.at_home = person.pk not in intervention.contact_ids
    context |= {"of_what": "cette personne", "show_place": True, "show_street": True}
    return render_to_string(SHEET, context, request=request)
