"""Gestes du bureau sur un sous-traitant (spec 018, T022 ; FR-003, FR-004, FR-010, FR-012,
D-164, D-300).

« Mettre fin à l'accès » (POST seulement : fin d'accès à hier, sessions fermées, appareils
reconnus caducs, appareils des notifications retirés, journal), accès rétabli par une
nouvelle date (double authentification gardée), deux changements simultanés de la fin
d'accès, nouveau mot de passe provisoire, réinitialisation de la double authentification ;
un employé n'y existe pas ; technicien et sous-traitant → 403. Données fictives.
"""

import html
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import TwoFactor, User
from apps.core.models import AuditEntry
from apps.notifications.models import Device
from apps.subcontractors import services
from tests import factories
from tests.accounts.test_account_management import PROVISIONAL
from tests.locks import race
from tests.notifications.test_services import POINT, SIXTEEN

pytestmark = pytest.mark.django_db

LIST = "/chantiers/sous-traitants/"


def url(person, action: str = "") -> str:
    return f"{LIST}{person.pk}/{action}"


def day(offset: int):
    return timezone.localdate() + timedelta(days=offset)


def device(user, number: int = 1) -> Device:
    return Device.objects.create(
        user=user,
        endpoint=f"https://fcm.googleapis.com/fcm/send/appareil-{user.pk}-{number}",
        p256dh=POINT,
        auth=SIXTEEN,
        name="Chrome sur Android",
    )


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_end_access_is_a_post_only(office, subcontractor):
    assert office.get(url(subcontractor, "fin-acces/")).status_code == 405
    subcontractor.refresh_from_db()
    assert subcontractor.access_open()


def test_end_access_closes_everything_at_once(
    office, bureau, subcontractor, subcontractor_client, technicien
):
    before = subcontractor.access_ends_on
    started = timezone.now()
    device(subcontractor), device(subcontractor, 2)
    kept = device(technicien)
    assert subcontractor_client.get("/sous-traitant/").status_code == 200
    response = office.post(url(subcontractor, "fin-acces/"))
    assert response.status_code == 302 and response.url == url(subcontractor)
    subcontractor.refresh_from_db()
    assert subcontractor.access_ends_on == day(-1)
    assert subcontractor.sessions_revoked_at >= started  # appareils reconnus caducs (D-164)
    assert not Device.objects.filter(user=subcontractor).exists()
    assert Device.objects.filter(pk=kept.pk).exists()
    entry = AuditEntry.objects.get(action="subcontractor.end_access")
    assert (entry.actor, entry.object_id) == (bureau, str(subcontractor.pk))
    assert entry.old_value == before.isoformat()
    # Sa session ouverte se ferme à sa requête suivante.
    after = subcontractor_client.get("/sous-traitant/")
    assert after.status_code == 302 and after.url.startswith("/connexion/")
    page = html.unescape(office.get(url(subcontractor)).content.decode())
    assert f"Accès terminé le {day(0):%d.%m.%Y}" in page  # le jour du geste (R40-6, D-685)
    assert "Mettre fin à l'accès" not in page  # déjà terminé


def test_ending_an_ended_access_changes_nothing(office, firm):
    ended = factories.subcontractor(firm, ends_on=day(-10))
    office.post(url(ended, "fin-acces/"))
    ended.refresh_from_db()
    assert ended.access_ends_on == day(-10)
    assert not AuditEntry.objects.filter(action="subcontractor.end_access").exists()


def test_a_new_date_reopens_the_access_and_keeps_the_two_factor(office, subcontractor, firm):
    office.post(url(subcontractor, "fin-acces/"))
    data = {
        "prenom": subcontractor.first_name,
        "nom": subcontractor.last_name,
        "telephone": "",
        "email": "",
        "entreprise": str(firm.pk),
        "fin_acces": day(30).isoformat(),
    }
    assert office.post(url(subcontractor, "modifier/"), data).status_code == 302
    subcontractor.refresh_from_db()
    assert subcontractor.access_open() and subcontractor.access_ends_on == day(30)
    assert TwoFactor.objects.get(user=subcontractor).confirmed_at is not None


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_changes_of_the_end_the_last_wins_both_are_logged(bureau, firm):
    person = factories.subcontractor(firm, ends_on=day(10))
    company = services.CompanyChoice(firm)

    def change(offset):
        return lambda: services.update_subcontractor(
            person, actor=bureau, company=company, access_ends_on=day(offset)
        )

    race(change(40), change(80))
    person.refresh_from_db()
    assert person.access_ends_on == day(80)
    entries = AuditEntry.objects.filter(action="subcontractor.update").order_by("pk")
    assert [(e.old_value, e.new_value) for e in entries] == [
        (day(10).isoformat(), day(40).isoformat()),
        (day(40).isoformat(), day(80).isoformat()),
    ]


