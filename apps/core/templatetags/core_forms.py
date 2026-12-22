"""Filtres du gabarit commun des champs (apps/core/templates/django/forms/field.html)."""

from django import template

register = template.Library()


@register.filter
def photo_accept(accept: str) -> bool:
    """Vrai quand un champ de fichier n'accepte que des images : sa tuile parle de photos.

    Tuile des fichiers et des photos, D-367."""
    kinds = [kind.strip() for kind in (accept or "").split(",") if kind.strip()]
    return bool(kinds) and all(kind.startswith("image/") for kind in kinds)
