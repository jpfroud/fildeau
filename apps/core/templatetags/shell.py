"""Petits filtres de l'enveloppe des pages (look « Noir Premium », docs/design)."""

from django import template

register = template.Library()


@register.filter
def initials(user) -> str:
    """Initiales de la pastille du compte : prénom et nom, sinon l'identifiant."""
    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first or last:
        return f"{first[:1]}{last[:1]}".upper()
    return (getattr(user, "username", "") or "?")[:2].upper()
