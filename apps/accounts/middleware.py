from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.views import redirect_to_login
from django.contrib.sessions.middleware import SessionMiddleware as DjangoSessionMiddleware
from django.http import HttpResponse, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django_htmx.http import HttpResponseClientRedirect

from apps.core import unread_body
from apps.core.policies import PUBLIC, READS_ANONYMOUS_BODY

from . import sessions, two_factor
from .hashers import MAX_WAIT_SECONDS, TooBusyError

LOGIN_AT_KEY = "fildeau_login_at"
SESSION_ENDED = "Votre session a expiré. Reconnectez-vous."
# Un envoi arrêté par une page imposée le dit : rien n'est enregistré, et la saisie reste gardée
# (core/send_check.js lit ce message d'erreur, D-912).
NOT_SAVED = "Rien n'est enregistré : {first}, puis revenez à votre formulaire."
MAX_SESSION_AGE = timedelta(days=30)
# Avec le logo de l'en-tête : la page imposée le montre comme les autres (sinon, une image cassée).
PASSWORD_CHANGE_ALLOWED_VIEWS = frozenset(
    {"accounts:password_change", "accounts:logout", "site_logo"}
)
TWO_FACTOR_ALLOWED_VIEWS = PASSWORD_CHANGE_ALLOWED_VIEWS | {"accounts:two_factor"}


def _login_time(request) -> datetime | None:
    value = request.session.get(LOGIN_AT_KEY)
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC)
    except TypeError, ValueError, OverflowError:
        return None


class SessionMiddleware(DjangoSessionMiddleware):
    """Intergiciel de session de Django, sauf pour une requête passive (``sessions``, R17).

    Une requête passive dont la session n'a pas changé n'est ni enregistrée ni renvoyée dans
    le cookie : l'expiration reste celle de la dernière vraie page. Une session vidée (limite
    de 30 jours, révocation, déconnexion) ou modifiée suit la règle de Django.
    """

    def process_response(self, request, response):
        session = getattr(request, "session", None)
        if session is not None and sessions.is_passive(request):
            try:
                unchanged = not session.modified and not session.is_empty()
            except AttributeError:
                unchanged = False
            if unchanged:
                if session.accessed:
                    patch_vary_headers(response, ("Cookie",))
                return response
        return super().process_response(request, response)


class SessionPolicyMiddleware:
    """Refuse une session ouverte il y a plus de 30 jours ou avant ``sessions_revoked_at``,
    et celle d'un compte qui n'entre plus (``User.refusal``) : sous-traitant dont l'accès a pris
    fin (lot F11, D-303 : à la première requête après minuit, heure de Genève) ou mot de passe
    provisoire pas changé en 30 jours (D-556).

    Django refuse déjà la session d'un compte désactivé ou dont le mot de passe a changé, sans
    rien dire : elle est vidée ici aussi, et la page de connexion dit que la session est finie
    (R58-6, D-722). Pourquoi un compte est désactivé ne se dit qu'après son mot de passe.
    L'expiration après 7 jours sans utilisation est assurée par SESSION_COOKIE_AGE.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Lu avant ``request.user`` : Django vide lui-même la session d'un mot de passe changé.
        opened = SESSION_KEY in request.session
        ended = self._why(request) if opened else None
        if ended is not None:
            request.session.flush()
            request.user = AnonymousUser()
            messages.add_message(request, *ended)
        return self.get_response(request)

    @staticmethod
    def _why(request) -> tuple[int, str] | None:
        """Pourquoi la session de cette requête ne vaut plus (niveau et phrase) ; ``None`` si elle
        vaut encore."""
        user = request.user
        if not user.is_authenticated:
            return messages.INFO, SESSION_ENDED
        if refusal := user.refusal():
            return messages.ERROR, refusal
        login_at = _login_time(request)
        revoked_at = user.sessions_revoked_at
        too_old = login_at is None or timezone.now() - login_at > MAX_SESSION_AGE
        if too_old or (revoked_at is not None and login_at <= revoked_at):
            return messages.INFO, SESSION_ENDED
        return None


class AnonymousSubmissionMiddleware:
    """Un envoi sans compte est refusé sans être lu (D-550).

    L'adresse et la session suffisent pour décider : l'intergiciel passe avant
    ``CsrfViewMiddleware``, qui lit le formulaire pour son jeton. Seules les vues marquées
    ``reads_anonymous_body`` lisent un envoi sans compte : les pages de connexion, un court
    formulaire (413 au-delà), et la réception des traceurs, sans jeton, qui vérifie son secret
    puis borne elle-même ce qu'elle lit. Une autre page publique ne se demande qu'en lecture
    (405). La personne dont la session vient de finir arrive sur la page de connexion, qui la
    ramène ensuite à sa page ; un formulaire envoyé par HTMX y mène par l'en-tête HX-Redirect
    (D-040). L'envoi refusé est jeté par ``unread_body``.
    Un morceau de page demandé par HTMX suit le même chemin (R58-6) : la page de connexion ne
    s'écrit jamais dans une autre page, et ce qu'elle a à dire se lit une fois arrivé ; sauf au
    retour en arrière, où HTMX remplace la page entière et ne lit pas cet en-tête.
    ``LoginRequiredMiddleware`` reste la règle générale : tout le reste demande un compte.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        details = getattr(request, "htmx", None)
        htmx = bool(details) and not details.history_restore_request
        public = getattr(view_func, "access_policy", None) == PUBLIC
        reading = request.method in unread_body.SAFE_METHODS
        if request.user.is_authenticated or (reading and (public or not htmx)):
            return None
        if getattr(view_func, READS_ANONYMOUS_BODY, False):
            short = unread_body.announced(request) <= unread_body.ANONYMOUS_FORM
            if short or getattr(view_func, "csrf_exempt", False):
                return None
            return HttpResponse(status=413)
        if public:
            return HttpResponseNotAllowed(["GET"])
        response = redirect_to_login(self.sending_page(request))
        return HttpResponseClientRedirect(response.url) if htmx else response

    @staticmethod
    def sending_page(request) -> str:
        """Adresse, dans l'application, de la page d'où part l'envoi : beaucoup de formulaires
        partent vers une adresse qui ne s'ouvre pas. Celle de la demande si le navigateur ne dit
        rien ; la page d'un autre site est ignorée, ici comme à la connexion."""
        page = request.headers.get("HX-Current-URL") or request.headers.get("Referer", "")
        if not url_has_allowed_host_and_scheme(
            page, {request.get_host()}, require_https=request.is_secure()
        ):
            return request.get_full_path()
        return urlsplit(page)._replace(scheme="", netloc="", fragment="").geturl()


