"""Double authentification (lot T2, spécification 008, décisions D-160 à D-169).

Seul module qui connaît les clés de session, le format des cookies, l'ordre des verrous,
le chiffrement et le journal de la double authentification : vues, middleware et commandes
passent par ses fonctions. L'attente après des essais faux est celle de ``waiting``.

Parcours de connexion::

    /connexion/ (mot de passe juste, limites T111 et django-axes inchangées)
       password_step(user)
       ├─ préproduction (données fictives) ──► login(), jamais de code (D-863)
       ├─ application active ── appareil reconnu ? ── oui ──► login()
       │                                           └─ non ──► attente (nouvelle clé de
       │                                                      session, 10 min) ──► /connexion/code/
       ├─ bureau sans application ── date limite vide ? ──► fixée (+7 jours, journal)
       │        ├─ date passée ──► refus (journal), aucune session ; pour la Direction dont
       │        │                  personne d'autre ne peut réinitialiser la double
       │        │                  authentification : login() limité à l'activation (D-720)
       │        └─ sinon ──► login() + repère « délai » + rappel
       └─ technicien sans application ──► login() (comme avant)

    /connexion/code/ ou /connexion/code-de-secours/
       attente valable ? (10 min, compte actif, mot de passe inchangé) ── non ──► /connexion/
       check_code (ligne verrouillée) : attente en cours → refus sans examen
       juste ──► complete_login() : login() (nouvelle clé), cookies, adresse demandée

Secrets : chiffrés par une clé dérivée (HKDF) de ``SECRET_KEY`` ; ``SECRET_KEY_FALLBACKS``
relit les anciens (rechiffrés au passage, ou tous par ``rekey``). Codes de secours : HMAC
salé avec une seconde clé dérivée. Rien de secret n'entre dans la session, les journaux ni
les adresses.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pyotp
from django.conf import settings
from django.contrib.auth import login as auth_login
from django.db import transaction
from django.http import HttpResponseRedirect
from django.shortcuts import resolve_url
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.debug import sensitive_variables
from pyotp.exceptions import OTPVerificationError

from apps.core import sealing
from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.core.site_settings import current_settings

from . import limits, waiting
from .models import RecoveryCode, Role, TwoFactor, User

# Rôles pour qui la double authentification est obligatoire (D-114, D-162) ; le
# sous-traitant dès sa première connexion (lot F11, D-307).
REQUIRED_ROLES = frozenset({Role.DIRECTION, Role.BUREAU, Role.SOUS_TRAITANT})

GRACE = timedelta(days=7)
# Délai d'activation propre à un rôle : aucun pour le sous-traitant, jamais refusé à la
# connexion pour autant ; sa session est limitée à l'activation dès sa première page (D-307).
GRACE_BY_ROLE = {Role.SOUS_TRAITANT: timedelta(0)}
PENDING_AGE = timedelta(minutes=10)
RECENT_CHECK = timedelta(minutes=15)
TRUST_AGE = timedelta(days=30)

# Réglages lus par toutes les applications (D-169).
DIGITS = 6
INTERVAL = 30
VALID_WINDOW = 1
SECRET_BYTES = 20

# Codes de secours (D-163) : sans 0, O, 1, I, L ni U.
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_LENGTH = 10
RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
RECOVERY_FEW = 2

TOTP = "totp"
RECOVERY = "recovery"

_SESSION_PENDING = "fildeau_2fa_pending"
_SESSION_DEADLINE = "fildeau_2fa_deadline"
_SESSION_CHECKED = "fildeau_2fa_checked_at"
_SESSION_SETUP = "fildeau_2fa_setup"
TRUST_COOKIE = "fildeau_2fa_appareil"
_TRUST_SALT = "apps.accounts.two_factor.trusted"
_TOTP_INFO = b"fildeau/two-factor/totp-secret/v1"
_RECOVERY_INFO = b"fildeau/two-factor/recovery-code/v1"


Unreadable = sealing.Unreadable


# --- Clés et chiffrement (D-161 ; scellement partagé avec bexio, revue RV6 du lot F13) ------

_derive = sealing.derive
_secret_keys = sealing.secret_keys


@sensitive_variables()
def _encrypt(plain: str) -> str:
    return sealing.seal(_TOTP_INFO, plain)


@sensitive_variables()
def _decrypt(token: str) -> tuple[str, bool]:
    """Le secret en clair, et vrai s'il a fallu une ancienne clé (à rechiffrer)."""
    return sealing.unseal(_TOTP_INFO, token)


