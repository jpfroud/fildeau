"""Politique d'accès déclarée sur chaque vue (contracts/routes.md).

L'accès est refusé par défaut : LoginRequiredMiddleware redirige toute personne non
connectée, sauf vers les vues publiques. Les rôles sont vérifiés côté serveur par
``user.allows(policy)`` (modèle accounts.User). Un test parcourt toutes les routes et
échoue si une vue n'a pas de politique déclarée.

« office_or_field » ne sert qu'à ouvrir une pièce jointe : le bureau, ou un intervenant ; la
requête filtrée par objet décide ensuite (un test le vérifie).
"""

from functools import wraps

from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import PermissionDenied

PUBLIC = "public"
POLICIES = frozenset({PUBLIC, "authenticated", "office", "direction", "field", "office_or_field"})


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
