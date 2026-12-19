from datetime import timedelta

from django import template
from django.utils import timezone

from apps.chat.text import linkify
from apps.interventions.colors import short_name

register = template.Library()

register.filter("linkify", linkify)
register.filter("short", short_name)


@register.filter
def group_initials(name) -> str:
    """Pastille d'un groupe : initiales des deux premiers mots (« Chantier Rive » : « CR »)."""
    words = [word for word in str(name or "").split() if word[:1].isalnum()]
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
