"""Connexion au compte bexio (research.md R3 à R6) : le seul module qui écrit ``Connection``.

- Jetons scellés au repos (``core.sealing``, étiquette propre), relus avec les clés de repli ;
  illisibles : connexion « à renouveler » (revue RV6).
- Renouvellement 60 s avant l'échéance, sous verrou de ligne dans sa propre transaction ; la
  ligne est relue après le verrou : deux processus ne renouvellent qu'une fois (revue RV4).
- Pause commune après un 429, gardée en base : aucun processus n'insiste (research.md R6).
- Aucun jeton dans un journal, une page ni une erreur (TM-090).
"""

import base64
import contextlib
import hashlib
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.core import sealing
from apps.core.audit import record

from . import client
from .client import BexioError, Deadline
from .models import Connection, ConnectionState, Problem

TOKEN_LABEL = b"fildeau/bexio/oauth-token/v1"
SCOPES = (
    "openid",
    "offline_access",
    "company_profile",
    "contact_edit",
    "kb_invoice_edit",
    "kb_offer_show",
    "article_show",
)
RENEW_MARGIN = timedelta(seconds=60)
REVOKE_SECONDS = 5  # révocation essayée, jamais attendue plus (H-08)
REVOKE_HINT = "refresh_token"  # sorte de jeton révoquée (RFC 7009), jamais un jeton
TOKEN_SHAPE = re.compile(r"[\x21-\x7e]{1,8192}")
ERASED = ""  # valeur d'un jeton effacé
SUCCESS_EVERY = timedelta(seconds=60)
SYSTEM = "Système"
_UNSET = object()


def current(request) -> Connection | None:
    """La connexion, lue une seule fois par requête ; rien sans activation (aucune requête)."""
    if not settings.BEXIO_ENABLED:
        return None
    cached = getattr(request, "_bexio_connection", _UNSET)
    if cached is _UNSET:
        cached = load()
        request._bexio_connection = cached
    return cached


def reread(request) -> Connection | None:
    """La connexion relue après un refus de bexio, qui a pu la mettre « À renouveler »."""
    request._bexio_connection = load()
    return request._bexio_connection


def load() -> Connection | None:
    return Connection.objects.select_related("connected_by").first()


def usable(connection: Connection | None) -> bool:
    return connection is not None and connection.state == ConnectionState.CONNECTED


# --- Autorisation (research.md R3) ----------------------------------------------------------


def pkce_pair() -> tuple[str, str]:
    """Vérificateur PKCE et son empreinte S256."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_url(*, state: str, challenge: str, redirect_uri: str) -> str:
    query = urlencode(
        {
            "client_id": settings.BEXIO_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{client.browser_auth_origin()}{client.AUTH_PATH}?{query}"


class MissingScopes(Exception):
    """bexio n'a pas accordé tous les droits demandés."""


class AlreadyConnected(Exception):
    """Un autre retour de bexio a relié le compte entre-temps."""


@sensitive_variables()
def connect(actor, *, code: str, verifier: str, redirect_uri: str) -> Connection:
    """Échange le code contre les jetons, lit l'utilisateur et l'entreprise, enregistre.

    Si quoi que ce soit échoue après l'échange, les jetons reçus sont révoqués chez bexio : aucun
    jeton valable n'y reste sans que Fildeau le garde (revue de sécurité du lot F13, C7)."""
    deadline = Deadline()
    answer = client.request(
        "POST",
        client.auth_origin() + client.GRANT_PATH,
        deadline=deadline,
        form={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": settings.BEXIO_CLIENT_ID,
            "client_secret": settings.BEXIO_CLIENT_SECRET,
            "code_verifier": verifier,
        },
    ).data
    try:
        return _keep(actor, answer, deadline)
    except Exception:
        _revoke_answer(answer)
        raise


