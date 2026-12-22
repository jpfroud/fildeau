"""Bloc « Chantiers » des fiches du répertoire (lot L5, D-490, C-G7).

Inscrits au démarrage auprès de ``apps.directory.history`` (le répertoire n'importe pas les
chantiers) : sur la fiche d'un immeuble, ses chantiers (rien sur la fiche d'un lieu : un
chantier est rattaché à un immeuble) ; sur celle d'un client ou d'une régie, les chantiers dont
il est le client. Tous, annulés compris, du plus récent au plus ancien, avec leur état et leurs
dates, jamais un prix ; dans les droits de la personne (le répertoire est au bureau).
"""

from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import SafeString

from . import sheets
from .access import worksites_visible_to

TEMPLATE = "worksites/place_worksites.html"


def _cards(request, found) -> list:
    today = timezone.localdate()
    office = request.user.allows("office")
    rows = sheets.rows(found, today).order_by("-created_at", "-pk")
    return [sheets.card(row, today, office=office) for row in rows]


def building_worksites(request, *, building=None, location=None) -> SafeString:
    if building is None or location is not None:
        return SafeString("")
    found = worksites_visible_to(request.user).filter(building=building)
    context = {
        "cards": _cards(request, found),
        "heading_id": "building-worksites-title",
        "empty": "Aucun chantier dans cet immeuble.",
        "hide_place": True,
    }
    return render_to_string(TEMPLATE, context, request=request)


def requester_worksites(request, *, requester) -> SafeString:
    found = worksites_visible_to(request.user).filter(requester=requester)
    context = {
        "cards": _cards(request, found),
        "heading_id": "requester-worksites-title",
        "empty": "Aucun chantier pour ce client.",
        "hide_place": False,
    }
    return render_to_string(TEMPLATE, context, request=request)
