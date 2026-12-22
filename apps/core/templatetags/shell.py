"""Petits filtres de l'enveloppe des pages (look « Noir Premium », docs/design)."""

from datetime import timedelta

from django import template
from django.urls import reverse
from django.utils import timezone

from apps.core.sections import SECTION_NAMES, TAB_ALERTS, TAB_COUNTS, TABS, section_of

register = template.Library()


@register.simple_tag(takes_context=True)
def nav_section(context) -> str:
    """Rubrique du menu ouverte pour la page affichée (apps.core.sections, D-144)."""
    request = context.get("request")
    return section_of(getattr(request, "resolver_match", None))


@register.inclusion_tag("core/_section_tabs.html", takes_context=True)
def section_tabs(context) -> dict:
    """Onglets de la rubrique de la page (D-144), au bureau seulement ; l'onglet ouvert marqué.

    Un onglet de TAB_COUNTS porte son nombre (« Bons reçus (3) », spec 009, D-175), lu dans le
    contexte : core n'importe pas les apps qui le calculent. Celui d'un onglet de TAB_ALERTS
    est une pastille rouge (« À reprogrammer », lot F5, D-220), lue « (3) » de même. Un onglet
    dont le rôle ne peut pas ouvrir la page n'est pas montré (lot F15, D-345).
    """
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)
    section = section_of(match)
    if match is None or not getattr(user, "is_office", False) or section not in TABS:
        return {"tabs": ()}
    tabs = []
    for tab in TABS[section]:
        if not user.allows(tab.policy):
            continue
        count = context.get(TAB_COUNTS.get(tab.view, ""))
        current = match.view_name in (tab.view, *tab.also)
        if tab.view in TAB_ALERTS:
            tabs.append((reverse(tab.view), tab.label, current, count or 0))
            continue
        label = f"{tab.label} ({count})" if count else tab.label
        tabs.append((reverse(tab.view), label, current, 0))
    return {"tabs": tabs, "label": SECTION_NAMES[section]}


@register.filter
def initials(user) -> str:
    """Initiales de la pastille du compte : prénom et nom, sinon l'identifiant."""
    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first or last:
        return f"{first[:1]}{last[:1]}".upper()
    return (getattr(user, "username", "") or "?")[:2].upper()


@register.filter
def day_and_time(value) -> str:
    """Moment d'un événement écrit comme au tableau de bord (N-F6) : « aujourd'hui – 14:23 »,
    « hier – 16:32 », sinon « 12.12.2026 – 14:21 ». Vide sans date."""
    if not value:
        return ""
    local = timezone.localtime(value)
    today = timezone.localdate()
    if local.date() == today:
        day = "aujourd'hui"
    elif local.date() == today - timedelta(days=1):
        day = "hier"
    else:
        day = f"{local:%d.%m.%Y}"
    return f"{day} – {local:%H:%M}"
