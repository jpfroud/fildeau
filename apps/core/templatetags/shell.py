"""Petits filtres de l'enveloppe des pages (look « Noir Premium », docs/design)."""

from datetime import timedelta
from urllib.parse import urlsplit

from django import template
from django.conf import settings
from django.contrib.messages import INFO, SUCCESS
from django.urls import resolve, reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.html import format_html, format_html_join

from apps.core import follow_up
from apps.core.back import back_to
from apps.core.bexio_page import NEW_INVOICE_URL
from apps.core.messages_place import insert_after_head
from apps.core.sections import (
    COUNTED_AS,
    FOLLOWS_BACK,
    SECTION_NAMES,
    TAB_ALERTS,
    TAB_COUNTS,
    TABS,
    section_of,
    tab_named,
)
from apps.core.templatetags.french import count_text

register = template.Library()

# Onglets d'une rubrique qui se lisent tous à la fois au téléphone, deux rangées au plus (D-406).
MAX_TABS_IN_VIEW = 5


@register.simple_tag
def new_invoice_url() -> str:
    """Page « Nouvelle facture » de bexio (D-865)."""
    return NEW_INVOICE_URL


@register.simple_tag
def is_preprod() -> bool:
    return settings.PREPROD


@register.simple_tag
def preprod_title() -> str:
    """Début du titre de l'onglet en préproduction (D-862)."""
    return "PRÉPRODUCTION · " if settings.PREPROD else ""


@register.simple_tag
def preprod_mark():
    """Préproduction : bandeau et cadre orange sur chaque page, pour ne jamais la prendre pour la
    vraie application (D-862, demande de JP). Rien en production, où cette balise est vide ; sans
    contexte, pour la page d'erreur aussi."""
    if not settings.PREPROD:
        return ""
    return format_html(
        '<div class="preprod-frame" aria-hidden="true"></div>'
        '<p class="preprod-band" role="note"><strong>{}</strong> <span>{}</span></p>',
        "PRÉPRODUCTION",
        "Version d'essai, données fictives. N'y saisissez rien de réel.",
    )


@register.simple_tag(takes_context=True)
def nav_section(context) -> str:
    """Rubrique du menu ouverte pour la page affichée (apps.core.sections, D-144) ; celle d'où l'on
    vient pour « Nouvelle intervention » (R05-11)."""
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    if match is not None and match.view_name in FOLLOWS_BACK:
        path, _label = back_to(request, "", "")
        left = section_of(resolve(urlsplit(path).path)) if path else ""
        if left:
            return left
    return section_of(match)


def _opens(user, tab) -> bool:
    """Le rôle peut ouvrir l'onglet, et son réglage, s'il en a un, est posé."""
    return user.allows(tab.policy) and (
        not tab.setting or bool(getattr(settings, tab.setting, False))
    )


@register.simple_tag(takes_context=True)
def tab_url(context, section: str, label: str) -> str:
    """Adresse de l'onglet ``label`` d'une rubrique pour qui peut l'ouvrir, vide sinon : une carte
    vide mène à « Import » ou à « Coût horaire » (recette, P50-9) sans nommer la route d'une autre
    app (tests/test_boundaries.py)."""
    user = getattr(context.get("request"), "user", None)
    if not getattr(user, "is_office", False):
        return ""
    tab = tab_named(section, label)
    return reverse(tab.view) if _opens(user, tab) else ""


@register.inclusion_tag("core/_section_tabs.html", takes_context=True)
def section_tabs(context) -> dict:
    """Onglets de la rubrique de la page (D-144), au bureau seulement ; l'onglet ouvert marqué.

    Un onglet de TAB_COUNTS porte son nombre (« Bons reçus (3) », spec 009, D-175), lu dans le
    contexte : core n'importe pas les apps qui le calculent. Celui d'un onglet de TAB_ALERTS
    est une pastille rouge (« À reprogrammer », lot F5, D-220), lue « (3) » de même. Un onglet
    dont le rôle ne peut pas ouvrir la page n'est pas montré (lot F15, D-345). Plus de
    MAX_TABS_IN_VIEW onglets : au téléphone, une ligne au nom de la page ouverte les déplie
    (« Paramètres », « Tableaux » ; D-406).
    """
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)
    section = section_of(match)
    if match is None or not getattr(user, "is_office", False) or section not in TABS:
        return {"tabs": ()}
    tabs = []
    opened = ""
    for tab in TABS[section]:
        if not _opens(user, tab):
            continue
        count = context.get(TAB_COUNTS.get(tab.view, ""))
        current = match.view_name in (tab.view, *tab.also)
        opened = tab.label if current else opened
        if tab.view in TAB_ALERTS:
            tabs.append((reverse(tab.view), tab.label, current, count or 0))
            continue
        label = f"{tab.label} ({count_text(count)})" if count else tab.label
        tabs.append((reverse(tab.view), label, current, 0))
    return {
        "tabs": tabs,
        "label": SECTION_NAMES[section],
        "opened": opened,
        "folded": len(tabs) > MAX_TABS_IN_VIEW,
        "counted": COUNTED_AS.get(section, "pages"),
    }


@register.filter
def account_mark(user) -> str:
    """Marque opaque du compte, la même à chaque connexion : une saisie gardée à la fin d'une
    session ne revient qu'à ce compte (core/send_check.js ; liste C2, R58-5, D-662)."""
    if not getattr(user, "is_authenticated", False):
        return ""
    return salted_hmac("apps.core.kept", str(user.pk), algorithm="sha256").hexdigest()[:16]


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


class MessagesAfterHeadNode(template.Node):
    """Contenu de la page, ses messages juste après l'en-tête (defauts.md F8 et G12, D-365), et
    après un enregistrement la suite que propose une app du dessus (D-721)."""

    child_nodelists = ("nodelist",)

    def __init__(self, nodelist):
        self.nodelist = nodelist

    def render(self, context) -> str:
        content = self.nodelist.render(context)
        messages = list(context.get("messages") or ())
        if not messages:
            return content
        items = format_html_join(
            "",
            '<li class="message {}">{}</li>',
            # Le texte du message, comme {{ message }} : gardé s'il a été marqué sûr (le lien du
            # rappel de la double authentification), échappé sinon.
            ((getattr(message, "tags", ""), str(message)) for message in messages),
        )
        block = format_html('<div role="status"><ul class="messages">{}</ul></div>', items)
        request = context.get("request")
        if request is not None and any(message.level in (SUCCESS, INFO) for message in messages):
            block += follow_up.after_saving(request)
        # Le rendu d'un nœud est repris tel quel par le gabarit : le contenu est déjà échappé par
        # ses gabarits, le bloc par format_html.
        return insert_after_head(content, block)


@register.tag
def messages_after_head(parser, token):
    """``{% messages_after_head %}…{% endmessages_after_head %}`` : les messages après un
    enregistrement se lisent juste après l'en-tête du contenu (retour, titre, date)."""
    nodelist = parser.parse(("endmessages_after_head",))
    parser.delete_first_token()
    return MessagesAfterHeadNode(nodelist)