@sensitive_variables()
def _keep(actor, answer, deadline: Deadline) -> Connection:
    access, refresh = _tokens(answer)
    if not refresh:
        raise BexioError(Problem.UNREADABLE)
    granted = set(str(answer.get("scope", "")).split())
    if not set(SCOPES) <= granted:
        raise MissingScopes
    user = client.request(
        "GET", client.api_origin() + "/3.0/users/me", deadline=deadline, token=access
    ).data
    profiles = client.request(
        "GET", client.api_origin() + "/2.0/company_profile", deadline=deadline, token=access
    ).data
    company = profiles[0] if isinstance(profiles, list) and profiles else {}
    user_id, company_id = client.bexio_id(user), client.bexio_id(company)
    now = timezone.now()
    try:
        with transaction.atomic():
            # Sous verrou : deux retours en même temps ne remplacent pas une connexion valable.
            # Seule une connexion à renouveler est effacée, sans jeton (_mark_renew) : rien à
            # révoquer. Une connexion valable validée entre-temps par l'autre retour (après la
            # lecture verrouillée) reste, et la ligne unique refuse alors celle-ci.
            if any(usable(row) for row in Connection.objects.select_for_update()):
                raise AlreadyConnected
            Connection.objects.exclude(state=ConnectionState.CONNECTED).delete()
            connection = Connection.objects.create(
                state=ConnectionState.CONNECTED,
                company_id=company_id,
                company_name=str(company.get("name", ""))[:200],
                bexio_user_id=user_id,
                connected_by=actor,
                connected_at=now,
                access_token=sealing.seal(TOKEN_LABEL, access),
                refresh_token=sealing.seal(TOKEN_LABEL, refresh),
                access_expires_at=now + timedelta(seconds=_expires_in(answer)),
                scopes=" ".join(sorted(granted))[:500],
                last_success_at=now,
            )
            record(
                "bexio.connect",
                actor=actor,
                object_type="bexio",
                object_id=connection.company_id,
                new_value=connection.company_name,
            )
    except IntegrityError:
        # Deux retours en même temps : la ligne unique (`singleton`) garde le premier ; le second
        # est « déjà relié », ses jetons révoqués par connect(). Toute autre contrainte remonte.
        if usable(load()):
            raise AlreadyConnected from None
        raise
    return connection


@sensitive_variables()
def disconnect(actor) -> None:
    """Efface la connexion et ses jetons, même si la révocation chez bexio échoue (FR-005).

    Le jeton est lu sous verrou, puis la ligne effacée : un renouvellement en cours finit d'abord,
    et c'est le jeton qui en sort qui est révoqué (revue de sécurité du lot F13, C7)."""
    with transaction.atomic():
        connection = Connection.objects.select_for_update().first()
        if connection is None:
            return
        sealed = connection.refresh_token
        connection.delete()
        record(
            "bexio.disconnect",
            actor=actor,
            object_type="bexio",
            object_id=connection.company_id,
            old_value=connection.company_name,
        )
    try:
        refresh, _stale = sealing.unseal(TOKEN_LABEL, sealed)
    except sealing.Unreadable:
        return
    _revoke(refresh)


@sensitive_variables()
def _revoke(token: str, hint: str = REVOKE_HINT) -> None:
    """Révocation essayée chez bexio (H-08), 5 secondes au plus, échec sans suite."""
    if not token:
        return
    with contextlib.suppress(BexioError):
        client.request(
            "POST",
            client.auth_origin() + client.REVOKE_PATH,
            deadline=Deadline(REVOKE_SECONDS),
            form={
                "token": token,
                "token_type_hint": hint,
                "client_id": settings.BEXIO_CLIENT_ID,
                "client_secret": settings.BEXIO_CLIENT_SECRET,
            },
        )


@sensitive_variables()
def _revoke_answer(answer) -> None:
    """Jetons reçus mais pas gardés : le jeton de rafraîchissement s'il est bien formé (il emporte
    la session chez bexio), sinon le jeton d'accès."""
    if not isinstance(answer, dict):
        return
    refresh, access = (_token_text(answer.get(name)) for name in ("refresh_token", "access_token"))
    if refresh:
        _revoke(refresh)
    elif access:
        _revoke(access, "access_token")


def set_article(actor, connection: Connection, article: dict) -> None:
    """Article de main-d'œuvre choisi parmi ceux de bexio (FR-008) ; son prix n'est pas gardé."""
    Connection.objects.filter(pk=connection.pk).update(
        labour_article_id=client.bexio_id(article),
        labour_article_code=str(article.get("intern_code", ""))[:100],
        labour_article_name=str(article.get("intern_name", ""))[:200],
    )
    record(
        "bexio.article",
        actor=actor,
        object_type="bexio",
        object_id=connection.company_id,
        old_value=connection.labour_article_code,
        new_value=str(article.get("intern_code", ""))[:100],
    )


