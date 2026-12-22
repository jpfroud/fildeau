"""Bloc « Chantiers » de la fiche d'un immeuble du répertoire (lot L5, D-490).

Inscrit au démarrage auprès de ``apps.directory.history`` (le répertoire n'importe pas les
chantiers) : tous les chantiers de l'immeuble, annulés compris, du plus récent au plus ancien,
avec leur état et leurs dates, jamais un prix ; dans les droits de la personne (le répertoire
est au bureau). Rien sur la fiche d'un lieu : un chantier est rattaché à un immeuble.
"""

from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import SafeString

from . import sheets
from .access import worksites_visible_to


def building_worksites(request, *, building=None, location=None) -> SafeString:
    if building is None or location is not None:
        return SafeString("")
    today = timezone.localdate()
    found = sheets.rows(worksites_visible_to(request.user).filter(building=building), today)
    office = request.user.allows("office")
    cards = [sheets.card(row, today, office=office) for row in found.order_by("-created_at", "-pk")]
    return render_to_string("worksites/building_worksites.html", {"cards": cards}, request=request)
