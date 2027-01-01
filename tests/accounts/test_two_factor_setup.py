"""Activation, changement de téléphone, codes de secours et délai en session (US4, US5)."""

import html
import re
from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts import two_factor
from apps.accounts.models import RecoveryCode, TwoFactor
from apps.core.models import AuditEntry
from tests.accounts.conftest import (
    CODES_URL,
    REPLACE_URL,
    TWO_FACTOR_URL,
    code_for,
    pending_secret,
)

pytestmark = pytest.mark.django_db
GATE_LABEL = "Code de l'application ou code de secours"


def _text(response) -> str:
    """Contenu de la page, apostrophes et accents des libellés déséchappés."""
    return html.unescape(response.content.decode())


def _set_deadline(client, user, deadline, reminded="2000-01-01"):
    TwoFactor.objects.update_or_create(user=user, defaults={"deadline": deadline})
    session = client.session
    session["fildeau_2fa_deadline"] = {"deadline": deadline.timestamp(), "reminded": reminded}
    session.save()


# Activation ---------------------------------------------------------------------------------


def test_setup_page_shows_the_qr_code_the_key_and_the_app_link(login_client, technicien):
    response = login_client(technicien).get(TWO_FACTOR_URL)
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    content = response.content.decode()
    secret = pending_secret(technicien)
    assert len(secret) == 32  # 160 bits
    assert "<svg" in content and 'role="img"' in content
    assert two_factor.group_key(secret) in content
    assert "otpauth://totp/" in content and "technicien.test" in content
    assert secret not in TwoFactor.objects.get(user=technicien).pending_secret
    assert "Facultative pour votre rôle" in content


def test_reloading_the_setup_page_keeps_the_same_key(login_client, bureau):
    client = login_client(bureau)
    client.get(TWO_FACTOR_URL)
    first = pending_secret(bureau)
    client.get(TWO_FACTOR_URL)
    assert pending_secret(bureau) == first


def test_a_key_shown_in_another_session_never_becomes_the_active_app(clock, login_client, bureau):
    """Revue de sécurité de la PR 29 : quelqu'un qui connaît le mot de passe pendant le délai
    copie la clé sans l'activer ; la personne ouvre ensuite la page et l'active : la clé copiée
    ne donne aucun code valable."""
    intruder = login_client(bureau)
    intruder.get(TWO_FACTOR_URL)
    copied = pending_secret(bureau)
    owner = login_client(bureau)
    owner.get(TWO_FACTOR_URL)
    shown = pending_secret(bureau)
    assert shown != copied
    response = owner.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(shown)})
    assert "Vos codes de secours" in _text(response)
    assert two_factor._decrypt(TwoFactor.objects.get(user=bureau).secret)[0] == shown


def test_activation_from_a_session_that_did_not_show_the_current_key_is_refused(
    clock, login_client, bureau
):
    """La clé en attente a été remplacée par un affichage ailleurs : rien n'est activé, même avec
    un code juste de cette clé, et la page explique qu'il faut scanner le nouveau code."""
    first = login_client(bureau)
    first.get(TWO_FACTOR_URL)
    other = login_client(bureau)
    other.get(TWO_FACTOR_URL)
    current = pending_secret(bureau)
    response = first.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(current)})
    assert response.status_code == 200
    assert "La clé a changé, car cette page a été ouverte ailleurs" in _text(response)
    assert not two_factor.is_active(bureau)
    assert pending_secret(bureau) != current  # nouvelle clé pour cette session
    assert not AuditEntry.objects.filter(action="account.2fa_enabled").exists()


def test_wrong_setup_code_is_refused(login_client, bureau):
    client = login_client(bureau)
    client.get(TWO_FACTOR_URL)
    response = client.post(TWO_FACTOR_URL, {"action": "activate", "code": "000000"})
    assert response.status_code == 200
    assert "Code incorrect : vérifiez que l'heure du téléphone" in _text(response)
    assert not two_factor.is_active(bureau)