@sensitive_variables()
def _code_digest(key: bytes, salt: str, code: str) -> str:
    return hmac.new(key, (salt + code).encode(), hashlib.sha256).hexdigest()


# --- Saisie --------------------------------------------------------------------------------


def normalize_totp(value) -> str | None:
    """Les 6 chiffres d'un code de l'application (espaces retirés), sinon ``None``."""
    cleaned = "".join(str(value or "").split())
    if len(cleaned) == DIGITS and cleaned.isascii() and cleaned.isdigit():
        return cleaned
    return None


def normalize_recovery_code(value) -> str | None:
    """Un code de secours sans tiret ni espace, en majuscules, sinon ``None``."""
    cleaned = "".join(str(value or "").split()).replace("-", "").upper()
    if len(cleaned) == RECOVERY_CODE_LENGTH and all(c in RECOVERY_ALPHABET for c in cleaned):
        return cleaned
    return None


def format_recovery_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def group_key(secret: str) -> str:
    """La clé à saisir à la main, par groupes de 4 caractères."""
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


# --- État d'un compte ----------------------------------------------------------------------


def is_required(user) -> bool:
    # Jamais en préproduction, qui n'a que des données fictives (D-863).
    return not settings.PREPROD and user.role in REQUIRED_ROLES


_STATE_CSS = {"active": "status--ok", "due": "status--warn", "overdue": "status--late"}


@dataclass(frozen=True)
class State:
    """État affiché : ``active``, ``due``, ``overdue``, ``not_asked`` ou ``optional``."""

    kind: str
    deadline: datetime | None = None
    confirmed_at: datetime | None = None

    @property
    def active(self) -> bool:
        return self.kind == "active"

    @property
    def label(self) -> str:
        """Après « double authentification » : « activée », « à activer avant le 28.12.2026 »…
        Une pastille : la date seule, qui tient au téléphone (D-393) ; l'heure est sur la page
        de la double authentification et dans la fiche du compte."""
        if self.kind == "due":
            return f"à activer avant le {timezone.localtime(self.deadline):%d.%m.%Y}"
        return {
            "active": "activée",
            "overdue": "délai dépassé",
            "not_asked": "pas encore demandée",
        }.get(self.kind, "pas activée (facultative)")

    @property
    def css(self) -> str:
        """Teinte de la pastille d'état (jamais seule : le texte dit l'état)."""
        return _STATE_CSS.get(self.kind, "status--off")


def state(user) -> State:
    """État de la double authentification ; une jointure ``two_factor`` évite une requête."""
    record_ = getattr(user, "two_factor", None)
    if record_ is not None and record_.confirmed_at is not None:
        return State("active", confirmed_at=record_.confirmed_at)
    if not is_required(user):
        return State("optional")
    deadline = record_.deadline if record_ is not None else None
    if deadline is None:
        return State("not_asked")
    if timezone.now() >= deadline:
        return State("overdue", deadline=deadline)
    return State("due", deadline=deadline)


def is_active(user) -> bool:
    """Application active, lue dans la base (sans la relation éventuellement en cache)."""
    return TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).exists()


def codes_left(user) -> int:
    return RecoveryCode.objects.filter(user=user, used_at__isnull=True).count()


