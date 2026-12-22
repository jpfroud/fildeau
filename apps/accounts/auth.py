from django.core.exceptions import PermissionDenied

from .models import User, normalize_username


def axes_username(request, credentials) -> str:
    """Identifiant compté par django-axes, normalisé comme à la connexion (minuscules)."""
    if credentials and credentials.get("username"):
        return normalize_username(credentials["username"])
    post = getattr(request, "POST", None)
    if post is not None:
        return normalize_username(post.get("username"))
    return ""


class ClosedAccountBackend:
    """Compte désactivé (R58-6, D-722) : son mot de passe est vérifié ici, une fois, comme celui
    de tout autre compte l'est par Django, pour que la page de connexion dise à la personne
    pourquoi elle n'entre pas (``User.refusal``) : ``LoginForm`` la refuse alors. Mot de passe
    faux : la réponse et le décompte des essais sont ceux de tout le monde. Sans ``get_user``,
    comme ``limits.LoginLimitsBackend`` : aucune session n'en dépend."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or password is None:
            return None
        user = User.objects.filter(username=normalize_username(username), is_active=False).first()
        if user is None:
            return None
        if not user.check_password(password):
            raise PermissionDenied
        return user