def test_right_code_activates_and_shows_ten_recovery_codes_once(clock, login_client, bureau):
    client = login_client(bureau)
    client.get(TWO_FACTOR_URL)
    secret = pending_secret(bureau)
    response = client.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(secret)})
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    shown = response.context["codes"]
    assert len(shown) == 10
    content = response.content.decode()
    # Une seule fois dans la page : « Copier » et « Enregistrer » partent de la liste (R58-9).
    assert all(content.count(code) == 1 for code in shown)
    record = TwoFactor.objects.get(user=bureau)
    assert record.confirmed_at is not None and record.pending_secret == ""
    assert record.deadline is None
    assert two_factor._decrypt(record.secret)[0] == secret
    assert RecoveryCode.objects.filter(user=bureau).count() == 10
    assert AuditEntry.objects.filter(action="account.2fa_enabled", actor=bureau).count() == 1
    again = client.get(TWO_FACTOR_URL).content.decode()
    assert "Activée" in again and not any(code in again for code in shown)


def test_stale_activation_tab_cannot_swap_an_active_phone(clock, login_client, enroll, bureau):
    enrolled = enroll(bureau)
    other = "B" * 32
    TwoFactor.objects.filter(user=bureau).update(pending_secret=two_factor._encrypt(other))
    client = login_client(bureau)
    response = client.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(other)})
    assert response.status_code == 200  # page d'état, rien n'a changé
    record = TwoFactor.objects.get(user=bureau)
    assert two_factor._decrypt(record.secret)[0] == enrolled.secret


# Délai en session (TwoFactorPolicyMiddleware) -----------------------------------------------


def test_daily_reminder_shows_once_a_day_and_never_in_partial_pages(login_client, bureau):
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() + timedelta(days=3))
    page = reverse("interventions:list")
    partial = client.get(page, HTTP_HX_REQUEST="true")
    assert "Activez la double authentification" not in partial.content.decode()
    first = client.get(page).content.decode()
    assert "Activez la double authentification avant le" in first
    assert "Activez la double authentification" not in client.get(page).content.decode()


def test_the_reminder_stays_on_the_home_page_until_it_is_done(login_client, enroll, bureau):
    """P50-3 (D-720) : à l'accueil, la phrase jaune et sa date ne partent pas après la première
    page du jour ; une seule fois par affichage, et plus rien une fois l'application active."""
    client = login_client(bureau)
    deadline = timezone.now() + timedelta(days=3)
    _set_deadline(client, bureau, deadline)
    said = f"Activez la double authentification avant le {two_factor.local_datetime(deadline)}"
    client.get(reverse("interventions:list"))  # le rappel du jour est déjà donné ailleurs
    for _ in range(3):
        page = client.get("/")
        # Une fois sous le titre du bureau, une fois sous « Bonjour » au téléphone.
        assert _text(page).count(said) == 2
        assert len(page.context["messages"]) == 1
    assert "Activez la double" not in _text(client.get("/", HTTP_HX_REQUEST="true"))
    enroll(bureau)
    assert "Activez la double authentification" not in _text(client.get("/"))


def test_reminder_stops_once_the_app_is_active_from_another_session(login_client, enroll, bureau):
    """Activée sur un autre appareil : la session ouverte avant ne rappelle plus rien."""
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() + timedelta(days=3))
    enroll(bureau)
    assert "Activez la double authentification" not in _text(client.get("/"))
    assert client.session["fildeau_2fa_deadline"]["deadline"] is None


def test_reminder_stops_if_the_account_no_longer_needs_the_app(login_client, bureau):
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() + timedelta(days=3))
    bureau.role = "technicien"
    bureau.save()
    assert "Activez la double authentification" not in _text(client.get("/"))


