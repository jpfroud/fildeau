"""Liste fermée des pages ouvertes au sous-traitant (lot F11 ; R3, R4, D-306, FR-019, FR-020).

Refus par défaut : pour un sous-traitant connecté, toute route absente de
``OPEN_TO_SUBCONTRACTORS`` répond 403, en GET, HEAD et POST, y compris les routes des lots
futurs ; ``home`` mène à son accueil ; les vues publiques passent. Toute réponse 404 qui lui est
faite devient la même page 403 (adresse inconnue, objet absent, objet qui n'est pas l'un des
siens), sauf la redirection vers l'adresse avec barre oblique (``CommonMiddleware``) : rien
n'est révélé. La règle de l'objet est celle de la vue, la seule ; l'intergiciel ne lit rien
dans la base (contracts/routes.md, « Pages ouvertes au sous-traitant »).
"""

from django.core.exceptions import PermissionDenied
from django.middleware.common import CommonMiddleware
from django.shortcuts import redirect

from apps.core.policies import PUBLIC

# Routes ouvertes, par leur nom ; chacune garde sa politique et sa règle de l'objet.
OPEN_TO_SUBCONTRACTORS = frozenset(
    {
        # Son compte : aucun objet.
        "accounts:logout",
        "accounts:password_change",
        "accounts:profile",
        "accounts:two_factor",
        "accounts:two_factor_replace",
        "accounts:two_factor_recovery_codes",
        # Son accueil et le logo de l'en-tête.
        "subcontractors:home",
        "site_logo",
        # Ses chantiers (chantier, photo, observation ou document parmi les siens).
        "worksites:list",
        "worksites:detail",
        "worksites:photo_add",
        "worksites:observation_add",
        "worksites:photo",
        "worksites:photo_open",  # la même, en grand (D-679)
        "worksites:photo_thumb",
        "worksites:photo_remove",
        "worksites:observation_remove",
        "worksites:document_file",
        # Document envoyé par l'équipe de son étape (lot L5, rang 17, D-488).
        "worksites:document_send",
        "worksites:step_announce",
        # Ses groupes (membre du groupe ; messages depuis son arrivée).
        "chat:groups",
        "chat:conversation",
        "chat:poll",
        "chat:older",
        "chat:send",
        "chat:away",
        "chat:mute",
        "chat:retract",
        "chat:thumbs_up",  # pouce (lot L7, D-511)
        "chat:members",
        "chat:file",
        "chat:photo_open",  # une photo du groupe, en grand (D-679)
        "chat:thumb",
        # Sa cloche et ses appareils.
        "notifications:list",
        "notifications:bell",
        "notifications:read_all",
        "notifications:devices",
        "notifications:subscribe",
        "notifications:open",
        "notifications:test",
        "notifications:remove",
    }
)


def _subcontractor(request):
    """Le sous-traitant connecté de cette requête, ou ``None`` (aucune lecture de plus)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not getattr(user, "is_subcontractor", False):
        return None
    return user


class SubcontractorScopeMiddleware:
    """Placé après ``TwoFactorPolicyMiddleware`` : le mot de passe provisoire, puis
    l'activation de la double authentification passent avant la liste fermée."""

    def __init__(self, get_response):
        self.get_response = get_response
        self._common = CommonMiddleware(get_response)

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code != 404:
            return response
        user = _subcontractor(request)
        if user is None or not user.access_open():
            return response
        if self._common.should_redirect_with_slash(request):
            return response  # CommonMiddleware en fait la redirection vers l'adresse avec « / »
        # Même page que pour une route fermée ou l'objet d'un autre (handler403).
        raise PermissionDenied

    def process_view(self, request, view_func, view_args, view_kwargs):
        if _subcontractor(request) is None:
            return None
        if getattr(view_func, "access_policy", None) == PUBLIC:
            return None
        name = request.resolver_match.view_name
        if name == "home":
            return redirect("subcontractors:home")
        if name in OPEN_TO_SUBCONTRACTORS:
            return None
        raise PermissionDenied
