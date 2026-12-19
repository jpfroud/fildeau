"""Préproduction (spec 013) : règle des comptes fictifs, puis parcours essentiels (T021).

core n'importe aucune autre application (tests/test_boundaries.py) : les comptes sont lus par
get_user_model().
"""

from django.contrib.auth import get_user_model

# R8, FR-016 : un compte est fictif si son nom se termine par .demo, comme ceux des commandes
# seed_demo* ; toute autre fin (majuscules comprises) compte comme un compte réel.
FICTITIOUS_SUFFIX = ".demo"


def is_fictitious(username: str) -> bool:
    return username.endswith(FICTITIOUS_SUFFIX)


def account_counts() -> tuple[int, int]:
    """(nombre de comptes, nombre de comptes non fictifs), sans aucun nom."""
    users = get_user_model().objects
    field = get_user_model().USERNAME_FIELD
    total = users.count()
    fictitious = users.filter(**{f"{field}__endswith": FICTITIOUS_SUFFIX}).count()
    return total, total - fictitious