def test_after_the_deadline_an_open_session_only_reaches_the_activation(login_client, bureau):
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() - timedelta(minutes=1))
    response = client.get("/")
    assert response.status_code == 302 and response.url == TWO_FACTOR_URL
    htmx = client.get(reverse("interventions:list"), HTTP_HX_REQUEST="true")
    assert htmx["HX-Redirect"] == TWO_FACTOR_URL
    page = client.get(TWO_FACTOR_URL)
    assert page.status_code == 200
    assert "Le délai est dépassé" in page.content.decode()
    # Aucune autre page ne s'ouvre : ni retour ni « Annuler » (comme le mot de passe provisoire).
    assert "Annuler" not in page.content.decode()
    assert 'class="back"' not in page.content.decode()
    assert client.get("/mot-de-passe/").status_code == 200
    assert client.post("/deconnexion/").status_code == 302


@pytest.mark.parametrize("htmx", [False, True])
def test_a_send_stopped_by_the_deadline_says_nothing_is_saved(login_client, bureau, htmx):
    """D-912 : la page imposée le dit, et ce message garde la saisie (core/send_check.js)."""
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() - timedelta(minutes=1))
    headers = {"HX-Request": "true"} if htmx else {}
    answer = client.post("/interventions/nouvelle/", headers=headers)
    assert answer.headers["HX-Redirect" if htmx else "Location"] == TWO_FACTOR_URL
    said = "Rien n'est enregistré : activez d'abord la double authentification"
    assert said in _text(client.get(TWO_FACTOR_URL))
    client.get("/")  # une page demandée n'est pas un envoi
    assert said not in _text(client.get(TWO_FACTOR_URL))


def test_activation_lifts_the_restriction(clock, login_client, bureau):
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() - timedelta(minutes=1))
    client.get(TWO_FACTOR_URL)
    client.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(pending_secret(bureau))})
    assert client.get("/").status_code == 200


def test_restriction_ends_if_the_account_no_longer_needs_the_app(login_client, bureau):
    client = login_client(bureau)
    _set_deadline(client, bureau, timezone.now() - timedelta(minutes=1))
    bureau.role = "technicien"
    bureau.save()
    assert client.get("/").status_code == 200


def test_session_opened_before_the_lot_gets_its_week_at_its_first_request(bureau):
    """D-162 : une session vit jusqu'à 30 jours ; sans repère (ouverte avant la mise en ligne),
    son délai part de sa première requête, comme à une connexion, et n'est fixé qu'une fois."""
    client = Client()
    client.force_login(bureau)
    page = reverse("interventions:list")
    assert "Activez la double authentification avant le" in _text(client.get(page))
    assert TwoFactor.objects.get(user=bureau).deadline > timezone.now() + timedelta(days=6)
    assert "Activez la double authentification" not in _text(client.get(page))  # une fois par jour
    other = Client()
    other.force_login(bureau)
    other.get("/")
    assert AuditEntry.objects.filter(action="account.2fa_deadline").count() == 1


def test_session_opened_before_the_lot_is_limited_once_the_deadline_has_passed(bureau):
    TwoFactor.objects.create(user=bureau, deadline=timezone.now() - timedelta(days=1))
    client = Client()
    client.force_login(bureau)
    response = client.get("/")
    assert response.status_code == 302 and response.url == TWO_FACTOR_URL


def test_sessions_without_a_mark_change_nothing_for_others(technicien, bureau, enroll):
    """Technicien sans application, ou application déjà active : rien à demander."""
    enroll(bureau)
    for user in (technicien, bureau):
        client = Client()
        client.force_login(user)
        assert "Activez la double authentification" not in _text(client.get("/"))
    assert not TwoFactor.objects.filter(user=technicien).exists()
    assert TwoFactor.objects.get(user=bureau).deadline is None


# Changement de téléphone --------------------------------------------------------------------


