"""Connexion avec la double authentification : délai, code, appareil reconnu (US1 à US3)."""

import html
import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.test import Client
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.limits import DEVICE_COOKIE
from apps.accounts.models import TwoFactor
from apps.core.models import AuditEntry
from tests.accounts.conftest import CODE_URL, RECOVERY_URL
from tests.conftest import CADDY_PEER, LOGIN_URL, ORIGIN, PASSWORD, post_login

pytestmark = pytest.mark.django_db


def _password(client, user, next_url=""):
    return client.post(
        LOGIN_URL,
        {"username": user.username, "password": PASSWORD, "next": next_url},
        HTTP_X_FORWARDED_FOR=ORIGIN,
        REMOTE_ADDR=CADDY_PEER,
    )


def _signed_in(client) -> bool:
    return "_auth_user_id" in client.session


def _actions(*names):
    return list(
        AuditEntry.objects.filter(action__in=names).order_by("pk").values_list("action", flat=True)
    )


# Préproduction (D-863) --------------------------------------------------------------------


@pytest.mark.parametrize("active", [True, False])
def test_preprod_never_asks_for_a_code(bureau, settings, active):
    settings.PREPROD = True
    past = timezone.now() - timedelta(days=1)
    TwoFactor.objects.create(user=bureau, deadline=past, confirmed_at=past if active else None)
    client = Client()
    response = _password(client, bureau)
    assert response.status_code == 302 and response.url == "/"
    assert _signed_in(client)
    assert "double authentification avant" not in client.get("/").content.decode()


def test_only_the_marked_preprod_goes_without_a_code(bureau, settings):
    """Sans la marque de la préproduction, le code reste demandé."""
    assert settings.PREPROD is False
    now = timezone.now()
    TwoFactor.objects.create(user=bureau, confirmed_at=now)
    client = Client()
    assert _password(client, bureau).url == CODE_URL
    assert not _signed_in(client)


# Sans application ---------------------------------------------------------------------------


def test_technician_without_app_logs_in_as_before(technicien):
    client = Client()
    response = post_login(client, "technicien.test", PASSWORD)
    assert response.status_code == 302 and response.url == "/"
    assert _signed_in(client)
    assert not TwoFactor.objects.filter(user=technicien).exists()


def test_first_office_login_sets_the_deadline_and_reminds(bureau):
    client = Client()
    before = timezone.now()
    response = post_login(client, "bureau.test", PASSWORD)
    assert response.status_code == 302 and _signed_in(client)
    deadline = TwoFactor.objects.get(user=bureau).deadline
    assert before + timedelta(days=7) <= deadline <= timezone.now() + timedelta(days=7)
    assert _actions("account.2fa_deadline", "auth.login") == ["account.2fa_deadline", "auth.login"]
    content = client.get("/").content.decode()
    assert "Activez la double authentification avant le" in content
    assert 'href="/profil/double-authentification/"' in content


def test_with_a_provisional_password_the_reminder_follows_the_change(make_user):
    """Spécification 008, cas limites : « le changement passe d'abord ; le message de rappel
    suit ». Posé à la connexion, le rappel paraissait sur la page imposée, où son lien ramenait
    à cette même page : aucune autre ne s'ouvre avant le changement."""
    make_user("nouveau.bureau", role="bureau", must_change_password=True)
    client = Client()
    assert post_login(client, "nouveau.bureau", PASSWORD).status_code == 302
    for _ in range(2):  # la page imposée, puis rechargée
        page = client.get("/", follow=True)
        assert page.redirect_chain == [("/mot-de-passe/", 302)]
        assert "Activez la double authentification" not in page.content.decode()
    chosen = "Nouveau-Siphon-2027!"
    page = client.post(
        "/mot-de-passe/",
        {"old_password": PASSWORD, "new_password1": chosen, "new_password2": chosen},
        follow=True,
    )
    assert page.redirect_chain == [("/", 302)]
    content = page.content.decode()
    assert "Votre mot de passe a été modifié." in content
    assert "Activez la double authentification avant le" in content
    assert 'href="/profil/double-authentification/"' in content
    # Ailleurs qu'à l'accueil, une fois par jour, comme après une connexion.
    elsewhere = client.get("/interventions/").content.decode()
    assert "Activez la double authentification" not in elsewhere


