"""Les personnes d'une page (spec 002, FR-011 ; D-547)."""

from django import template
from django.utils.html import format_html

from apps.accounts.initials import team_initials

register = template.Library()

# Au-delà, une pastille s'écrit plus petit : « MDub » touchait le bord de son cadre rond.
FULL_SIZE = 3


@register.filter
def framed(mark) -> str:
    """Une pastille dans son rond : plus de trois signes, écrits plus petit."""
    return format_html("<small>{}</small>", mark) if len(mark) > FULL_SIZE else mark


@register.simple_tag(takes_context=True)
def person_initials(context, person) -> str:
    """Pastille d'un collègue, la même que sur les autres pages ; l'équipe se lit une fois par
    page. Sa propre pastille, en haut de l'écran et dans « Profil » : ``user|initials``."""
    request = context.get("request")
    team = getattr(request, "team_initials", None)
    if team is None:
        team = team_initials()
        if request is not None:
            request.team_initials = team
    return framed(team[person.pk])
