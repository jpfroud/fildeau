import re
from datetime import timedelta

from django import template
from django.utils import timezone

from apps.chat.text import linkify
from apps.interventions.colors import short_name

register = template.Library()

register.filter("linkify", linkify)
register.filter("short", short_name)


# Nom d'un groupe de chantier, « numéro · nom du chantier » (D-308) : « CH-2026-003 · Villa ».
WORKSITE_NAME = re.compile(r"^(?P<number>[A-Z]{1,4}-\d{4}-\d{2,}) · (?P<name>\S.*)$")


def split_name(name) -> tuple[str, str]:
    """(nom, numéro) d'un groupe : le nom du chantier d'abord, son numéro à part (relecture du
    vrai Safari d'iPhone, R-6) ; un autre nom reste entier, sans numéro."""
    text = str(name or "")
    found = WORKSITE_NAME.match(text)
    return (found["name"], found["number"]) if found else (text, "")


@register.filter
def group_title(name) -> str:
    return split_name(name)[0]


@register.filter
def group_number(name) -> str:
    return split_name(name)[1]


@register.filter
def group_initials(name) -> str:
    """Pastille d'un groupe : initiales des deux premiers mots du nom (« Chantier Rive » : « CR »),
    jamais du numéro d'un chantier (R-66)."""
    words = [word for word in split_name(name)[0].split() if word[:1].isalnum()]
    if not words:
        return "#"
    if len(words) == 1:
        return words[0][:2].upper()
    return f"{words[0][0]}{words[1][0]}".upper()


@register.filter
def chat_when(moment) -> str:
    """Heure de la liste des groupes : « 14:05 » aujourd'hui, « Hier », sinon « 12.12 »."""
    if not moment:
        return ""
    local = timezone.localtime(moment)
    today = timezone.localdate()
    if local.date() == today:
        return local.strftime("%H:%M")
    if local.date() == today - timedelta(days=1):
        return "Hier"
    if local.year == today.year:
        return local.strftime("%d.%m")
    return local.strftime("%d.%m.%Y")
