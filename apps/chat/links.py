"""Groupes tenus par une autre app (celui d'un chantier, celui d'une entreprise) : ce que la page
des membres dit du sous-traitant qui y entre et en sort tout seul (R-67, lot L7). L'app qui tient
le groupe s'inscrit au démarrage ; ``chat`` n'importe rien d'elle (tests/test_boundaries.py)."""

from collections.abc import Callable

_REASONS: list[Callable[[object], str]] = []


def register(reason: Callable[[object], str]) -> None:
    """``reason(group)`` : « selon ses étapes », ou « » quand le groupe n'est pas le sien."""
    if reason not in _REASONS:
        _REASONS.append(reason)


def member_reason(group) -> str:
    """La raison donnée par l'app qui tient le groupe ; « » pour un groupe fait à la main."""
    for reason in _REASONS:
        if text := reason(group):
            return text
    return ""