def last_reset(user):
    """Dernière réinitialisation du journal (date, auteur), ou ``None``."""
    return (
        AuditEntry.objects.filter(
            action="account.2fa_reset", object_type="account", object_id=str(user.pk)
        )
        .select_related("actor")
        .order_by("-at")
        .first()
    )


# --- Étape du mot de passe -----------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """Suite d'un mot de passe juste : ``login``, ``code`` ou ``refused``."""

    kind: str
    deadline: datetime | None = None
    trusted: bool = False


def password_step(request, user) -> Step:
    if settings.PREPROD:
        return Step("login")  # même avec une application active (D-863)
    record_ = TwoFactor.objects.filter(user=user).first()
    if record_ is not None and record_.confirmed_at is not None:
        if _is_trusted(request, user, record_):
            record("auth.2fa_trusted_device", object_type="account", object_id=user.pk)
            return Step("login", trusted=True)
        return Step("code")
    if not is_required(user):
        return Step("login")
    now = timezone.now()
    deadline = _ensure_deadline(user, now)
    if deadline is None:  # activée entre-temps, dans un autre onglet
        return Step("code")
    if now >= deadline:
        if user.role == Role.SOUS_TRAITANT:
            # Jamais refusé : date limite déjà passée, session limitée à l'activation (D-307).
            return Step("login", deadline=deadline)
        if user.role == Role.DIRECTION and not _another_can_reset(user):
            # Personne à qui le demander : l'activation après le mot de passe, dans la même session
            # limitée, et rien d'autre avant elle (D-720).
            record("auth.2fa_late_setup", object_type="account", object_id=user.pk)
            return Step("login", deadline=deadline)
        record("auth.2fa_refused", object_type="account", object_id=user.pk)
        return Step("refused", deadline=deadline)
    return Step("login", deadline=deadline)


def _another_can_reset(user) -> bool:
    """Une autre personne de la Direction peut-elle réinitialiser cette double authentification
    (D-166) ? Il faut qu'elle entre elle-même : compte actif, mot de passe encore valable
    (``User.refusal``), sa propre double authentification active ou encore dans son délai."""
    others = (
        User.objects.filter(role=Role.DIRECTION, is_active=True)
        .exclude(pk=user.pk)
        .select_related("two_factor")
    )
    return any(not other.refusal() and state(other).kind != "overdue" for other in others)


def _ensure_deadline(user, now: datetime) -> datetime | None:
    """Date limite d'un compte du bureau sans application, fixée et journalisée une seule fois
    (D-162), l'instant même pour un sous-traitant (D-307) ; ``None`` si l'application est
    active."""
    with transaction.atomic():
        record_, _created = TwoFactor.objects.select_for_update().get_or_create(user=user)
        if record_.confirmed_at is not None:
            return None
        if record_.deadline is None:
            record_.deadline = now + GRACE_BY_ROLE.get(user.role, GRACE)
            record_.save(update_fields=["deadline"])
            record(
                "account.2fa_deadline",
                object_type="account",
                object_id=user.pk,
                new_value=record_.deadline.isoformat(),
            )
    return record_.deadline


def start_pending(request, user, redirect_to: str) -> None:
    """Connexion en attente du code, sous une nouvelle clé de session (R3) ; rien de secret."""
    request.session.cycle_key()
    request.session[_SESSION_PENDING] = {
        "user": user.pk,
        "backend": getattr(user, "backend", ""),
        "hash": user.get_session_auth_hash(),
        "at": timezone.now().timestamp(),
        "next": redirect_to,
    }


def clear_pending(request) -> None:
    request.session.pop(_SESSION_PENDING, None)


class AccessEnded(Exception):
    """Connexion en attente d'un compte qui n'entre plus depuis (``User.refusal`` : fin d'accès
    d'un sous-traitant, D-303, ou mot de passe provisoire trop ancien, D-556) : abandonnée, avec
    le message qui dit pourquoi."""

    def __init__(self, user):
        super().__init__(user.pk)
        self.user = user