def test_new_phone_needs_a_recent_code_then_replaces_the_old_one(
    clock, login_client, enroll, bureau
):
    enrolled = enroll(bureau)
    client = login_client(bureau)
    gate = client.get(REPLACE_URL)
    assert GATE_LABEL in _text(gate)
    assert client.post(REPLACE_URL, {"action": "activate", "code": "123456"}).status_code == 200
    assert not TwoFactor.objects.get(user=bureau).pending_secret
    confirmed = client.post(REPLACE_URL, {"action": "confirm", "code": enrolled.code()})
    assert confirmed.status_code == 302 and confirmed.url == REPLACE_URL
    assert "<svg" in client.get(REPLACE_URL).content.decode()
    new_secret = pending_secret(bureau)
    # L'ancien téléphone vaut toujours jusqu'au code juste du nouveau.
    assert two_factor._decrypt(TwoFactor.objects.get(user=bureau).secret)[0] == enrolled.secret
    clock.advance(30)
    done = client.post(REPLACE_URL, {"action": "activate", "code": code_for(new_secret)})
    assert done.status_code == 302 and done.url == TWO_FACTOR_URL
    record = TwoFactor.objects.get(user=bureau)
    assert two_factor._decrypt(record.secret)[0] == new_secret
    assert RecoveryCode.objects.filter(user=bureau).count() == 10  # codes de secours gardés
    assert AuditEntry.objects.filter(action="account.2fa_replaced").count() == 1
    clock.advance(30)
    assert not two_factor.check_code(bureau, enrolled.code(), two_factor.TOTP).ok


def test_new_phone_key_shown_in_another_session_is_refused(clock, login_client, enroll, bureau):
    enrolled = enroll(bureau)
    first, other = login_client(bureau), login_client(bureau)
    for client in (first, other):
        session = client.session
        session["fildeau_2fa_checked_at"] = timezone.now().timestamp()  # code récent donné
        session.save()
    first.get(REPLACE_URL)
    other.get(REPLACE_URL)
    current = pending_secret(bureau)
    response = first.post(REPLACE_URL, {"action": "activate", "code": code_for(current)})
    assert "La clé a changé, car cette page a été ouverte ailleurs" in _text(response)
    record = TwoFactor.objects.get(user=bureau)
    assert two_factor._decrypt(record.secret)[0] == enrolled.secret
    assert not AuditEntry.objects.filter(action="account.2fa_replaced").exists()


def test_recent_check_lasts_fifteen_minutes(clock, login_client, enroll, bureau):
    enrolled = enroll(bureau)
    client = login_client(bureau)
    client.post(REPLACE_URL, {"action": "confirm", "code": enrolled.code()})
    session = client.session
    session["fildeau_2fa_checked_at"] -= 16 * 60
    session.save()
    assert GATE_LABEL in _text(client.get(REPLACE_URL))


def test_confirmation_with_a_recovery_code_uses_it_up(login_client, enroll, bureau):
    enrolled = enroll(bureau)
    client = login_client(bureau)
    response = client.post(CODES_URL, {"action": "confirm", "code": enrolled.codes[0]})
    assert response.status_code == 302 and response.url == CODES_URL
    assert RecoveryCode.objects.filter(user=bureau, used_at__isnull=True).count() == 9


@pytest.mark.parametrize("url", [REPLACE_URL, CODES_URL], ids=["changer", "codes"])
def test_confirmation_returns_to_the_page_and_never_to_another_host(
    clock, login_client, enroll, bureau, url
):
    # Adresse de retour tirée des URL de l'application, jamais de la requête : même un préfixe
    # d'adresse inattendu venu du serveur web ne mène pas ailleurs (CodeQL py/url-redirection).
    enrolled = enroll(bureau)
    client = login_client(bureau)
    response = client.post(
        url, {"action": "confirm", "code": enrolled.code()}, SCRIPT_NAME="//autre.example"
    )
    assert response.status_code == 302 and response.url == url
    assert url_has_allowed_host_and_scheme(response.url, allowed_hosts={"testserver"})


