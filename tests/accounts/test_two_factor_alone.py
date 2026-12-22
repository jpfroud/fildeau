"""La seule personne de la Direction, délai de la double authentification passé (D-720).

Personne d'autre ne peut réinitialiser la sienne : après son mot de passe, elle l'active d'abord,
comme un sous-traitant ou une session restée ouverte, et rien d'autre ne s'ouvre avant la fin. Dès
qu'une autre personne de la Direction peut le faire, la connexion est refusée comme avant.
"""

import html
from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import PROVISIONAL_AGE, TwoFactor
from apps.core.models import AuditEntry, SiteSettings
from tests.accounts.conftest import CODE_URL, TWO_FACTOR_URL, code_for, pending_secret
from tests.conftest import LOGIN_URL, PASSWORD, post_login

pytestmark = pytest.mark.django_db

REFUSED = "Connexion refusée : la double authentification n'a pas été activée dans les 7 jours."
OVERDUE = "Le délai est dépassé"
LATE = "auth.2fa_late_setup"


def _late(user, days: int = 1) -> None:
    """Le délai de sept jours est passé, sans application."""
    TwoFactor.objects.update_or_create(
        user=user, defaults={"deadline": timezone.now() - timedelta(days=days)}
    )


def _signed_in(client) -> bool:
    return "_auth_user_id" in client.session


def _actions(user=None) -> list[str]:
    entries = AuditEntry.objects.order_by("pk")
    if user is not None:
        entries = entries.filter(object_type="account", object_id=str(user.pk))
    return list(entries.values_list("action", flat=True))


# Personne d'autre : l'activation d'abord ------------------------------------------------------


def test_the_only_direction_account_sets_it_up_after_the_password(clock, direction):
    _late(direction, days=9)
    client = Client()
    response = post_login(client, "direction.test", PASSWORD)
    assert response.status_code == 302
    page = client.get(response.url, follow=True)
    assert page.redirect_chain == [(TWO_FACTOR_URL, 302)]
    content = page.content.decode()
    assert OVERDUE in content and "<svg" in content
    # Aucune autre page ne s'ouvre : ni retour ni « Annuler ».
    assert 'class="back"' not in content and "Annuler" not in content
    # Le journal dit pourquoi elle est entrée, avant la connexion elle-même.
    assert _actions(direction) == [LATE, "auth.login"]

    done = client.post(
        TWO_FACTOR_URL, {"action": "activate", "code": code_for(pending_secret(direction))}
    )
    assert "Vos codes de secours" in done.content.decode()
    assert client.get("/").status_code == 200
    assert client.get(reverse("site_settings")).status_code == 200
    assert _actions(direction)[-1] == "account.2fa_enabled"

    # Ensuite, comme tout le monde : le code après le mot de passe.
    again = Client()
    assert post_login(again, "direction.test", PASSWORD).url == CODE_URL
    assert not _signed_in(again)


def test_nothing_else_opens_before_it_is_active(direction, technicien):
    """Une activation commencée n'ouvre rien : ni une page, ni un morceau de page, ni un envoi."""
    _late(direction)
    client = Client()
    post_login(client, "direction.test", PASSWORD)
    client.get(TWO_FACTOR_URL)  # la page est ouverte, la clé affichée
    client.post(TWO_FACTOR_URL, {"action": "activate", "code": "000000"})
    pages = [
        reverse("home"),
        reverse("site_settings"),
        reverse("staff:list"),
        reverse("accounts:profile"),
        reverse("accounts:detail", args=[technicien.pk]),
        reverse("interventions:list"),
        reverse("tables:stats"),
        reverse("notifications:list"),
        reverse("notifications:bell"),
    ]
    for url in pages:
        response = client.get(url)
        assert (response.status_code, response.url) == (302, TWO_FACTOR_URL), url
        assert client.get(url, HTTP_HX_REQUEST="true")["HX-Redirect"] == TWO_FACTOR_URL, url
    sent = client.post(reverse("site_settings"), {"company_name": "Exemple Autre SA"})
    assert (sent.status_code, sent.url) == (302, TWO_FACTOR_URL)
    assert not SiteSettings.objects.filter(company_name="Exemple Autre SA").exists()
    reset = client.post(reverse("accounts:password_reset", args=[technicien.pk]), {})
    assert (reset.status_code, reset.url) == (302, TWO_FACTOR_URL)
    assert not two_factor.is_active(direction)


@pytest.mark.parametrize("other", ["deactivated", "late", "provisional_ended", "office", "field"])
def test_someone_who_cannot_help_does_not_count(make_user, direction, other):
    """Compte désactivé, resté dehors comme elle, mot de passe provisoire trop ancien, ou pas de la
    Direction : cette personne ne peut pas réinitialiser la double authentification d'un compte."""
    _late(direction)
    role = {"office": "bureau", "field": "technicien"}.get(other, "direction")
    colleague = make_user("autre.personne", role=role)
    if other == "deactivated":
        colleague.is_active = False
    elif other == "late":
        _late(colleague)
    elif other == "provisional_ended":
        colleague.must_change_password = True
        colleague.provisional_since = timezone.now() - PROVISIONAL_AGE - timedelta(hours=1)
    colleague.save()
    client = Client()
    assert post_login(client, "direction.test", PASSWORD).status_code == 302
    assert _signed_in(client)
    assert client.get("/").url == TWO_FACTOR_URL


