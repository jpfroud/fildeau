"""Véhicules encore au nom d'une personne qui part (lot L6, spec 010, FR-040, D-540) : ceux dont
elle est le conducteur habituel. Quelqu'un doit les reprendre."""

from django.urls import reverse

from apps.accounts.open_work import Group, Item

from .models import Vehicle


def vehicles(account) -> Group:
    """Ceux du parc, pas les retirés (une requête) ; le conducteur se change dans la fiche."""
    rows = Vehicle.objects.in_fleet().filter(driver=account).order_by("name", "plate")
    items = tuple(
        Item(row.name, reverse("fleet:vehicle_edit", args=[row.pk]), row.plate) for row in rows
    )
    return Group("vehicules", "i-van", len(items), "véhicule", "véhicules", items)