def pending_user(request) -> tuple[User | None, bool]:
    """Le compte de la connexion en attente, et vrai si une attente vient d'être abandonnée.

    L'attente vaut 10 minutes, pour un compte actif dont le mot de passe et les sessions n'ont
    pas changé depuis, et dont l'application est toujours active. Celle d'un compte qui n'entre
    plus depuis est abandonnée par ``AccessEnded``.
    """
    data = request.session.get(_SESSION_PENDING)
    if data is None:
        return None, False
    try:
        user = _valid_pending(data)
    except AccessEnded:
        clear_pending(request)
        raise
    if user is None:
        clear_pending(request)
        return None, True
    return user, False


def _valid_pending(data) -> User | None:
    try:
        started = float(data["at"])
        pk = int(data["user"])
        session_hash = str(data["hash"])
    except KeyError, TypeError, ValueError:
        return None
    if timezone.now().timestamp() - started > PENDING_AGE.total_seconds():
        return None
    user = User.objects.filter(pk=pk, is_active=True).select_related("two_factor").first()
    if user is None:
        return None
    # Mot de passe inchangé ; anciennes clés admises comme pour une session (changement de clé).
    known = [user.get_session_auth_hash(), *user.get_session_auth_fallback_hash()]
    if not any(hmac.compare_digest(value, session_hash) for value in known):
        return None
    revoked = user.sessions_revoked_at
    if revoked is not None and revoked.timestamp() >= started:
        return None
    if not state(user).active:
        return None
    if user.refusal():
        raise AccessEnded(user)
    return user


