"""Petits filtres de l'enveloppe des pages (look « Noir Premium », docs/design)."""

from django import template
from django.urls import reverse

from apps.core.sections import SECTION_NAMES, TABS, section_of

register = template.Library()


@register.simple_tag(takes_context=True)
def nav_section(context) -> str:
    """Rubrique du menu ouverte pour la page affichée (apps.core.sections, D-144)."""
    request = context.get("request")
    return section_of(getattr(request, "resolver_match", None))


@register.inclusion_tag("core/_section_tabs.html", takes_context=True)
def section_tabs(context) -> dict:
    """Onglets de la rubrique de la page (D-144), au bureau seulement ; l'onglet ouvert marqué."""
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)
    section = section_of(match)
    if match is None or not getattr(user, "is_office", False) or section not in TABS:
        return {"tabs": ()}
    tabs = [(reverse(tab.view), tab.label, tab.view == match.view_name) for tab in TABS[section]]
    return {"tabs": tabs, "label": SECTION_NAMES[section]}


@register.filter
def initials(user) -> str:
    """Initiales de la pastille du compte : prénom et nom, sinon l'identifiant."""
    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first or last:
        return f"{first[:1]}{last[:1]}".upper()
    return (getattr(user, "username", "") or "?")[:2].upper()