def test_a_new_provisional_password_closes_the_sessions(
    office, bureau, subcontractor, subcontractor_client
):
    page = office.get(url(subcontractor, "mot-de-passe/"))
    assert page.status_code == 200
    started = timezone.now()
    response = office.post(
        url(subcontractor, "mot-de-passe/"), {"password1": PROVISIONAL, "password2": PROVISIONAL}
    )
    assert response.status_code == 302 and response.url == url(subcontractor)
    subcontractor.refresh_from_db()
    assert subcontractor.check_password(PROVISIONAL) and subcontractor.must_change_password
    assert subcontractor.sessions_revoked_at >= started
    entry = AuditEntry.objects.get(action="subcontractor.password_reset")
    assert (entry.actor, entry.object_id) == (bureau, str(subcontractor.pk))
    assert (entry.field, entry.old_value, entry.new_value) == ("", "", "")
    after = subcontractor_client.get("/sous-traitant/")
    assert after.status_code == 302 and after.url.startswith("/connexion/")


def test_a_weak_or_mismatched_password_is_refused(office, subcontractor):
    password = subcontractor.password
    for first, second in (("12345", "12345"), (PROVISIONAL, PROVISIONAL + "x")):
        response = office.post(
            url(subcontractor, "mot-de-passe/"), {"password1": first, "password2": second}
        )
        assert response.status_code == 200
    subcontractor.refresh_from_db()
    assert subcontractor.password == password
    assert not AuditEntry.objects.filter(action="subcontractor.password_reset").exists()


def test_the_two_factor_reset_asks_for_a_new_activation(
    office, bureau, subcontractor, subcontractor_client
):
    assert office.get(url(subcontractor, "double-authentification/")).status_code == 405
    response = office.post(url(subcontractor, "double-authentification/"))
    assert response.status_code == 302 and response.url == url(subcontractor)
    assert not TwoFactor.objects.filter(user=subcontractor).exists()
    entry = AuditEntry.objects.get(action="account.2fa_reset")
    assert (entry.actor, entry.object_id) == (bureau, str(subcontractor.pk))
    after = subcontractor_client.get("/sous-traitant/")
    assert after.status_code == 302 and after.url.startswith("/connexion/")
    page = html.unescape(office.get(url(subcontractor)).content.decode())
    assert "Double authentification à activer" in page


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("fin-acces/", {}),
        ("mot-de-passe/", {"password1": PROVISIONAL, "password2": PROVISIONAL}),
        ("double-authentification/", {}),
    ],
)
def test_an_employee_is_not_found(office, technicien, action, data):
    password, revoked = technicien.password, technicien.sessions_revoked_at
    assert office.post(url(technicien, action), data).status_code == 404
    technicien.refresh_from_db()
    assert (technicien.password, technicien.sessions_revoked_at) == (password, revoked)
    assert technicien.access_ends_on is None


@pytest.mark.parametrize("viewer", ["technicien", "subcontractor"])
def test_field_and_subcontractors_are_forbidden(request, login_client, firm, viewer):
    target = factories.subcontractor(firm, first_name="Cible")
    client = login_client(request.getfixturevalue(viewer))
    for action in ("fin-acces/", "mot-de-passe/", "double-authentification/"):
        assert client.post(url(target, action), {}).status_code == 403, action
    target.refresh_from_db()
    assert target.access_open() and target.sessions_revoked_at is None
    assert User.objects.get(pk=target.pk).password == target.password


def test_the_sheet_is_locked_while_it_is_sent(office, subcontractor):
    """Deux personnes envoient au même instant : la seconde attend, puis se compare à la première
    (D-661) ; ouvrir la page ne verrouille rien."""
    page = url(subcontractor, "modifier/")
    with CaptureQueriesContext(connection) as opened:
        assert office.get(page).status_code == 200
    with CaptureQueriesContext(connection) as sent:
        office.post(page, {})
    lock = 'FOR UPDATE OF "accounts_user"'
    assert not [query for query in opened if lock in query["sql"]]
    assert [query for query in sent if lock in query["sql"]]
