"""Journal de sécurité : connexions, déconnexions, échecs et blocages (FR-010).

Un échec sur un identifiant inconnu est noté « compte inconnu » : le texte saisi n'est
jamais enregistré (il peut s'agir d'un mot de passe tapé au mauvais endroit).
"""

from axes.signals import user_locked_out
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver
from django.utils import timezone

from apps.core.audit import record

from .middleware import LOGIN_AT_KEY
from .models import User, normalize_username

UNKNOWN_ACCOUNT = "compte inconnu"


def _account_reference(username) -> tuple[str, str]:
    """(identifiant interne du compte, mention) sans jamais conserver le texte saisi."""
    user = User.objects.filter(username=normalize_username(username)).only("pk").first()
    if user is None:
        return "", UNKNOWN_ACCOUNT
    return str(user.pk), ""


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    if request is not None and hasattr(request, "session"):
        request.session[LOGIN_AT_KEY] = timezone.now().timestamp()
    record("auth.login", actor=user, object_type="account", object_id=user.pk)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        record("auth.logout", actor=user, object_type="account", object_id=user.pk)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    object_id, note = _account_reference((credentials or {}).get("username"))
    record("auth.login_failed", object_type="account", object_id=object_id, new_value=note)


@receiver(user_locked_out)
def on_locked_out(sender, request, username, ip_address, **kwargs):
    object_id, note = _account_reference(username)
    record("auth.lockout", object_type="account", object_id=object_id, new_value=note)