def complete_login(request, user, *, remember: bool) -> HttpResponseRedirect:
    """Code juste : ouvre la session (nouvelle clé), pose les cookies, va à l'adresse demandée."""
    data = request.session.get(_SESSION_PENDING) or {}
    backend = data.get("backend")
    if backend not in settings.AUTHENTICATION_BACKENDS:
        backend = "django.contrib.auth.backends.ModelBackend"
    redirect_to = str(data.get("next") or "")
    clear_pending(request)
    auth_login(request, user, backend=backend)
    request.session[_SESSION_CHECKED] = timezone.now().timestamp()
    mark_deadline(request.session, None)
    if not url_has_allowed_host_and_scheme(
        redirect_to, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        redirect_to = resolve_url(settings.LOGIN_REDIRECT_URL)
    response = HttpResponseRedirect(redirect_to)
    limits.remember_device(request, response, user)
    if remember:
        limits.write_signed_entries(
            request, response, user, cookie=TRUST_COOKIE, salt=_TRUST_SALT, max_age=TRUST_AGE
        )
    return response


def _is_trusted(request, user, record_: TwoFactor) -> bool:
    """Appareil reconnu (D-164) : plus récent que l'activation et la fermeture des sessions."""
    issued_ts = limits.read_signed_entries(request, TRUST_COOKIE, _TRUST_SALT, TRUST_AGE).get(
        user.pk
    )
    if issued_ts is None:
        return False
    issued = datetime.fromtimestamp(issued_ts, tz=UTC)
    if timezone.now() - issued > TRUST_AGE:
        return False
    if record_.confirmed_at is None or issued <= record_.confirmed_at:
        return False
    revoked = user.sessions_revoked_at
    return revoked is None or issued > revoked


# --- Délai pendant une session (TwoFactorPolicyMiddleware) ---------------------------------


def local_datetime(value: datetime) -> str:
    """« 25.12.2026 à 14:32 », heure suisse : la même écriture partout (D-393)."""
    return date_format(timezone.localtime(value), "d.m.Y à H:i")


def reminder_text(deadline: datetime):
    """Rappel du délai, avec le lien vers l'activation : à l'accueil, et une fois par jour
    ailleurs."""
    return format_html(
        "Activez la double authentification avant le {}&nbsp;: après cette date, Fildeau ne "
        "s'ouvre plus sans elle. <a href=\"{}\">L'activer maintenant</a>",
        local_datetime(deadline),
        reverse("accounts:two_factor"),
    )


def mark_deadline(session, deadline: datetime | None) -> None:
    """Repère posé à la connexion : la date limite, que la page suivante rappelle
    (``session_policy``), ou ``None`` quand rien n'est à demander. Sans repère, la session est
    réglée à sa première requête (``_settle``)."""
    session[_SESSION_DEADLINE] = {
        "deadline": deadline.timestamp() if deadline is not None else None,
        "reminded": "",
    }


def _settle(request) -> dict:
    """Session sans repère, ouverte avant le lot T2 : elle vit jusqu'à 30 jours après la
    connexion, où un compte du bureau travaillerait sans délai ni rappel. Son délai part donc de
    sa première requête, comme à une connexion (D-162) : une ou deux lectures de la base, une
    fois par session."""
    user = request.user
    deadline = None
    if is_required(user) and not is_active(user):
        deadline = _ensure_deadline(user, timezone.now())
    data = {"deadline": deadline.timestamp() if deadline is not None else None, "reminded": ""}
    request.session[_SESSION_DEADLINE] = data
    return data


def session_policy(
    request, *, can_remind: bool, always: bool = False
) -> tuple[str, datetime | None]:
    """``ok``, ``remind`` (rappel à afficher, noté pour aujourd'hui) ou ``restrict``.

    ``always`` : à l'accueil, le rappel reste jusqu'à l'activation (D-720) ; ailleurs, une fois
    par jour. Ne lit que la session, sauf la première fois pour une session sans repère, avant un
    rappel et quand la date limite est passée (une lecture de la base).
    """
    data = request.session.get(_SESSION_DEADLINE)
    if not isinstance(data, dict):
        data = _settle(request)
    if data.get("deadline") is None:
        return "ok", None
    try:
        deadline = datetime.fromtimestamp(float(data["deadline"]), tz=UTC)
    except TypeError, ValueError:
        request.session.pop(_SESSION_DEADLINE, None)  # réglée de nouveau à la requête suivante
        return "ok", None
    before = timezone.now() < deadline
    today = timezone.localdate().isoformat()
    first_today = data.get("reminded") != today
    if before and not (can_remind and (always or first_today)):
        return "ok", deadline
    # Rappel ou date passée : l'application a pu être activée dans une autre session (autre
    # appareil), ou le rôle ne plus l'exiger.
    user = User.objects.filter(pk=request.user.pk).select_related("two_factor").first()
    if user is None or not is_required(user) or state(user).active:
        mark_deadline(request.session, None)
        return "ok", None
    if before:
        if first_today:
            request.session[_SESSION_DEADLINE] = {**data, "reminded": today}
        return "remind", deadline
    return "restrict", deadline


# --- Vérification d'un code (D-165) --------------------------------------------------------


@dataclass(frozen=True)
class Check:
    """Résultat d'un code : ``throttled`` = refusé sans examen (attente en cours)."""

    ok: bool
    retry_at: datetime | None = None
    throttled: bool = False
    unreadable: bool = False
    codes_left: int | None = None


def _totp(secret: str) -> pyotp.TOTP:
    return pyotp.TOTP(secret, digits=DIGITS, interval=INTERVAL, digest=hashlib.sha1)


@sensitive_variables()
def _match_step(secret: str, code: str) -> int | None:
    try:
        return _totp(secret).verify_and_get_timecode(code, valid_window=VALID_WINDOW)
    except OTPVerificationError:
        return None


@sensitive_variables()
def check_code(user, code: str, kind: str) -> Check:
    """Vérifie un code déjà normalisé, sur la ligne verrouillée du compte.

    Attente en cours (``waiting``) : refus sans examen. Code de l'application : période voisine
    admise, jamais une période déjà acceptée. Code de secours : un seul usage, même en envois
    simultanés. Chaque code faux compte et se note au journal.
    """
    now = timezone.now()
    with transaction.atomic():
        record_ = TwoFactor.objects.select_for_update().filter(user=user).first()
        if record_ is None or not record_.secret:
            return Check(False)
        end = waiting.wait_until(record_.failures, record_.last_failure_at)
        if end is not None and now < end:
            record(
                "auth.2fa_throttled",
                object_type="account",
                object_id=user.pk,
                new_value=end.isoformat(),
            )
            return Check(False, retry_at=end, throttled=True)
        updated: list[str] = []
        left = None
        if kind == TOTP:
            try:
                secret, stale = _decrypt(record_.secret)
            except Unreadable:
                record(
                    "auth.2fa_failed",
                    object_type="account",
                    object_id=user.pk,
                    new_value="application illisible",
                )
                return Check(False, unreadable=True)
            if stale:
                record_.secret = _encrypt(secret)
                updated.append("secret")
            step = _match_step(secret, code)
            ok = step is not None and step > record_.last_step
            reason = "code déjà utilisé" if step is not None and not ok else "code de l'application"
            if ok:
                record_.last_step = step
                updated.append("last_step")
        else:
            ok = _use_recovery_code(user, code, now)
            reason = "code de secours"
            if ok:
                left = codes_left(user)
        if ok:
            record_.failures = 0
            record_.last_failure_at = None
            record_.save(update_fields=[*updated, "failures", "last_failure_at"])
            if kind == RECOVERY:
                record(
                    "auth.2fa_recovery_used",
                    object_type="account",
                    object_id=user.pk,
                    new_value=str(left),
                )
            return Check(True, codes_left=left)
        record_.failures = waiting.one_more(record_.failures)
        record_.last_failure_at = now
        record_.save(update_fields=[*updated, "failures", "last_failure_at"])
        record("auth.2fa_failed", object_type="account", object_id=user.pk, new_value=reason)
        return Check(False, retry_at=waiting.wait_until(record_.failures, now))


@sensitive_variables()
def _use_recovery_code(user, code: str, now: datetime) -> bool:
    keys = [_derive(key, _RECOVERY_INFO) for key in _secret_keys()]
    for stored in RecoveryCode.objects.filter(user=user, used_at__isnull=True).order_by("pk"):
        if any(
            hmac.compare_digest(_code_digest(key, stored.salt, code), stored.digest) for key in keys
        ):
            used = RecoveryCode.objects.filter(pk=stored.pk, used_at__isnull=True).update(
                used_at=now
            )
            return used == 1
    return False


def recently_checked(request) -> bool:
    """Un code juste a été donné dans cette session depuis moins de 15 minutes."""
    checked = request.session.get(_SESSION_CHECKED)
    if not isinstance(checked, int | float):
        return False
    return timezone.now().timestamp() - checked <= RECENT_CHECK.total_seconds()


def confirm(request, user, code: str, kind: str) -> Check:
    """Confirmation par un code (application actuelle ou code de secours), pour 15 minutes."""
    result = check_code(user, code, kind)
    if result.ok:
        request.session[_SESSION_CHECKED] = timezone.now().timestamp()
    return result


# --- Activation, changement de téléphone, codes de secours ----------------------------------


@dataclass(frozen=True)
class Setup:
    key: str
    uri: str


class SetupChanged(Exception):
    """L'application en attente n'est plus celle que cette session a affichée : la page a été
    ouverte ailleurs entre-temps (autre appareil, autre navigateur)."""


def _setup_mark(token: str) -> str:
    """Repère de session de l'application en attente : empreinte du jeton chiffré, rien de
    secret."""
    return hashlib.sha256(token.encode()).hexdigest()


def _shown_here(request, token: str) -> bool:
    mark = request.session.get(_SESSION_SETUP)
    return isinstance(mark, str) and hmac.compare_digest(mark, _setup_mark(token))


@sensitive_variables()
def start_setup(request, user) -> Setup:
    """Application en attente, propre à la session qui l'affiche (revue de sécurité de la PR 29).

    La même clé à chaque affichage dans cette session, jusqu'au code juste. Ouverte dans une
    autre session (par exemple par quelqu'un qui connaît le mot de passe pendant le délai), la
    page en crée une nouvelle : une clé vue ailleurs ne peut jamais devenir l'application active.
    """
    with transaction.atomic():
        record_, _created = TwoFactor.objects.select_for_update().get_or_create(user=user)
        secret = None
        if record_.pending_secret and _shown_here(request, record_.pending_secret):
            try:
                secret, stale = _decrypt(record_.pending_secret)
            except Unreadable:
                secret = None
            else:
                if stale:
                    record_.pending_secret = _encrypt(secret)
                    record_.save(update_fields=["pending_secret"])
        if secret is None:
            secret = base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode()
            record_.pending_secret = _encrypt(secret)
            record_.save(update_fields=["pending_secret"])
        request.session[_SESSION_SETUP] = _setup_mark(record_.pending_secret)
    issuer = getattr(current_settings(), "company_name", "") or "Fildeau"
    uri = _totp(secret).provisioning_uri(name=user.username, issuer_name=issuer)
    return Setup(key=group_key(secret), uri=uri)


@sensitive_variables()
def confirm_setup(request, user, code: str, *, replace: bool = False) -> list[str] | None:
    """Code juste de la nouvelle application : elle devient active.

    Première activation : renvoie les 10 codes de secours, à afficher une seule fois.
    Changement de téléphone (``replace``, après un code récent vérifié par la vue) : renvoie
    une liste vide (codes de secours gardés). Code faux, rien en attente, ou état qui ne
    correspond plus à la page (deux onglets) : ``None``. Application en attente affichée par
    une autre session : ``SetupChanged`` (rien n'est activé).
    """
    now = timezone.now()
    with transaction.atomic():
        record_ = TwoFactor.objects.select_for_update().filter(user=user).first()
        if record_ is None or not record_.pending_secret:
            return None
        if (record_.confirmed_at is not None) != replace:
            return None
        if not _shown_here(request, record_.pending_secret):
            raise SetupChanged
        try:
            secret, _stale = _decrypt(record_.pending_secret)
        except Unreadable:
            return None
        step = _match_step(secret, code)
        if step is None:
            return None
        replacing = record_.confirmed_at is not None
        record_.secret = _encrypt(secret)
        record_.pending_secret = ""  # plus rien en attente  # nosec B105
        record_.confirmed_at = now
        record_.last_step = step
        record_.failures = 0
        record_.last_failure_at = None
        record_.deadline = None
        record_.save()
        request.session.pop(_SESSION_SETUP, None)
        request.session[_SESSION_CHECKED] = now.timestamp()
        mark_deadline(request.session, None)
        if replacing:
            record("account.2fa_replaced", actor=user, object_type="account", object_id=user.pk)
            return []
        record("account.2fa_enabled", actor=user, object_type="account", object_id=user.pk)
        return _new_codes(user)


def new_recovery_codes(user) -> list[str]:
    """Dix nouveaux codes de secours ; les anciens cessent de fonctionner (journal)."""
    with transaction.atomic():
        # Un seul jeu à la fois : deux onglets ne laissent jamais vingt codes valables.
        TwoFactor.objects.select_for_update().filter(user=user).first()
        codes = _new_codes(user)
        record("account.2fa_recovery_codes", actor=user, object_type="account", object_id=user.pk)
    return codes


@sensitive_variables()
def _new_codes(user) -> list[str]:
    key = _derive(settings.SECRET_KEY, _RECOVERY_INFO)
    RecoveryCode.objects.filter(user=user).delete()
    codes = [
        "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_CODE_LENGTH))
        for _ in range(RECOVERY_CODE_COUNT)
    ]
    rows = []
    for code in codes:
        salt = secrets.token_hex(16)
        rows.append(RecoveryCode(user=user, salt=salt, digest=_code_digest(key, salt, code)))
    RecoveryCode.objects.bulk_create(rows)
    return [format_recovery_code(code) for code in codes]


# --- Comptes fictifs de la préproduction (spec 013, T019) ----------------------------------

# Secret donné par config/demo.env : 16 octets au moins (128 bits, RFC 4226), soit 26 caractères.
DEMO_SECRET_BYTES = 16


def demo_secret(value) -> str | None:
    """Secret en base 32 (espaces et signes « = » retirés, en majuscules) d'au moins
    ``DEMO_SECRET_BYTES`` octets, sinon ``None``."""
    cleaned = "".join(str(value or "").split()).upper().rstrip("=")
    try:
        raw = base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))
    except ValueError:  # binascii.Error : signe hors base 32 ou longueur impossible
        return None
    return cleaned if len(raw) >= DEMO_SECRET_BYTES else None


