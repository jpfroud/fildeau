"""La pastille et le nom court de chaque compte, les mêmes sur toutes les pages (spec 002, FR-011 ;
D-547, D-768)."""

import threading

from django.core.signals import request_started
from django.db.models.signals import post_save

from apps.core.initials import distinct_initials, distinct_short_names

from .models import User

# L'équipe se lit une fois par page (une conversation écrit des dizaines de noms) ; elle est relue
# à la page suivante, après un changement de compte et pour un compte qu'elle ne connaît pas.
_page = threading.local()


def _forget(**_signal) -> None:
    _page.team = None


request_started.connect(_forget, dispatch_uid="accounts.initials")
post_save.connect(_forget, sender=User, dispatch_uid="accounts.initials")


def _team(people) -> tuple[dict[int, str], dict[int, str]]:
    """Pastilles et noms courts de tous les comptes, désactivés et sous-traitants compris :
    calculés pour les seules personnes d'une page, ils changeaient de l'une à l'autre (« DT » dans
    une liste, « DT2 » au planning)."""
    team = getattr(_page, "team", None)
    if team is None or any(person.pk not in team[0] for person in people):
        accounts = list(User.objects.only("username", "first_name", "last_name"))
        team = _page.team = (distinct_initials(accounts), distinct_short_names(accounts))
    return team


def team_initials(people=()) -> dict[int, str]:
    """Initiales de chaque compte, distinctes de toutes les autres ; ``people`` : ceux qu'on va
    lire."""
    return _team(people)[0]


def short_name(person) -> str:
    """« Tom T. », le nom court des repères et des phrases ; une lettre de plus quand un autre
    compte s'écrirait pareil ; le nom du compte s'il n'y a rien d'autre."""
    return _team([person])[1][person.pk]