def test_the_reminder_is_said_once_wherever_the_login_leads(bureau):
    """Une connexion qui mène ailleurs qu'à l'accueil rappelle le délai sur cette page, une seule
    fois ; à l'accueil, la phrase n'est jamais en double."""
    client = Client()
    assert _password(client, bureau, next_url="/profil/").url == "/profil/"
    assert client.get("/profil/").content.decode().count("Activez la double auth") == 1
    assert "Activez la double auth" not in client.get("/profil/").content.decode()
    other = Client()
    page = other.get(_password(other, bureau).url)
    assert len(page.context["messages"]) == 1


def test_later_logins_keep_the_first_deadline(bureau):
    post_login(Client(), "bureau.test", PASSWORD)
    first = TwoFactor.objects.get(user=bureau).deadline
    post_login(Client(), "bureau.test", PASSWORD)
    assert TwoFactor.objects.get(user=bureau).deadline == first
    assert len(_actions("account.2fa_deadline")) == 1


def test_office_account_without_app_is_refused_after_the_deadline(bureau):
    TwoFactor.objects.create(user=bureau, deadline=timezone.now() - timedelta(minutes=1))
    client = Client()
    response = post_login(client, "bureau.test", PASSWORD)
    assert response.status_code == 403
    assert "Connexion refusée" in response.content.decode()
    assert not _signed_in(client)
    assert _actions("auth.2fa_refused", "auth.login") == ["auth.2fa_refused"]


def test_direction_is_refused_too_but_a_technician_never(make_user, direction, technicien):
    """Une autre personne de la Direction peut réinitialiser la sienne ; seule, elle l'active après
    son mot de passe (``test_two_factor_alone.py``, D-720)."""
    make_user("autre.direction", role="direction")
    past = timezone.now() - timedelta(days=1)
    TwoFactor.objects.create(user=direction, deadline=past)
    TwoFactor.objects.create(user=technicien, deadline=past)
    assert post_login(Client(), "direction.test", PASSWORD).status_code == 403
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


# Code demandé -------------------------------------------------------------------------------


def test_account_with_app_gives_a_code_after_the_password(enroll, technicien):
    enroll(technicien)
    client = Client()
    session = client.session
    session["avant"] = 1
    session.save()
    client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key
    response = post_login(client, "technicien.test", PASSWORD)
    assert response.status_code == 302 and response.url == CODE_URL
    assert not _signed_in(client)
    assert client.cookies[settings.SESSION_COOKIE_NAME].value != session.session_key
    assert DEVICE_COOKIE not in response.cookies  # appareil connu : seulement au code juste
    page = client.get(CODE_URL)
    assert page.status_code == 200
    assert "Code à 6 chiffres" in page.content.decode()
    assert "no-store" in page["Cache-Control"]


