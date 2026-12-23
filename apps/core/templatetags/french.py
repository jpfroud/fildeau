"""Filtre de Django remplacé partout (réglage ``builtins`` des gabarits) : rien à charger."""

from django import template
from django.template.defaultfilters import pluralize as pluralize_of_django

register = template.Library()


@register.filter(is_safe=False)
def pluralize(value, arg="s") -> str:
    """« 0 article », « 1 article », « 2 articles » : en français, le pluriel commence à deux
    (recette, P50-11, D-770) ; Django l'écrit aussi pour zéro. Même usage que le sien."""
    try:
        single = abs(float(value)) < 2
    except TypeError, ValueError:
        try:
            single = len(value) < 2
        except TypeError:
            single = False
    return pluralize_of_django(1 if single else value, arg)