@sensitive_variables()
def enroll_demo(user, secret: str) -> None:
    """Application active avec un secret donné : comptes fictifs de ``seed_demo`` (spec 013).

    Les parcours essentiels de la préproduction calculent eux-mêmes les codes. Seule cette
    commande l'appelle, refusée sur un environnement aux données réelles. Secret chiffré comme
    les autres ; la dernière période acceptée reste (un code déjà accepté reste refusé), codes
    faux, attente et date limite effacés. Rien de secret au journal.
    """
    with transaction.atomic():
        record_, _created = TwoFactor.objects.select_for_update().get_or_create(user=user)
        record_.secret = _encrypt(secret)
        record_.pending_secret = ""  # plus rien en attente  # nosec B105
        record_.confirmed_at = record_.confirmed_at or timezone.now()
        record_.failures = 0
        record_.last_failure_at = None
        record_.deadline = None
        record_.save()
        record(
            "account.2fa_enabled",
            object_type="account",
            object_id=user.pk,
            new_value="données de démonstration",
        )


# --- Réinitialisation et rechiffrement -----------------------------------------------------


def reset(user, actor) -> None:
    """Efface la double authentification du compte, ferme ses sessions (D-166) et retire ses
    appareils des notifications (D-541).

    ``actor`` vide : commande du serveur. La date limite repart à la connexion suivante.
    """
    with transaction.atomic():
        TwoFactor.objects.filter(user=user).delete()
        RecoveryCode.objects.filter(user=user).delete()
        user.close_sessions()
        record(
            "account.2fa_reset",
            actor=actor,
            object_type="account",
            object_id=user.pk,
            new_value="" if actor is not None else "commande du serveur",
        )


