"""Requêtes « passives » : elles lisent la session sans compter comme une utilisation (R17).

Avec ``SESSION_SAVE_EVERY_REQUEST``, chaque requête repousse l'expiration de la session (7 jours
sans utilisation). La relecture de la pastille des notifications, toutes les 60 s sur une page
visible, garderait ainsi ouverte la session d'un poste laissé allumé jusqu'à la limite absolue
de 30 jours (TM-022). Une vue marque sa requête passive ; l'intergiciel de session du projet
(``middleware.SessionMiddleware``) ne l'enregistre alors pas, ni en base ni dans le cookie,
tant que rien n'a changé dans la session.

Une vue décorée par ``passive_view`` est connue comme passive dès ``process_view``, avant
qu'elle tourne : le rappel du jour de la double authentification attend alors une vraie page,
car il écrirait dans la session, qui serait prolongée.
"""

from functools import wraps

PASSIVE = "_fildeau_passive_session"
PASSIVE_VIEW = "passive_session"


def passive(request) -> None:
    """Marque la requête : sa réponse ne prolonge pas la session."""
    setattr(request, PASSIVE, True)


def is_passive(request) -> bool:
    return getattr(request, PASSIVE, False) is True


def passive_view(view):
    """Décorateur d'une vue dont chaque requête est passive (la pastille de la cloche)."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        passive(request)
        return view(request, *args, **kwargs)

    setattr(wrapped, PASSIVE_VIEW, True)
    return wrapped


def is_passive_view(view_func) -> bool:
    return getattr(view_func, PASSIVE_VIEW, False) is True
