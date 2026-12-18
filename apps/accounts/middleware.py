from datetime import UTC, datetime, timedelta

from django.contrib import messages
from django.contrib.auth.models import AnonymousUser
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django_htmx.http import HttpResponseClientRedirect

from . import two_factor

LOGIN_AT_KEY = "fildeau_login_at"
MAX_SESSION_AGE = timedelta(days=30)
PASSWORD_CHANGE_ALLOWED_VIEWS = frozenset({"accounts:password_change", "accounts:logout"})
TWO_FACTOR_ALLOWED_VIEWS = frozenset(
    {"accounts:two_factor", "accounts:password_change", "accounts:logout"}
)


def _login_time(request) -> datetime | None:
    value = request.session.get(LOGIN_AT_KEY)
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except TypeError, ValueError, OverflowError:
        return None


class SessionPolicyMiddleware:
    """Refuse une session ouverte il y a plus de 30 jours ou avant ``sessions_revoked_at``.

    L'expiration après 7 jours sans utilisation est assurée par SESSION_COOKIE_AGE ;
    un compte désactivé est refusé par Django lui-même.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            login_at = _login_time(request)
            revoked_at = user.sessions_revoked_at
            too_old = login_at is None or timezone.now() - login_at > MAX_SESSION_AGE
            revoked = revoked_at is not None and (login_at is None or login_at <= revoked_at)
            if too_old or revoked:
                request.session.flush()
                request.user = AnonymousUser()
                messages.info(request, "Votre session a expiré. Reconnectez-vous.")
        return self.get_response(request)


class PasswordChangeRequiredMiddleware:
    """Impose le changement du mot de passe provisoire avant toute autre page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated or not user.must_change_password:
            return None
        if getattr(view_func, "access_policy", None) == "public":
            return None
        match = request.resolver_match
        if match is not None and match.view_name in PASSWORD_CHANGE_ALLOWED_VIEWS:
            return None
        return redirect("accounts:password_change")


class TwoFactorPolicyMiddleware:
    """Délai de la double authentification d'un compte du bureau (D-162, ``two_factor``).

    Ne concerne que les sessions ouvertes par mot de passe pendant le délai (repère de
    session) : rappel au plus une fois par jour, jamais dans une réponse partielle ; passé la
    date limite et toujours sans application, seules l'activation, le changement de mot de
    passe, la déconnexion et les pages publiques restent ouvertes.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        htmx = bool(getattr(request, "htmx", False))
        decision, deadline = two_factor.session_policy(
            request, can_remind=request.method == "GET" and not htmx
        )
        if decision == "remind":
            messages.warning(request, two_factor.reminder_text(deadline))
            return None
        if decision != "restrict":
            return None
        if getattr(view_func, "access_policy", None) == "public":
            return None
        match = request.resolver_match
        if match is not None and match.view_name in TWO_FACTOR_ALLOWED_VIEWS:
            return None
        if htmx:
            return HttpResponseClientRedirect(reverse("accounts:two_factor"))
        return redirect("accounts:two_factor")
