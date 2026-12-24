"""Retour d'une fiche à la page d'où l'on vient, filtres compris (N-G10).

Les listes d'interventions, la recherche, le planning, l'accueil et les fiches du répertoire
retiennent leur adresse complète (recherche, filtres, page) dans la session ; la fiche d'une
intervention et « Nouvelle intervention » y reviennent par « ‹ ». Seule une adresse de
l'application, relue par ``resolve``, est rendue (jamais de redirection ouverte) ; sans elle,
l'adresse par défaut de la page.
"""

from functools import wraps
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve

KEY = "back_to"


def remember(request, label: str) -> None:
    """Retient la page montrée et le texte de son retour (« Retour au suivi »)."""
    entry = {"path": request.get_full_path(), "label": label}
    if request.session.get(KEY) != entry:
        request.session[KEY] = entry


def remembered(label: str):
    """Décorateur d'une vue de liste : retient sa page quand elle s'affiche."""

    def decorate(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            response = view(request, *args, **kwargs)
            if response.status_code == 200:
                remember(request, label)
            return response

        return wrapper

    return decorate


def came_from(request, *names: str) -> str:
    """L'adresse retenue si c'est une de ces pages (« planning:week »…), sinon rien : ce qui est
    noté depuis le planning y ramène, à la même semaine ou au même jour (recette R25-4, D-830)."""
    path, _label = back_to(request, "", "")
    if path and resolve(urlsplit(path).path).view_name in names:
        return path
    return ""


def back_to(request, default_path: str, default_label: str) -> tuple[str, str]:
    """L'adresse et le texte du retour : la page retenue si c'est une page de l'application,
    sinon ceux donnés."""
    entry = request.session.get(KEY)
    if isinstance(entry, dict):
        path, label = str(entry.get("path", "")), str(entry.get("label", ""))
        if label and path.startswith("/") and not path.startswith("//") and "\\" not in path:
            try:
                resolve(urlsplit(path).path)
            except Resolver404:
                pass
            else:
                return path, label
    return default_path, default_label