@sensitive_variables()
def rekey() -> tuple[int, list[str]]:
    """Rechiffre les secrets avec la clé courante : (comptes rechiffrés, comptes illisibles).

    Une application en attente illisible est oubliée, et une rechiffrée est remplacée au
    prochain affichage de la page (son repère de session ne correspond plus) ; une application
    active illisible demande une réinitialisation du compte. Les codes de secours ne sont pas
    rechiffrables (seule leur empreinte est gardée) : voir le runbook.
    """
    done = 0
    unreadable: list[str] = []
    with transaction.atomic():
        records = (
            TwoFactor.objects.select_for_update(of=("self",))
            .select_related("user")
            .exclude(secret="", pending_secret="")  # "" = aucun secret  # nosec B106
            .order_by("pk")
        )
        for record_ in records:
            changed = []
            for field in ("secret", "pending_secret"):
                token = getattr(record_, field)
                if not token:
                    continue
                try:
                    plain, _stale = _decrypt(token)
                except Unreadable:
                    if field == "secret":
                        unreadable.append(record_.user.username)
                    else:
                        record_.pending_secret = ""  # oubliée  # nosec B105
                        changed.append(field)
                    continue
                setattr(record_, field, _encrypt(plain))
                changed.append(field)
            if changed:
                record_.save(update_fields=changed)
                done += 1
    return done, unreadable
