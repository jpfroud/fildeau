"""Double authentification sans délai du sous-traitant (spec 018, T014 ; FR-009, FR-010, R5,
D-307).

Sans application, un mot de passe juste n'est jamais refusé : la session s'ouvre limitée à
l'activation dès la première page, qui dit « Activez la double authentification pour
continuer. » ; seuls l'activation, le changement du mot de passe et la déconnexion restent
ouverts ; un mot de passe provisoire se change d'abord. Après l'activation : code ou code de
secours à chaque connexion. Réinitialisation par le bureau : sessions fermées, appareil reconnu
oublié, activation de nouveau à la connexion suivante. Données fictives.
"""

from datetime import timedelta

import pyotp
import pytest
from django.contrib.auth import SESSION_KEY
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor
from apps.core.models import AuditEntry
from tests import factories
from tests.accounts.conftest import pending_secret
from tests.conftest import PASSWORD, post_login
from tests.subcontractors.conftest import activate_two_factor

pytestmark = pytest.mark.django_db

CONTINUE = "Activez la double authentification pour continuer."
NEW_PASSWORD = "Nouveau-Robinet-Fictif-2027!"


@pytest.fixture
def newcomer(firm):
    """Sous-traitant sans application, mot de passe déjà changé."""
    return factories.subcontractor(firm, password=PASSWORD)


def _signed_in(client) -> bool:
    return SESSION_KEY in client.session


def _activation() -> str:
    return reverse("accounts:two_factor")


def _code(secret: str) -> str:
    return pyotp.TOTP(secret).now()


# --- Sans application ----------------------------------------------------------------------


@pytest.mark.parametrize("since", [None, timedelta(days=30)], ids=["première", "un mois après"])
def test_without_app_a_right_password_is_never_refused(newcomer, since):
    if since is not None:
        # Date limite posée à une connexion d'il y a un mois, toujours sans application.
        TwoFactor.objects.create(user=newcomer, deadline=timezone.now() - since)
    client = Client()
    response = post_login(client, newcomer.username, PASSWORD)
    assert response.status_code == 302
    assert _signed_in(client)
    assert not AuditEntry.objects.filter(action="auth.2fa_refused").exists()
    # Aucun délai pour ce rôle : la date limite est l'instant de la première connexion.
    assert TwoFactor.objects.get(user=newcomer).deadline <= timezone.now()


def test_the_first_page_is_the_activation_and_says_why(newcomer):
    client = Client()
    response = post_login(client, newcomer.username, PASSWORD)
    first = client.get(response["Location"], follow=True)
    assert first.redirect_chain == [(_activation(), 302)]
    content = first.content.decode()
    assert CONTINUE in content
    # Ni le rappel du délai des comptes du bureau, ni « délai dépassé » : il n'en a aucun.
    assert "la connexion sera refusée" not in content
    assert "délai" not in content.lower()
    # Aucune autre page ne s'ouvre avant l'activation : ni retour ni « Annuler ».
    assert "Annuler" not in content and 'class="back"' not in content


CLOSED = ("home", "accounts:profile", "search", "staff:list", "accounts:list")


def test_only_the_activation_the_password_change_and_the_logout_stay_open(newcomer):
    client = Client()
    post_login(client, newcomer.username, PASSWORD)
    assert client.get(_activation()).status_code == 200
    assert client.get(reverse("accounts:password_change")).status_code == 200
    for name in CLOSED:
        response = client.get(reverse(name))
        assert (response.status_code, response["Location"]) == (302, _activation()), name
    posted = client.post(reverse("accounts:profile"))
    assert (posted.status_code, posted["Location"]) == (302, _activation())
    htmx = client.get(reverse("accounts:profile"), HTTP_HX_REQUEST="true")
    assert htmx["HX-Redirect"] == _activation()
    assert client.post(reverse("accounts:logout")).status_code == 302
    assert not _signed_in(client)


def test_the_provisional_password_comes_before_the_activation(firm):
    newcomer = factories.subcontractor(firm, password=PASSWORD, must_change_password=True)
    client = Client()
    post_login(client, newcomer.username, PASSWORD)
    change = reverse("accounts:password_change")
    assert client.get(reverse("home"))["Location"] == change
    assert client.get(_activation())["Location"] == change
    changed = client.post(
        change,
        {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )
    assert changed.status_code == 302
    assert client.get(reverse("home"))["Location"] == _activation()
    assert client.get(_activation()).status_code == 200


# --- Après l'activation --------------------------------------------------------------------


def test_after_the_activation_each_login_asks_for_a_code_or_a_recovery_code(newcomer):
    secret = activate_two_factor(newcomer)
    codes = two_factor._new_codes(newcomer)
    client = Client()
    assert post_login(client, newcomer.username, PASSWORD)["Location"] == reverse(
        "accounts:login_code"
    )
    assert not _signed_in(client)
    done = client.post(reverse("accounts:login_code"), {"code": _code(secret)})
    assert done.status_code == 302 and _signed_in(client)
    assert client.get(reverse("accounts:profile")).status_code == 200

    other = Client()
    assert post_login(other, newcomer.username, PASSWORD)["Location"] == reverse(
        "accounts:login_code"
    )
    rescued = other.post(reverse("accounts:login_recovery"), {"code": codes[0]})
    assert rescued.status_code == 302 and _signed_in(other)


def test_a_reset_closes_the_sessions_forgets_the_device_and_asks_to_activate_again(
    newcomer, bureau
):
    secret = activate_two_factor(newcomer)
    client = Client()
    post_login(client, newcomer.username, PASSWORD)
    client.post(reverse("accounts:login_code"), {"code": _code(secret), "remember": "on"})
    assert two_factor.TRUST_COOKIE in client.cookies
    assert client.get(reverse("accounts:profile")).status_code == 200

    two_factor.reset(newcomer, actor=bureau)

    closed = client.get(reverse("accounts:profile"))
    assert closed.status_code == 302
    assert closed["Location"].startswith(reverse("accounts:login"))
    assert not _signed_in(client)
    # Connexion suivante, cookie de l'appareil reconnu encore là : activation de nouveau.
    assert post_login(client, newcomer.username, PASSWORD).status_code == 302
    assert client.get(reverse("home"))["Location"] == _activation()
    client.get(_activation())
    activated = client.post(
        _activation(), {"action": "activate", "code": _code(pending_secret(newcomer))}
    )
    assert activated.status_code == 200
    assert two_factor.is_active(newcomer)
    client.post(reverse("accounts:logout"))
    # L'appareil reconnu avant la réinitialisation ne dispense plus du code.
    assert post_login(client, newcomer.username, PASSWORD)["Location"] == reverse(
        "accounts:login_code"
    )