def test_a_provisional_password_is_changed_first(make_user):
    """Les deux règles à la suite : le mot de passe provisoire, puis l'activation."""
    alone = make_user("nouvelle.direction", role="direction", must_change_password=True)
    _late(alone)
    client = Client()
    assert post_login(client, "nouvelle.direction", PASSWORD).status_code == 302
    assert client.get("/", follow=True).redirect_chain == [("/mot-de-passe/", 302)]
    chosen = "Nouveau-Siphon-2027!"
    page = client.post(
        "/mot-de-passe/",
        {"old_password": PASSWORD, "new_password1": chosen, "new_password2": chosen},
        follow=True,
    )
    assert page.redirect_chain[-1] == (TWO_FACTOR_URL, 302)


# Une autre personne de la Direction peut le faire : refus, comme avant --------------------------


@pytest.mark.parametrize("state", ["active", "in_time", "never_signed_in"])
def test_with_another_person_of_the_direction_the_login_stays_refused(
    enroll, make_user, direction, state
):
    _late(direction)
    colleague = make_user("autre.direction", role="direction")
    if state == "active":
        enroll(colleague)
    elif state == "in_time":
        deadline = timezone.now() + timedelta(hours=1)
        TwoFactor.objects.create(user=colleague, deadline=deadline)
    client = Client()
    response = post_login(client, "direction.test", PASSWORD)
    assert response.status_code == 403
    assert REFUSED in html.unescape(response.content.decode())
    assert not _signed_in(client)
    assert client.get(TWO_FACTOR_URL).url.startswith(LOGIN_URL)
    assert _actions(direction) == ["auth.2fa_refused"]


def test_two_late_people_the_first_sets_it_up_the_second_asks_her(clock, make_user, direction):
    """Toutes les deux dehors : la première entre par l'activation ; la seconde, ensuite, a de
    nouveau quelqu'un à qui demander."""
    second = make_user("autre.direction", role="direction")
    _late(direction)
    _late(second)
    client = Client()
    post_login(client, "direction.test", PASSWORD)
    client.get(TWO_FACTOR_URL)
    client.post(TWO_FACTOR_URL, {"action": "activate", "code": code_for(pending_secret(direction))})
    assert two_factor.is_active(direction)
    late = Client()
    assert post_login(late, "autre.direction", PASSWORD).status_code == 403
    assert not _signed_in(late)
    assert _actions(second) == ["auth.2fa_refused"]


@pytest.mark.parametrize("boss", ["late", "active", "none"])
def test_an_office_account_is_refused_whatever_the_direction(
    request, enroll, make_user, bureau, boss
):
    """La Direction peut toujours entrer, donc réinitialiser un compte du Bureau : sa règle ne
    change pas."""
    _late(bureau)
    if boss != "none":
        direction = request.getfixturevalue("direction")
        if boss == "late":
            _late(direction)
        else:
            enroll(direction)
    client = Client()
    assert post_login(client, "bureau.test", PASSWORD).status_code == 403
    assert not _signed_in(client)
    assert _actions(bureau) == ["auth.2fa_refused"]


# Rien ne se devine sans le bon mot de passe ------------------------------------------------------


def test_a_wrong_password_says_and_opens_nothing(direction):
    """La page est celle d'un compte qui n'existe pas, et rien n'est commencé."""
    _late(direction)
    client = Client()
    wrong = post_login(client, "direction.test", "Mauvais-Mot-De-Passe-2026!")
    unknown = post_login(Client(), "personne.inconnue", "Mauvais-Mot-De-Passe-2026!")
    assert wrong.status_code == unknown.status_code == 200
    assert not _signed_in(client)
    shown = [
        [message for messages in response.context["form"].errors.values() for message in messages]
        for response in (wrong, unknown)
    ]
    assert shown[0] == shown[1]
    assert "double authentification" not in wrong.content.decode()
    assert client.get(TWO_FACTOR_URL).url.startswith(LOGIN_URL)
    assert LATE not in _actions()
    assert not TwoFactor.objects.get(user=direction).pending_secret


def test_a_blocked_login_stays_blocked(direction):
    """Cinq mots de passe faux : même le bon n'ouvre pas l'activation avant la fin du blocage."""
    _late(direction)
    for _ in range(5):
        post_login(Client(), "direction.test", "Mauvais-Mot-De-Passe-2026!")
    client = Client()
    assert post_login(client, "direction.test", PASSWORD).status_code == 429
    assert not _signed_in(client)
    assert LATE not in _actions()