def test_wrong_confirmation_codes_count_toward_the_wait(login_client, enroll, bureau):
    enroll(bureau)
    client = login_client(bureau)
    for _ in range(4):
        client.post(REPLACE_URL, {"action": "confirm", "code": "000000"})
    fifth = client.post(REPLACE_URL, {"action": "confirm", "code": "000000"})
    assert fifth.status_code == 429


def test_pages_for_an_active_app_send_others_to_the_activation(login_client, bureau):
    client = login_client(bureau)
    for url in (REPLACE_URL, CODES_URL):
        response = client.get(url)
        assert response.status_code == 302 and response.url == TWO_FACTOR_URL


# Codes de secours gardés (R58-9, D-724) -------------------------------------------------------


def test_the_codes_are_kept_before_leaving_the_page(clock, login_client, bureau):
    """« J'ai noté mes codes » se touchait sans les avoir gardés : une case le demande d'abord. Le
    fichier ne dit pas à qui sont les codes, et l'envoi ne transmet rien."""
    client = login_client(bureau)
    client.get(TWO_FACTOR_URL)
    code = code_for(pending_secret(bureau))
    page = _text(client.post(TWO_FACTOR_URL, {"action": "activate", "code": code}))
    (form,) = re.findall(r'<form class="codes-done".*?</form>', page, re.DOTALL)
    assert '<input type="checkbox" id="codes-kept" required>' in form
    assert "Je les ai gardés dans un endroit\u00a0sûr" in form
    assert form.index('id="codes-kept"') < form.index("J'ai noté mes codes")
    assert ' method="get" action="/"' in form and " name=" not in form
    (kept,) = re.findall(r'<ol class="recovery-codes"[^>]*>', page)
    today = f"{timezone.localdate():%d.%m.%Y}"
    assert f'data-title="Fildeau, codes de secours du {today}"' in kept
    assert bureau.username not in kept and bureau.display_name not in kept


# Nouveaux codes de secours ------------------------------------------------------------------


def test_new_recovery_codes_replace_all_the_old_ones(clock, login_client, enroll, bureau):
    enrolled = enroll(bureau)
    client = login_client(bureau)
    client.post(CODES_URL, {"action": "confirm", "code": enrolled.code()})
    page = client.get(CODES_URL).content.decode()
    assert "Il vous reste <strong>10</strong> codes de secours" in page
    response = client.post(CODES_URL, {"action": "generate"})
    assert response.status_code == 200 and "no-store" in response["Cache-Control"]
    new_codes = response.context["codes"]
    assert len(new_codes) == 10 and not set(new_codes) & set(enrolled.codes)
    old = two_factor.normalize_recovery_code(enrolled.codes[0])
    assert not two_factor.check_code(bureau, old, two_factor.RECOVERY).ok
    new = two_factor.normalize_recovery_code(new_codes[0])
    assert two_factor.check_code(bureau, new, two_factor.RECOVERY).ok
    assert AuditEntry.objects.filter(action="account.2fa_recovery_codes").count() == 1


def _cancel(url: str) -> str:
    return f'<a class="button secondary" href="{url}">Annuler</a>'


def test_each_page_can_be_left_without_changing_anything(clock, login_client, enroll, bureau):
    """D-368 : « Annuler » à droite du bouton principal, là où mène le retour de l'en-tête."""
    client = login_client(bureau)
    page = client.get(TWO_FACTOR_URL).content.decode()
    assert '<a class="back" href="/profil/">' in page and _cancel("/profil/") in page
    enrolled = enroll(bureau)
    back = f'<a class="back" href="{TWO_FACTOR_URL}">'
    for url in (REPLACE_URL, CODES_URL):  # le code récent demandé d'abord
        page = client.get(url).content.decode()
        assert back in page and _cancel(TWO_FACTOR_URL) in page, url
    client.post(REPLACE_URL, {"action": "confirm", "code": enrolled.code()})
    for url in (REPLACE_URL, CODES_URL):  # puis la page elle-même
        page = client.get(url).content.decode()
        assert back in page and _cancel(TWO_FACTOR_URL) in page, url


