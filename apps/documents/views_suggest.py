"""Fragments de « Rattaché à » (R52-2, D-692) : propositions pendant la frappe, et ligne choisie.

Réservés au Bureau et à la Direction, comme l'ajout d'un document et comme les sélecteurs de
« Nouvelle intervention » (``directory.views_suggest``) : ils lisent les demandeurs et les régies.
"""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy

from . import places


def _worksites(request) -> bool:
    """« Modifier » ne propose aucun chantier : un document rangé n'y passe pas (D-289)."""
    return request.GET.get("sans") != "chantier"


@access_policy("office")
@require_GET
def suggest(request):
    """Les lignes qui répondent au texte tapé ; rien avant deux lettres ou chiffres."""
    picker = places.picker(
        request.user, typed=request.GET.get("recherche", ""), worksites=_worksites(request)
    )
    return render(request, "documents/_place_lines.html", {"picker": picker})


@access_policy("office")
@require_GET
def choose(request):
    """La ligne touchée (``cle``), ou le champ de nouveau (« Changer »). Avec ``recherche`` : le
    texte tapé, contrôlé avant l'envoi, car un refus ferait perdre les fichiers choisis."""
    key, typed = request.GET.get("cle", ""), request.GET.get("recherche", "")
    worksites = _worksites(request)
    target, refusal = None, ""
    if "recherche" in request.GET:
        target, refusal = places.read(request.user, typed=typed, worksites=worksites)
    elif key:
        target, _ = places.read(request.user, key=key, worksites=worksites)
    picker = places.picker(
        request.user,
        target=target,
        typed=typed,
        errors=[refusal] if refusal else [],
        worksites=worksites,
        swapped=True,
    )
    return render(request, "documents/_place.html", {"picker": picker})
