"""Les personnes d'une page (spec 002, FR-011 ; D-547)."""

from django import template

from apps.accounts.initials import team_initials

register = template.Library()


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
    return team[person.pk]