def _say_not_saved(request, view_func, first: str) -> None:
    """Ni pour une page demandée, ni pour un envoi que la personne n'a pas fait (vue passive)."""
    if request.method == "POST" and not sessions.is_passive_view(view_func):
        messages.error(request, NOT_SAVED.format(first=first))


class PasswordChangeRequiredMiddleware:
    """Impose le changement du mot de passe provisoire avant toute autre page (le logo de
    l'en-tête s'ouvre : la page imposée le porte)."""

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
        _say_not_saved(request, view_func, "changez d'abord votre mot de passe")
        return redirect("accounts:password_change")


class TwoFactorPolicyMiddleware:
    """Délai de la double authentification d'un compte du bureau (D-162, ``two_factor``).

    Ne concerne que les sessions ouvertes par mot de passe pendant le délai (repère de
    session) : le rappel reste à l'accueil jusqu'à l'activation (D-720 ; à la Direction, la
    première ligne de « À faire pour démarrer » en tient lieu, D-725), ailleurs il se lit une fois
    par jour au plus, jamais dans une réponse partielle ; passé la date limite et toujours sans
    application, seules l'activation, le changement de mot de passe, la déconnexion, le logo de
    l'en-tête et les pages publiques restent ouverts.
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
        # Ni dans une réponse partielle, ni pour une vue passive (pastille, R17) : le rappel
        # écrirait dans la session, qui serait prolongée ; la page suivante le fait. Ni avant le
        # changement d'un mot de passe provisoire, qui passe d'abord.
        quiet = htmx or sessions.is_passive_view(view_func) or user.must_change_password
        match = request.resolver_match
        name = match.view_name if match is not None else ""
        decision, deadline = two_factor.session_policy(
            request, can_remind=request.method == "GET" and not quiet, always=name == "home"
        )
        if decision == "remind":
            # L'accueil de la Direction le dit déjà, en tête de « À faire pour démarrer » (D-725).
            if name != "home" or not user.allows("direction"):
                messages.warning(request, two_factor.reminder_text(deadline))
            return None
        if decision != "restrict":
            return None
        if getattr(view_func, "access_policy", None) == "public" or (
            name in TWO_FACTOR_ALLOWED_VIEWS
        ):
            return None
        _say_not_saved(request, view_func, "activez d'abord la double authentification")
        if htmx:
            return HttpResponseClientRedirect(reverse("accounts:two_factor"))
        return redirect("accounts:two_factor")


class BusyMiddleware:
    """Trop de mots de passe à vérifier en même temps (D-880) : 503 et une page qui dit de
    réessayer. La transaction de la vue est déjà annulée : rien n'est compté ni enregistré."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, TooBusyError):
            return None
        response = render(request, "accounts/busy.html", status=503)
        response["Retry-After"] = str(MAX_WAIT_SECONDS)
        response["Cache-Control"] = "no-store"
        return response