def test_profile_shows_the_state(login_client, bureau, enroll):
    client = login_client(bureau)
    content = client.get("/profil/").content.decode()
    assert "Double authentification" in content and "Pas encore demandée" in content
    enroll(bureau)
    assert "Activée" in client.get("/profil/").content.decode()


def test_the_button_that_changes_the_phone_says_it_in_three_words(
    clock, login_client, enroll, bureau
):
    """R-73 (D-548) : comme la ligne qui ouvre la page ; sur une seule ligne au téléphone."""
    enrolled = enroll(bureau)
    client = login_client(bureau)
    client.post(REPLACE_URL, {"action": "confirm", "code": enrolled.code()})
    page = client.get(REPLACE_URL).content.decode()
    assert '<button type="submit" class="cta i-check">Changer de téléphone</button>' in page


def test_no_recovery_code_left_stands_out(login_client, enroll, bureau):
    """R-74 (D-548) : « 0 sur 10 » se lisait comme une simple information."""
    enrolled = enroll(bureau)
    client = login_client(bureau)
    none_left = '<p class="notice">Plus aucun code de secours&nbsp;: créez-en de nouveaux.</p>'
    page = client.get(TWO_FACTOR_URL).content.decode()
    assert "Codes de secours restants&nbsp;: <strong>10</strong> sur 10." in page
    assert none_left not in page
    for code in enrolled.codes:
        two_factor.check_code(bureau, two_factor.normalize_recovery_code(code), two_factor.RECOVERY)
    page = client.get(TWO_FACTOR_URL).content.decode()
    assert none_left in page and "Codes de secours restants" not in page


def test_a_technician_chooses_it_and_cannot_turn_it_off_alone(login_client, technicien, enroll):
    """US5 : facultative, puis comme pour le bureau ; seule la Direction la retire (D-166)."""
    client = login_client(technicien)
    assert "Pas activée (facultative)" in _text(client.get("/profil/"))
    enroll(technicien)
    status = _text(client.get(TWO_FACTOR_URL))
    assert "Changer de téléphone" in status and "Nouveaux codes de secours" in status
    assert "désactiv" not in status.lower() and "supprimer" not in status.lower()
    assert client.post(TWO_FACTOR_URL, {"action": "disable"}).status_code in {200, 302}
    assert two_factor.is_active(technicien)


def test_on_a_phone_the_account_is_added_to_the_app_first(login_client, technicien):
    """D-379 (relecture de l'iPhone, A-G10, T-A31) : on ne scanne pas l'écran de son propre
    téléphone. « Ajouter à mon application » d'abord, puis la clé et « Copier la clé » ; le code
    QR, pour un autre appareil, dans un bloc qui se replie au téléphone. Un « + » pour ajouter,
    pas le combiné d'un appel (constat 43, D-615)."""
    content = login_client(technicien).get(TWO_FACTOR_URL).content.decode()
    key = two_factor.group_key(pending_secret(technicien))
    add = content.index('<a class="button i-plus" href="otpauth://totp/')
    assert add < content.index(key) < content.index('<details class="tf-qr" open>')
    assert ">Ajouter à mon application</a>" in content
    assert f'<code class="secret-key" id="tf-key">{key}</code>' in content
    assert 'data-copy="tf-key" hidden>Copier la clé</button>' in content
    assert ">Avec un autre appareil&nbsp;: code QR</summary>" in content
    assert content.count("<svg") == 1  # un seul code QR, donc un seul titre « qr-title »
    assert "Sur ce téléphone même" not in content


def test_the_profile_shows_the_deadline_under_the_name_as_a_state(login_client, bureau):
    """A-G16 : « À activer avant le … » sous « Double authentification », dans la pastille
    jaune des alertes, et non plus en petit gris poussé à droite."""
    content = login_client(bureau).get("/profil/").content.decode()
    label = content.index('<span class="row-label">Double authentification<span class="row-state">')
    assert content.index('<span class="status ', label) < content.index("</a>", label)
