from .models import normalize_username


def axes_username(request, credentials) -> str:
    """Identifiant compté par django-axes, normalisé comme à la connexion (minuscules)."""
    if credentials and credentials.get("username"):
        return normalize_username(credentials["username"])
    post = getattr(request, "POST", None)
    if post is not None:
        return normalize_username(post.get("username"))
    return ""
