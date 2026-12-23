"""Politique d'accès déclarée sur chaque vue (contracts/routes.md).

L'accès est refusé par défaut : LoginRequiredMiddleware redirige toute personne non
connectée, sauf vers les vues publiques. Les rôles sont vérifiés côté serveur par
``user.allows(policy)`` (modèle accounts.User). Un test parcourt toutes les routes et
échoue si une vue n'a pas de politique déclarée.

« office_or_field » ne sert qu'à ouvrir une pièce jointe : le bureau, ou un intervenant ; la
requête filtrée par objet décide ensuite (un test le vérifie).

Lot F11 (D-306) : « worksite » ouvre les fichiers des chantiers au bureau, au terrain et au
sous-traitant dont l'accès court (la vue décide ensuite par l'objet) ; « subcontractor »
n'ouvre que les pages du sous-traitant. Un sous-traitant n'a que celles-ci et
« authenticated », et rien du tout une fois son accès terminé (``User.allows``).
"""

from functools import wraps

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed

PUBLIC = "public"
POLICIES = frozenset(
    {
        PUBLIC,
        "authenticated",
        "office",
        "direction",
        "field",
        "office_or_field",
        "worksite",
        "subcontractor",
    }
)


def access_policy(policy: str):
    if policy not in POLICIES:
        raise ValueError(f"Politique d'accès inconnue : {policy}")

    def decorator(view):
        if policy == PUBLIC:
            wrapped = login_not_required(view)
        else:

            @wraps(view)
            def wrapped(request, *args, **kwargs):
                user = request.user
                if not user.is_authenticated or not user.allows(policy):
                    raise PermissionDenied
                return view(request, *args, **kwargs)

        wrapped.access_policy = policy
        return wrapped

    return decorator


public_view = access_policy(PUBLIC)

READS_ANONYMOUS_BODY = "reads_anonymous_body"


def reads_anonymous_body(view):
    """Vue publique qui lit le contenu d'une requête sans compte (D-550) : à poser en dernier,
    au-dessus de ``public_view``. Toutes les autres répondent sans lire un envoi sans compte
    (``apps.accounts.middleware.AnonymousSubmissionMiddleware``, qui dit aussi ses limites). La
    liste est tenue par ``tests/test_access_inventory.py``."""
    setattr(view, READS_ANONYMOUS_BODY, True)
    return view


def refuse_head(view):
    """405 à ``HEAD`` (T1, D-152) : pour une vue qui produit et journalise un fichier
    (exports), rien n'est fait pour une réponse que personne ne reçoit.
    ``HeadAsGetMiddleware`` laisse ``REQUEST_METHOD`` à ``HEAD``."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.META.get("REQUEST_METHOD", "").upper() == "HEAD":
            return HttpResponseNotAllowed(["GET"])
        return view(request, *args, **kwargs)

    return wrapped
