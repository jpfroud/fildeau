"""Nom et logo de l'entreprise en tête des pages (FR-052).

Seulement pour une personne connectée : la page de connexion reste neutre et n'indique pas
à qui appartient le site.
"""

from .site_settings import current_settings


def site(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"site_settings": current_settings()}
