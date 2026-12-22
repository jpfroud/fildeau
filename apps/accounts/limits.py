"""Limites de connexion au-delà du couple compte + adresse (T111, revue de sécurité M1).

django-axes refuse déjà un compte depuis une adresse après 5 échecs, pendant 15 minutes.
Deux limites plus larges s'y ajoutent, comptées sur les mêmes tentatives (table d'axes,
échecs des 15 dernières minutes) :

- par compte, toutes adresses confondues : attaque répartie sur de nombreuses adresses ;
- par adresse, tous comptes confondus, avec un seuil élevé : le bureau partage sans doute
  une seule adresse publique.

Au-delà, la connexion est refusée sans vérifier le mot de passe, pendant 15 minutes au plus
(``lockout``) : un ralentissement, jamais un blocage définitif. Un essai refusé, par l'une des
trois limites, n'est pas compté comme un échec de plus (D-712). Un navigateur où le
compte s'est déjà connecté (cookie d'appareil signé) échappe à ces deux limites : un
attaquant ne peut pas empêcher la personne de se connecter depuis ses appareils habituels.
Ce cookie ne vaut plus après une fermeture des sessions ou une réinitialisation du mot de
passe par la Direction (``sessions_revoked_at``).

Limites connues : un cookie d'appareil copié depuis le navigateur rend à son détenteur la
seule limite d'axes pour ce compte (5 échecs par adresse) ; il est signé, HttpOnly, envoyé
à la seule page de connexion et expire après 90 jours. Le comptage n'est pas atomique : des
essais simultanés peuvent dépasser un seuil d'autant de requêtes que le serveur en traite
à la fois (24), une fois par période.
"""

from datetime import UTC, datetime, timedelta

from axes.handlers.database import AxesDatabaseHandler
from axes.signals import user_locked_out
from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from apps.core.http import client_network

from . import lockout
from .models import User, normalize_username

DEVICE_COOKIE = "fildeau_appareil"
DEVICE_SALT = "apps.accounts.limits.device"
# Un poste partagé au bureau peut servir à plusieurs comptes.
MAX_ACCOUNTS_PER_DEVICE = 5
_LIMITED = "fildeau_login_limited"


def read_signed_entries(request, cookie: str, salt: str, max_age: timedelta) -> dict[int, float]:
    """Liste signée ``[[compte, date], ...]`` d'un cookie : {identifiant interne: date}.

    Partagée par le cookie d'appareil connu (ici) et celui de l'appareil reconnu de la double
    authentification (``two_factor``) : même forme, sel et durée propres à chacun.
    """
    value = request.COOKIES.get(cookie)
    if not value:
        return {}
    try:
        entries = signing.loads(value, salt=salt, max_age=max_age)
    except signing.BadSignature:
        return {}
    found: dict[int, float] = {}
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, list) and len(entry) == 2:
                pk, at = entry
                if isinstance(pk, int) and isinstance(at, int | float):
                    found[pk] = float(at)
    return found


def write_signed_entries(
    request, response, user, *, cookie: str, salt: str, max_age: timedelta
) -> None:
    """Met le compte en tête de la liste signée du navigateur (5 comptes au plus).

    Cookie signé, envoyé à la seule page de connexion et à ses sous-pages ; il ne contient
    que des identifiants internes de comptes et des dates.
    """
    now = timezone.now()
    oldest = (now - max_age).timestamp()
    others = [
        [pk, at]
        for pk, at in read_signed_entries(request, cookie, salt, max_age).items()
        if pk != user.pk and at > oldest
    ]
    entries = [[user.pk, now.timestamp()], *others][:MAX_ACCOUNTS_PER_DEVICE]
    response.set_cookie(
        cookie,
        signing.dumps(entries, salt=salt),
        max_age=int(max_age.total_seconds()),
        path=reverse("accounts:login"),
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="Lax",
    )


def known_accounts(request) -> dict[int, float]:
    """Comptes déjà connectés depuis ce navigateur : {identifiant interne: date de connexion}."""
    return read_signed_entries(request, DEVICE_COOKIE, DEVICE_SALT, settings.LOGIN_DEVICE_AGE)


def is_known_device(request, user) -> bool:
    """Ce navigateur a servi à une connexion réussie du compte, encore valable."""
    connected = known_accounts(request).get(user.pk)
    if connected is None:
        return False
    connected_at = datetime.fromtimestamp(connected, tz=UTC)
    if timezone.now() - connected_at > settings.LOGIN_DEVICE_AGE:
        return False
    revoked_at = user.sessions_revoked_at
    return revoked_at is None or connected_at > revoked_at


def remember_device(request, response, user) -> None:
    """Note sur ce navigateur que le compte vient de s'y connecter (connexion complète)."""
    write_signed_entries(
        request,
        response,
        user,
        cookie=DEVICE_COOKIE,
        salt=DEVICE_SALT,
        max_age=settings.LOGIN_DEVICE_AGE,
    )


def blocked_until(request, username: str) -> datetime | None:
    """Fin du blocage de ce compte pour cette requête, de la plus tardive des trois limites ;
    ``None`` sans blocage. Un compte qui n'existe pas suit les mêmes règles."""
    user = User.objects.filter(username=username, is_active=True).first()
    known = user is not None and is_known_device(request, user)
    return lockout.of_attempt(username, client_network(request), known_device=known)


def limited_until(request) -> datetime | None:
    """Fin du blocage quand une des deux limites a refusé l'essai de cette requête."""
    return getattr(request, _LIMITED, None)


class LoginLimitsBackend:
    """Placé entre django-axes et ModelBackend : refuse avant toute vérification du mot de passe.

    Sans ``get_user`` : ce module n'authentifie jamais lui-même, aucune session n'en dépend.
    Le refus passe par le signal d'échec de Django : le journal de sécurité le note, comme un
    blocage d'axes, et ``LoginHandler`` ne le compte pas.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is None or not username:
            return None
        username = normalize_username(username)
        until = blocked_until(request, username)
        if until is None:
            return None
        setattr(request, _LIMITED, until)
        user_locked_out.send(
            sender=__name__,
            request=request,
            username=username,
            ip_address=client_network(request),
        )
        raise PermissionDenied


class LoginHandler(AxesDatabaseHandler):
    """django-axes, sauf qu'un essai refusé par une des deux limites n'est pas un échec de plus
    (D-712) ; pour la sienne, ``AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT`` le dit déjà."""

    def user_login_failed(self, sender, credentials, request=None, **kwargs):
        if request is None or limited_until(request) is None:
            super().user_login_failed(sender, credentials, request, **kwargs)