def mark_synced(connection: Connection) -> None:
    Connection.objects.filter(pk=connection.pk).update(last_sync_at=timezone.now())


# --- Appels à l'API (research.md R5, R6) -----------------------------------------------------


class Api:
    """Les appels d'un geste : jeton valable, un seul nouvel essai après un 401, pause commune."""

    def __init__(self, connection: Connection, deadline: Deadline | None = None):
        self.connection = connection
        self.deadline = deadline or Deadline()

    def get(self, path: str, *, expect: type | None = None):
        return self.call("GET", path, expect=expect)

    def post(self, path: str, body, *, expect: type | None = None):
        return self.call("POST", path, json_body=body, expect=expect)

    @sensitive_variables()
    def call(self, method: str, path: str, *, json_body=None, expect: type | None = None):
        if not usable(self.connection):
            raise BexioError(Problem.RENEW)
        self._check_pause()
        token = self._token()
        try:
            answer = self._send(method, path, token, json_body)
        except BexioError as error:
            if error.kind != Problem.RENEW:
                raise
            token = self._token(force=True)
            try:
                answer = self._send(method, path, token, json_body)
            except BexioError as again:
                if again.kind == Problem.RENEW:
                    _mark_renew(self.connection.pk)
                raise
        if expect is not None and not isinstance(answer.data, expect):
            # Une liste attendue (recherche) ou un objet (lecture, création) : toute autre forme
            # est illisible, jamais lue comme « rien trouvé » (revue GStack du lot F13).
            error = BexioError(Problem.UNREADABLE, status=answer.status)
            self._note(error)
            raise error
        return answer.data

    @sensitive_variables()
    def _send(self, method, path, token, json_body):
        try:
            answer = client.request(
                method,
                client.api_origin() + path,
                deadline=self.deadline,
                token=token,
                json_body=json_body,
            )
        except BexioError as error:
            self._note(error)
            raise
        now = timezone.now()
        if answer.headers.get("ratelimit-remaining", "").strip() == "0":
            self._pause(client.pause_seconds(answer.headers))
        if not self.connection.last_success_at or (
            now - self.connection.last_success_at > SUCCESS_EVERY
        ):
            Connection.objects.filter(pk=self.connection.pk).update(last_success_at=now)
            self.connection.last_success_at = now
        return answer

    def _note(self, error: BexioError) -> None:
        if error.kind == Problem.RATE_LIMITED:
            error.until = self._pause(error.pause or client.PAUSE_DEFAULT)
        if error.kind != Problem.RENEW:
            Connection.objects.filter(pk=self.connection.pk).update(
                last_problem_at=timezone.now(), last_problem=error.kind
            )

    def _pause(self, seconds: int):
        until = timezone.now() + timedelta(seconds=seconds)
        Connection.objects.filter(pk=self.connection.pk).update(paused_until=until)
        self.connection.paused_until = until
        return until

    def _check_pause(self) -> None:
        paused = Connection.objects.filter(pk=self.connection.pk).values_list(
            "paused_until", flat=True
        )
        until = next(iter(paused), None)
        if until and until > timezone.now():
            error = BexioError(Problem.RATE_LIMITED)
            error.until = until
            raise error

    @sensitive_variables()
    def _token(self, *, force: bool = False) -> str:
        connection = self.connection
        fresh = connection.access_expires_at and (
            connection.access_expires_at - timezone.now() > RENEW_MARGIN
        )
        if fresh and not force:
            try:
                token, stale = sealing.unseal(TOKEN_LABEL, connection.access_token)
            except sealing.Unreadable:
                _mark_renew(connection.pk)
                raise BexioError(Problem.RENEW) from None
            if stale:
                _reseal(connection.pk)
            return token
        return self._renew(seen=connection.access_token if force else None)

    @sensitive_variables()
    def _renew(self, *, seen: str | None) -> str:
        """Renouvelle sous verrou ; la ligne relue dit si un autre processus l'a déjà fait."""
        outcome = None
        with transaction.atomic():
            row = Connection.objects.select_for_update().filter(pk=self.connection.pk).first()
            if row is None or row.state != ConnectionState.CONNECTED:
                outcome = BexioError(Problem.RENEW)
            elif (seen is not None and row.access_token != seen) or (
                seen is None
                and row.access_expires_at
                and row.access_expires_at - timezone.now() > RENEW_MARGIN
            ):
                self.connection = row  # renouvelé entre-temps par un autre geste
            else:
                outcome = self._exchange(row)
        if isinstance(outcome, BexioError):
            if outcome.kind == Problem.RENEW:
                _mark_renew(self.connection.pk)
            raise outcome
        try:
            return sealing.unseal(TOKEN_LABEL, self.connection.access_token)[0]
        except sealing.Unreadable:
            _mark_renew(self.connection.pk)
            raise BexioError(Problem.RENEW) from None

    @sensitive_variables()
    def _exchange(self, row: Connection):
        try:
            refresh, _stale = sealing.unseal(TOKEN_LABEL, row.refresh_token)
        except sealing.Unreadable:
            return BexioError(Problem.RENEW)
        try:
            answer = client.request(
                "POST",
                client.auth_origin() + client.GRANT_PATH,
                deadline=self.deadline,
                form={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh,
                    "client_id": settings.BEXIO_CLIENT_ID,
                    "client_secret": settings.BEXIO_CLIENT_SECRET,
                },
            ).data
            access, new_refresh = _tokens(answer)
        except BexioError as error:
            return error
        now = timezone.now()
        row.access_token = sealing.seal(TOKEN_LABEL, access)
        if new_refresh:  # sans nouveau jeton de rafraîchissement, l'ancien reste (RV4)
            row.refresh_token = sealing.seal(TOKEN_LABEL, new_refresh)
        row.access_expires_at = now + timedelta(seconds=_expires_in(answer))
        row.last_success_at = now
        row.save(
            update_fields=["access_token", "refresh_token", "access_expires_at", "last_success_at"]
        )
        self.connection = row
        return None


