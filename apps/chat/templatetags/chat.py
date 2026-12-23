import re
import unicodedata
from datetime import timedelta

from django import template
from django.utils import timezone
from django.utils.html import format_html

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


# Fin d'un nom de fichier toujours lisible : quelques lettres et l'extension (R40-5), comme chat.js.
NAME_END = 8


@register.simple_tag
def file_name(name) -> str:
    """Nom d'un fichier sur une seule ligne, coupé au milieu s'il est trop long pour la place : le
    début et la fin (« Plan des colonnes…ce C.pdf ») se lisent ; le nom entier au survol et pour un
    lecteur d'écran. Un accent écrit à part (fichiers d'un Mac) reste avec sa lettre."""
    text = unicodedata.normalize("NFC", str(name or ""))
    cut = max(0, len(text) - NAME_END)
    return format_html(
        '<span class="chat-doc-name" title="{0}"><span class="visually-hidden">{0}</span>'
        '<span class="chat-doc-start" aria-hidden="true">{1}</span>'
        '<span class="chat-doc-end" aria-hidden="true">{2}</span></span>',
        text,
        text[:cut],
        text[cut:],
    )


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
