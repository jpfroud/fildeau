"""Filtres disponibles partout (réglage ``builtins`` des gabarits) : rien à charger."""

import re

from django import template
from django.template.defaultfilters import pluralize as pluralize_of_django

register = template.Library()
WHOLE = re.compile(r"-?[0-9]+")


@register.filter
def count_text(value) -> str:
    """« 1'135 », « 25'000 » : un nombre de choses se lit d'un coup, l'apostrophe entre les milliers
    comme dans un montant (recette R22-9, D-799) ; vide sans nombre. La seule écriture d'un compte :
    listes, tuiles, onglets, tableaux. Lu par son texte : le compte d'un onglet n'est calculé que
    s'il s'affiche, et une valeur qui n'est pas un nombre entier revient telle quelle."""
    text = "" if value is None else str(value)
    return f"{int(text):,}".replace(",", "'") if WHOLE.fullmatch(text) else text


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
