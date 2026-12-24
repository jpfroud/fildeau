"""Les personnes d'une page (spec 002, FR-011 ; D-547)."""

from django import template
from django.utils.html import format_html

from apps.accounts.initials import team_initials

register = template.Library()

# Au-delà, une pastille s'écrit plus petit : « MDub » touchait le bord de son cadre rond.
FULL_SIZE = 3


@register.filter
def framed(mark) -> str:
    """Une pastille dans son rond : trois signes (« DDr », « DT2 »), plus petits dans les petits
    ronds seulement (D-768) ; au-delà, plus petits partout."""
    if len(mark) > FULL_SIZE:
        return format_html("<small>{}</small>", mark)
    if len(mark) == FULL_SIZE:
        return format_html('<span class="three">{}</span>', mark)
    return mark


@register.simple_tag
def person_initials(person) -> str:
    """Pastille d'une personne, la même sur toutes les pages, et la sienne en haut de l'écran
    (D-768) ; l'équipe se lit une fois par page."""
    return framed(team_initials([person])[person.pk])
