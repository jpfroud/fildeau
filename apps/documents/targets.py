"""Rattachements d'un document de la rubrique (lot F8 ; FR-005, D-289).

Un document est rattaché à l'entreprise (aucun objet), à un immeuble, à un lieu (logement ou
partie commune) ou à une intervention. Depuis une fiche, on choisit l'objet ou l'un de ses
parents, sans rien retaper : une intervention propose elle-même, son lieu et son immeuble ; un
lieu, lui-même et son immeuble ; un chantier, son immeuble seulement (ses plans et documents
restent dans le chantier, D-289).
"""

from django.urls import reverse

from apps.directory.models import Building, Location
from apps.interventions.models import Intervention

COMPANY = "entreprise"
NUMBER = "intervention"  # depuis la rubrique : « Intervention (n°) », numéro tapé


def key(target) -> str:
    """Valeur d'un choix du formulaire : « entreprise », « immeuble-12 », « lieu-3 »…"""
    if target is None:
        return COMPANY
    if isinstance(target, Intervention):
        return f"intervention-{target.pk}"
    if isinstance(target, Location):
        return f"lieu-{target.pk}"
    if isinstance(target, Building):
        return f"immeuble-{target.pk}"
    raise TypeError(target)


def fields(target) -> dict:
    """Champs du modèle pour ce rattachement ; tous vides pour l'entreprise."""
    found = {"building": None, "location": None, "intervention": None}
    if isinstance(target, Intervention):
        found["intervention"] = target
    elif isinstance(target, Location):
        found["location"] = target
    elif isinstance(target, Building):
        found["building"] = target
    elif target is not None:
        raise TypeError(target)
    return found


def label(target) -> str:
    """Nom d'un rattachement, tel que la liste et la fiche l'écrivent."""
    if target is None:
        return "Notre entreprise"  # C-G12 : jamais une entreprise du répertoire
    if isinstance(target, Intervention):
        return f"Intervention {target.number}"
    if isinstance(target, Location):
        return f"Lieu : {target}"
    return f"Immeuble : {target}"


def url(target) -> str:
    """Page de l'objet de rattachement (vide pour l'entreprise)."""
    if isinstance(target, Intervention):
        return reverse("interventions:detail", args=[target.number])
    if isinstance(target, Location):
        return reverse("directory:location", args=[target.pk])
    if isinstance(target, Building):
        return reverse("directory:building", args=[target.pk])
    return ""


def with_parents(target) -> list:
    """L'objet et ses parents, du plus proche au plus large (FR-005)."""
    if isinstance(target, Intervention):
        location = target.location
        return [target, location, location.building]
    if isinstance(target, Location):
        return [target, target.building]
    if isinstance(target, Building):
        return [target]
    return []