def test_right_code_opens_the_session_at_the_requested_page(clock, enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    _password(client, bureau, next_url="/profil/")
    response = client.post(CODE_URL, {"code": enrolled.code()})
    assert response.status_code == 302 and response.url == "/profil/"
    assert _signed_in(client)
    assert DEVICE_COOKIE in response.cookies
    assert two_factor.TRUST_COOKIE not in response.cookies
    assert _actions("auth.login") == ["auth.login"]


def test_outside_address_is_never_the_destination(clock, enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    _password(client, bureau, next_url="https://exemple.invalid/piege")
    response = client.post(CODE_URL, {"code": enrolled.code()})
    assert response.url == "/"


def test_wrong_code_is_refused_and_journaled(clock, enroll, bureau):
    enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    response = client.post(CODE_URL, {"code": "000000"})
    assert response.status_code == 200
    # Cas limite de la spécification : au-delà de ±30 s, l'heure du téléphone est en cause.
    assert "vérifiez que l'heure du téléphone est automatique" in html.unescape(
        response.content.decode()
    )
    assert not _signed_in(client)
    assert _actions("auth.2fa_failed") == ["auth.2fa_failed"]


def _code_field(response) -> str:
    (field,) = re.findall(r'<input[^>]*name="code"[^>]*>', response.content.decode())
    return field


def test_the_cursor_waits_in_the_code_field(clock, enroll, bureau):
    """R58-8 : il fallait cliquer dans le champ à chaque connexion, alors que le code change toutes
    les 30 secondes."""
    enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    field = _code_field(client.get(CODE_URL))
    for attribute in (" autofocus", 'inputmode="numeric"', 'autocomplete="one-time-code"'):
        assert attribute in field
    # Code faux : il ne ressert pas, le champ vide attend celui qui s'affiche maintenant.
    wrong = _code_field(client.post(CODE_URL, {"code": "000000"}))
    assert " autofocus" in wrong and "value=" not in wrong
    # Un chiffre oublié : ce qui est tapé reste, à corriger.
    assert 'value="12345"' in _code_field(client.post(CODE_URL, {"code": "12345"}))


def test_the_cursor_waits_for_a_recovery_code_too(enroll, bureau):
    """Des lettres et des chiffres : le clavier habituel. Faux, il reste, à comparer au papier."""
    enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    field = _code_field(client.get(RECOVERY_URL))
    assert " autofocus" in field and "inputmode" not in field
    assert 'value="AAAAA-AAAAA"' in _code_field(client.post(RECOVERY_URL, {"code": "AAAAA-AAAAA"}))


def test_badly_typed_code_is_a_form_error_and_not_counted(enroll, bureau):
    enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    response = client.post(CODE_URL, {"code": "12ab56"})
    assert response.status_code == 200
    assert "Saisissez les 6 chiffres" in response.content.decode()
    assert TwoFactor.objects.get(user=bureau).failures == 0
    assert _actions("auth.2fa_failed") == []


def test_fifth_wrong_code_makes_the_account_wait(clock, enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    for _ in range(4):
        assert client.post(CODE_URL, {"code": "000000"}).status_code == 200
    fifth = client.post(CODE_URL, {"code": "000000"})
    assert fifth.status_code == 429
    assert "réessayez après le" in fifth.content.decode()
    blocked = client.post(CODE_URL, {"code": enrolled.code()})
    assert blocked.status_code == 429 and not _signed_in(client)


def test_code_page_without_a_pending_login_goes_back_to_the_password(enroll, bureau):
    enroll(bureau)
    for method in ("get", "post"):
        response = getattr(Client(), method)(CODE_URL, {"code": "123456"})
        assert response.status_code == 302 and response.url == LOGIN_URL
    assert Client().get(f"{CODE_URL}?code=123456").url == LOGIN_URL


def test_pending_login_expires_after_ten_minutes(clock, enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    session = client.session
    session["fildeau_2fa_pending"]["at"] -= 11 * 60
    session.save()
    response = client.post(CODE_URL, {"code": enrolled.code()})
    assert response.status_code == 302 and response.url == LOGIN_URL
    assert not _signed_in(client)
    assert "La connexion a expiré" in client.get(LOGIN_URL).content.decode()


@pytest.mark.parametrize("change", ["password", "deactivated", "sessions_closed", "reset"])
def test_pending_login_ends_when_the_account_changes(clock, enroll, bureau, direction, change):
    enrolled = enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    if change == "password":
        bureau.set_password("Autre-Mot-De-Passe-2026!")
        bureau.save()
    elif change == "deactivated":
        bureau.is_active = False
        bureau.save()
    elif change == "sessions_closed":
        bureau.sessions_revoked_at = timezone.now() + timedelta(seconds=1)
        bureau.save()
    else:
        two_factor.reset(bureau, actor=direction)
    response = client.post(CODE_URL, {"code": enrolled.code()})
    assert response.status_code == 302 and response.url == LOGIN_URL
    assert not _signed_in(client)


def test_unreadable_secret_shows_a_message_never_an_error(clock, enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    TwoFactor.objects.filter(user=bureau).update(secret="jeton-abime")
    response = client.post(CODE_URL, {"code": enrolled.code()})
    assert response.status_code == 200
    assert "demandez à la Direction de la réinitialiser" in response.content.decode()


# Code de secours ----------------------------------------------------------------------------


def test_recovery_code_opens_the_session_and_says_how_many_are_left(enroll, bureau):
    enrolled = enroll(bureau)
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    assert client.get(RECOVERY_URL).status_code == 200
    response = client.post(RECOVERY_URL, {"code": enrolled.codes[0].lower()}, follow=True)
    assert _signed_in(client)
    assert "il vous en reste 9" in response.content.decode()
    assert _actions("auth.2fa_recovery_used") == ["auth.2fa_recovery_used"]


def test_last_recovery_codes_invite_to_make_new_ones(enroll, bureau):
    enrolled = enroll(bureau)
    for code in enrolled.codes[:8]:
        two_factor.check_code(bureau, two_factor.normalize_recovery_code(code), "recovery")
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    response = client.post(RECOVERY_URL, {"code": enrolled.codes[8]}, follow=True)
    content = response.content.decode()
    assert "il ne vous en reste que 1" in content
    assert 'href="/profil/double-authentification/codes-de-secours/"' in content


def test_the_last_recovery_code_says_that_none_is_left(enroll, bureau):
    """R-74 (D-548) : jamais « que 0 »."""
    enrolled = enroll(bureau)
    for code in enrolled.codes[:9]:
        two_factor.check_code(bureau, two_factor.normalize_recovery_code(code), "recovery")
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    response = client.post(RECOVERY_URL, {"code": enrolled.codes[9]}, follow=True)
    content = response.content.decode()
    assert "Code de secours accepté ; c'était le dernier." in content
    assert 'href="/profil/double-authentification/codes-de-secours/"' in content


def test_used_recovery_code_is_refused(enroll, bureau):
    enrolled = enroll(bureau)
    two_factor.check_code(bureau, two_factor.normalize_recovery_code(enrolled.codes[0]), "recovery")
    client = Client()
    post_login(client, "bureau.test", PASSWORD)
    response = client.post(RECOVERY_URL, {"code": enrolled.codes[0]})
    assert response.status_code == 200 and not _signed_in(client)
    content = html.unescape(response.content.decode())
    assert "Code incorrect." in content and "heure du téléphone" not in content


# Appareil reconnu ---------------------------------------------------------------------------


def _remembered_client(enrolled, user):
    client = Client()
    _password(client, user)
    response = client.post(CODE_URL, {"code": enrolled.code(), "remember": "on"})
    cookie = response.cookies[two_factor.TRUST_COOKIE]
    assert cookie["path"] == LOGIN_URL and cookie["httponly"]
    assert int(cookie["max-age"]) == 30 * 24 * 3600
    client.post("/deconnexion/")
    return client


def test_remembered_device_skips_the_code_for_this_account_only(clock, enroll, bureau, direction):
    client = _remembered_client(enroll(bureau), bureau)
    enroll(direction)
    response = _password(client, bureau)
    assert response.status_code == 302 and response.url == "/"
    assert _signed_in(client)
    assert _actions("auth.2fa_trusted_device") == ["auth.2fa_trusted_device"]
    client.post("/deconnexion/")
    assert _password(client, direction).url == CODE_URL


@pytest.mark.parametrize("change", ["sessions_closed", "new_phone", "reset"])
def test_remembered_device_is_forgotten_after_a_security_change(
    clock, enroll, bureau, direction, change
):
    enrolled = enroll(bureau)
    client = _remembered_client(enrolled, bureau)
    later = timezone.now() + timedelta(seconds=1)
    if change == "sessions_closed":
        bureau.sessions_revoked_at = later
        bureau.save()
    elif change == "new_phone":
        TwoFactor.objects.filter(user=bureau).update(confirmed_at=later)
    else:
        two_factor.reset(bureau, actor=direction)
        enroll(bureau, activated=later)
    response = _password(client, bureau)
    assert response.url == CODE_URL and not _signed_in(client)


def test_forged_trusted_cookie_is_ignored(enroll, bureau):
    enroll(bureau)
    client = Client()
    client.cookies[two_factor.TRUST_COOKIE] = f"[[{bureau.pk}, 9999999999]]"
    assert _password(client, bureau).url == CODE_URL