def _token_text(value) -> str | None:
    """Un jeton tel qu'il peut partir dans un en-tête : texte ASCII imprimable, sans espace ni
    retour à la ligne, 8 Kio au plus (revue de sécurité du lot F13, C5)."""
    return value if isinstance(value, str) and TOKEN_SHAPE.fullmatch(value) else None


@sensitive_variables()
def _tokens(answer) -> tuple[str, str]:
    """Jetons reçus de bexio ; une autre forme rend la réponse illisible, sans jamais écrire le
    texte reçu (ni dans une erreur, ni dans le journal)."""
    if not isinstance(answer, dict):
        raise BexioError(Problem.UNREADABLE)
    access = _token_text(answer.get("access_token"))
    refresh = answer.get("refresh_token") or ""
    if access is None or (refresh and _token_text(refresh) is None):
        raise BexioError(Problem.UNREADABLE)
    return access, refresh


def _expires_in(answer: dict) -> int:
    value = answer.get("expires_in")
    return int(value) if isinstance(value, int) and 0 < value <= 86400 else 3600


def _mark_renew(pk: int) -> None:
    """Connexion à renouveler : jetons effacés, journal système (research.md R5)."""
    with transaction.atomic():
        changed = Connection.objects.filter(pk=pk, state=ConnectionState.CONNECTED).update(
            state=ConnectionState.RENEW,
            access_token=ERASED,
            refresh_token=ERASED,
            access_expires_at=None,
            last_problem_at=timezone.now(),
            last_problem=Problem.RENEW,
        )
        if changed:
            record("bexio.renew", object_type="bexio", object_id=pk, new_value=SYSTEM)


def _reseal(pk: int) -> None:
    """Jetons lus avec une ancienne clé : rescellés avec la clé du moment (D-161)."""
    with transaction.atomic():
        row = Connection.objects.select_for_update().filter(pk=pk).first()
        if row is None or row.state != ConnectionState.CONNECTED:
            return
        try:
            access, _ = sealing.unseal(TOKEN_LABEL, row.access_token)
            refresh, _ = sealing.unseal(TOKEN_LABEL, row.refresh_token)
        except sealing.Unreadable:
            return
        row.access_token = sealing.seal(TOKEN_LABEL, access)
        row.refresh_token = sealing.seal(TOKEN_LABEL, refresh)
        row.save(update_fields=["access_token", "refresh_token"])
