"""Départ d'un employé (spec 010, US12, D-868, TM-161) : la Direction note son dernier jour ; son
accès se ferme le lendemain à 0 h, heure suisse, à la requête suivante, sans attendre la nuit ; son
historique reste, et le Bureau peut encore ranger sa dernière fiche de salaire. Données fictives, à
des dates figées."""

from datetime import date, datetime, timedelta

import pyotp
import pytest
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import devices
from apps.accounts.forms import INVALID_LOGIN
from apps.accounts.models import LAST_DIRECTION, User
from apps.chat import services as chat
from apps.chat.forms import active_accounts
from apps.core.models import AuditEntry
from apps.fleet.models import Vehicle
from apps.interventions.forms_planning import field_workers
from apps.interventions.meetings import proposed_people
from apps.notifications import urgent
from apps.notifications.services import direction_accounts
from apps.staff import departures, documents, purge
from apps.staff.forms import EmployeeForm
from apps.staff.models import Employee, EmployeeDocument
from apps.tables.sources import hours as month_hours
from apps.timesheets import days, weeks
from apps.worksites.forms import step_people
from tests import factories, files
from tests.conftest import PASSWORD, post_login
from tests.locks import race
from tests.seen import opened
from tests.subcontractors.conftest import GenevaClock, activate_two_factor

pytestmark = pytest.mark.django_db

# Le mercredi 30.12.2026 ; dernier jour noté le lendemain.
LAST_DAY = date(2026, 12, 31)
LAST_MINUTE = (2026, 12, 31, 23, 59)
MIDNIGHT = (2027, 1, 1, 0, 0)
MONTH = date(2026, 11, 1)
ENDED = "Votre dernier jour était le 31.12.2026\u00a0: votre accès est fermé."


@pytest.fixture(autouse=True)
def geneva(monkeypatch):
    clock = GenevaClock(monkeypatch)
    clock.set(2026, 12, 30, 14, 0)
    return clock


@pytest.fixture(autouse=True)
def hired(geneva, technicien):
    """Tom Terrain, entré le 1er juin 2020."""
    Employee.objects.update_or_create(
        user=technicien, defaults={"start_date": date(2020, 6, 1), "job_title": "Monteur"}
    )
    technicien.refresh_from_db()
    return technicien


def _url(person, name="departure") -> str:
    return reverse(f"staff:{name}", args=[person.pk])


def _page(response) -> str:
    return response.content.decode().replace("&#x27;", "'")


def _said(response) -> str:
    return " ".join(str(message) for message in response.context["messages"])


def _archive(person, day=LAST_DAY, *, actor, **extra) -> None:
    departures.archive(person, day, actor=actor, **extra)
    person.refresh_from_db()


def _actions(person) -> list[str]:
    entries = AuditEntry.objects.filter(object_type="account", object_id=str(person.pk))
    entries = entries.exclude(action__startswith="auth.")
    return list(entries.order_by("pk").values_list("action", flat=True))


# Droits --------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["bureau", "technicien"])
@pytest.mark.parametrize("name", ["departure", "reinstate"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_only_the_direction_reaches_the_pages(
    request, login_client, direction, technicien_b, role, name, method
):
    _archive(technicien_b, actor=direction)
    client = login_client(request.getfixturevalue(role))
    data = {"last_day": "2026-12-31"} if method == "post" else {}
    assert getattr(client, method)(_url(technicien_b, name), data).status_code == 403
    technicien_b.refresh_from_db()
    assert technicien_b.last_day == LAST_DAY


def test_the_service_refuses_everyone_else_by_itself(bureau, direction, technicien, technicien_b):
    firm = factories.company(bureau)
    outsider = factories.subcontractor(firm)
    for actor in (bureau, technicien_b, outsider, None, AnonymousUser()):
        with pytest.raises(PermissionDenied):
            departures.archive(technicien, LAST_DAY, actor=actor)
        with pytest.raises(PermissionDenied):
            departures.reinstate(technicien, actor=actor)
    with pytest.raises(PermissionDenied):
        departures.archive(outsider, LAST_DAY, actor=direction)
    assert not User.objects.filter(last_day__isnull=False).exists()


def test_the_database_refuses_a_last_day_for_a_subcontractor(bureau):
    outsider = factories.subcontractor(factories.company(bureau))
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=outsider.pk).update(last_day=LAST_DAY)


def test_nobody_archives_their_own_card(direction, login_client):
    client = login_client(direction)
    assert "Archiver l'employé" not in _page(client.get(_url(direction, "detail")))
    for method in ("get", "post"):
        response = getattr(client, method)(_url(direction), {"last_day": "2026-12-31"}, follow=True)
        assert departures.OWN_ACCOUNT in _said(response)
    with pytest.raises(ValidationError):
        departures.archive(direction, LAST_DAY, actor=direction)
    direction.refresh_from_db()
    assert direction.last_day is None


def test_someone_of_the_direction_always_stays(direction, make_user, login_client):
    """Une Direction qui part déjà ne compte plus : l'autre ne s'archive pas, ne se désactive pas
    et ne change pas de rôle."""
    other = make_user("dora", role="direction", first_name="Dora", last_name="Exemple")
    _archive(direction, actor=other)
    with pytest.raises(ValidationError, match="Personne d'autre de la Direction"):
        departures.archive(other, LAST_DAY, actor=direction)
    client = login_client(direction)
    assert LAST_DIRECTION in _page(client.post(_url(other), {"last_day": "2026-12-31"}))
    answer = client.post(reverse("accounts:deactivate", args=[other.pk]), follow=True)
    assert LAST_DIRECTION in _said(answer)
    detail = reverse("accounts:detail", args=[other.pk])
    assert LAST_DIRECTION in _page(client.post(detail, opened(client, detail) | {"role": "bureau"}))
    other.refresh_from_db()
    assert (other.is_active, other.role, other.last_day) == (True, "direction", None)


@pytest.mark.django_db(transaction=True)
def test_two_directions_who_archive_each_other_never_both_pass(direction, make_user):
    other = make_user("dora", role="direction")
    yesterday = timezone.localdate()
    for person in (direction, other):
        Employee.objects.filter(user=person).update(start_date=date(2020, 1, 1))
    outcomes = race(
        lambda: departures.archive(other, yesterday, actor=direction),
        lambda: departures.archive(direction, yesterday, actor=other),
    )
    assert outcomes == {"first": True, "second": [LAST_DIRECTION]}


# La page et les dates --------------------------------------------------------------------------


def test_the_page_says_what_happens_and_changes_nothing(direction, technicien, login_client):
    factories.planned(direction, [technicien], date(2027, 1, 5))
    client = login_client(direction)
    assert _url(technicien) in _page(client.get(_url(technicien, "detail")))
    page = _page(client.get(_url(technicien)))
    assert 'value="2026-12-30"' in page
    assert "Encore à son nom" in page
    assert "intervention à venir ou en cours" in page
    assert "Tout son historique est gardé" in page
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (None, True)
    assert _actions(technicien) == []


@pytest.mark.parametrize(
    ("day", "said"),
    [
        ("2020-05-31", "avant son entrée en fonction, le 01.06.2020"),
        ("2028-01-01", "Choisissez une date jusqu'au 31.12.2027."),
        ("", "obligatoire"),
        ("31/99/2026", "date"),
    ],
)
def test_an_unreasonable_date_is_refused(direction, technicien, login_client, day, said):
    response = login_client(direction).post(_url(technicien), {"last_day": day})
    assert response.status_code == 200
    assert said in _page(response)
    technicien.refresh_from_db()
    assert technicien.last_day is None


def test_without_a_start_date_the_account_s_creation_is_the_limit(direction, technicien):
    Employee.objects.filter(user=technicien).update(start_date=None)
    joined = timezone.localdate(technicien.date_joined)
    with pytest.raises(ValidationError, match="création de son compte"):
        departures.archive(technicien, joined - timedelta(days=1), actor=direction)


def test_a_past_date_closes_the_account_at_once(direction, technicien, login_client):
    phone = login_client(technicien)
    removed = []
    with devices.use(lambda account: removed.append(account.pk) or 1):
        response = login_client(direction).post(
            _url(technicien), {"last_day": "2026-12-29"}, follow=True
        )
    assert "est fermé" in _said(response)
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (date(2026, 12, 29), False)
    assert removed == [technicien.pk]
    assert technicien.employee.inactive_since == date(2026, 12, 30)
    assert phone.get(reverse("accounts:profile")).status_code == 302
    entry = AuditEntry.objects.get(action="employee.archive")
    assert (entry.actor, entry.object_id, entry.new_value) == (
        direction,
        str(technicien.pk),
        "2026-12-29",
    )
    assert _actions(technicien) == ["employee.archive", "account.deactivate"]


@pytest.mark.parametrize("day", [date(2026, 12, 30), LAST_DAY])
def test_today_or_later_the_access_stays_until_the_end_of_that_day(
    direction, technicien, login_client, day
):
    phone = login_client(technicien)
    page = login_client(direction).post(_url(technicien), {"last_day": day}, follow=True)
    assert f"garde son accès jusqu'au {day:%d.%m.%Y} compris" in _said(page)
    assert f"Départ le {day:%d.%m.%Y}" in _page(page)
    assert phone.get(reverse("accounts:profile")).status_code == 200
    technicien.refresh_from_db()
    assert technicien.is_active
    assert technicien.employee.inactive_since is None


def test_the_access_can_be_cut_at_once(direction, technicien, login_client):
    phone = login_client(technicien)
    client = login_client(direction)
    client.post(_url(technicien), {"last_day": "2026-12-31", "cut_now": "on"})
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (LAST_DAY, False)
    assert phone.get(reverse("accounts:profile")).status_code == 302
    page = _page(client.get(reverse("staff:list")))
    assert "Anciens employés" in page
    assert "départ le 31.12.2026" in page


# Minuit ----------------------------------------------------------------------------------------


def test_an_open_session_ends_at_midnight_without_any_night_task(
    geneva, direction, technicien, login_client
):
    _archive(technicien, actor=direction)
    geneva.set(*LAST_MINUTE)
    client = login_client(technicien)
    assert client.get(reverse("accounts:profile")).status_code == 200
    geneva.set(*MIDNIGHT)
    response = client.get(reverse("accounts:profile"), follow=True)
    assert response.redirect_chain[0][0].startswith(reverse("accounts:login"))
    assert ENDED in _said(response)
    assert SESSION_KEY not in client.session
    technicien.refresh_from_db()
    assert technicien.is_active  # la purge n'est pas passée
    policies = ("authenticated", "field", "worksite", "office_or_field")
    assert not any(technicien.allows(policy) for policy in policies)


@pytest.mark.parametrize("purged", [False, True])
def test_a_login_after_the_last_day_is_refused(geneva, direction, technicien, purged):
    _archive(technicien, actor=direction)
    geneva.set(*LAST_MINUTE)
    assert post_login(Client(), technicien.username, PASSWORD).status_code == 302
    geneva.set(*MIDNIGHT)
    if purged:
        purge.purge()
    client = Client()
    response = post_login(client, technicien.username, PASSWORD)
    assert response.status_code == 403
    assert ENDED in _page(response)
    assert SESSION_KEY not in client.session
    wrong = _page(post_login(Client(), technicien.username, "mauvais-mot-de-passe-fictif"))
    assert INVALID_LOGIN in wrong
    assert "dernier jour" not in wrong


def test_a_login_waiting_for_its_code_is_dropped_at_midnight(geneva, direction, bureau):
    Employee.objects.filter(user=bureau).update(start_date=date(2020, 1, 1))
    secret = activate_two_factor(bureau)
    _archive(bureau, actor=direction)
    geneva.set(*LAST_MINUTE)
    client = Client()
    code_page = reverse("accounts:login_code")
    assert post_login(client, bureau.username, PASSWORD)["Location"] == code_page
    geneva.set(*MIDNIGHT)
    response = client.post(code_page, {"code": pyotp.TOTP(secret).now()}, follow=True)
    assert ENDED in _said(response)
    assert SESSION_KEY not in client.session


def test_after_midnight_nobody_offers_or_alerts_that_person(
    geneva, direction, bureau, technicien, technicien_b, make_user
):
    """Entre 0 h et la purge, le compte est encore actif : chaque liste suit pourtant la date."""
    other = make_user("dora", role="direction")
    group = factories.chat_group(bureau, technicien, technicien_b)
    _archive(technicien, actor=direction)
    _archive(other, actor=direction)

    def offered() -> dict[str, bool]:
        lists = {
            "planifier": field_workers(),
            "rendez-vous": proposed_people(),
            "étape": step_people(),
            "discussion": active_accounts(),
            "urgence": urgent.available_workers(timezone.now()),
            "heures": weeks.tracked_people(),
            "message": chat._recipients(group, bureau),
        }
        return {name: technicien in people for name, people in lists.items()}

    geneva.set(2026, 12, 31, 14, 0)
    assert all(offered().values()), offered()
    assert other in direction_accounts()
    geneva.set(*MIDNIGHT)
    assert not any(offered().values()), offered()
    assert other not in direction_accounts()
    assert technicien_b in field_workers()


def test_after_midnight_the_screens_say_that_person_is_gone(
    geneva, direction, technicien, login_client
):
    """Constat de la revue : avant la purge aussi, aucun écran ne montre un compte ordinaire."""
    vehicle = Vehicle.objects.create(name="Fourgon", plate="GE 1", driver=technicien)
    pages = {
        reverse("fleet:vehicles"): "(compte désactivé)",
        reverse("fleet:vehicle", args=[vehicle.pk]): "(compte désactivé)",
        reverse("fleet:vehicle_edit", args=[vehicle.pk]): "(compte désactivé)",
        _url(technicien, "edit"): "Inactif",
    }
    _archive(technicien, actor=direction)

    def marked(client) -> dict[str, bool]:
        return {url: mark in _page(client.get(url)) for url, mark in pages.items()}

    def can_add(client) -> bool:
        return "Ajouter une absence" in _page(client.get(_url(technicien, "employee_absences")))

    client = login_client(direction)
    assert not any(marked(client).values()), marked(client)
    assert can_add(client)
    geneva.set(*MIDNIGHT)
    assert User.objects.get(pk=technicien.pk).is_active
    client = login_client(direction)
    assert all(marked(client).values()), marked(client)
    assert not can_add(client)


def test_the_night_closes_the_account_and_writes_it_down(geneva, direction, technicien):
    _archive(technicien, actor=direction)
    geneva.set(2026, 12, 31, 2, 30)
    purge.purge()
    technicien.refresh_from_db()
    assert technicien.is_active
    geneva.set(2027, 1, 1, 2, 30)
    purge.purge()
    technicien.refresh_from_db()
    assert not technicien.is_active
    assert technicien.employee.inactive_since == date(2027, 1, 1)
    entry = AuditEntry.objects.get(action="account.deactivate")
    assert (entry.actor, entry.new_value) == (None, "2026-12-31")
    geneva.set(2027, 1, 2, 2, 30)
    purge.purge()
    assert AuditEntry.objects.filter(action="account.deactivate").count() == 1
    technicien.employee.refresh_from_db()
    assert technicien.employee.inactive_since == date(2027, 1, 1)


def test_the_night_repairs_the_first_day_out(direction, technicien):
    _archive(technicien, date(2026, 12, 20), actor=direction)
    Employee.objects.filter(user=technicien).update(inactive_since=date(2026, 12, 30))
    documents.mark_departures(timezone.localdate())
    assert Employee.objects.get(user=technicien).inactive_since == date(2026, 12, 21)


# Changer la date, réintégrer --------------------------------------------------------------------


def test_the_date_changes_and_the_first_day_out_follows(direction, technicien, login_client):
    _archive(technicien, date(2026, 12, 20), actor=direction)
    client = login_client(direction)
    data = opened(client, _url(technicien)) | {"last_day": "2026-12-18"}
    client.post(_url(technicien), data)
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (date(2026, 12, 18), False)
    assert technicien.employee.inactive_since == date(2026, 12, 19)
    entry = AuditEntry.objects.get(action="employee.departure")
    assert (entry.old_value, entry.new_value) == ("2026-12-20", "2026-12-18")


def test_a_closed_access_reopens_only_when_asked(direction, technicien, login_client):
    _archive(technicien, date(2026, 12, 20), actor=direction)
    client = login_client(direction)
    data = opened(client, _url(technicien)) | {"last_day": "2027-01-15"}
    assert data["cut_now"] == "on"
    client.post(_url(technicien), data)
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (date(2027, 1, 15), False)
    data = opened(client, _url(technicien))
    del data["cut_now"]
    client.post(_url(technicien), data)
    technicien.refresh_from_db()
    assert technicien.still_here()
    assert technicien.employee.inactive_since is None


def test_the_second_direction_is_told_that_the_date_changed(
    direction, technicien, make_user, login_client
):
    other = make_user("dora", role="direction")
    first, second = login_client(direction), login_client(other)
    data_first, data_second = opened(first, _url(technicien)), opened(second, _url(technicien))
    assert first.post(_url(technicien), data_first | {"last_day": "2026-12-31"}).status_code == 302
    refused = second.post(_url(technicien), data_second | {"last_day": "2027-01-31"})
    assert "Ouvrir la dernière version" in _page(refused)
    technicien.refresh_from_db()
    assert technicien.last_day == LAST_DAY
    # Le même envoi deux fois : rien de plus au journal.
    first.post(_url(technicien), data_first | {"last_day": "2026-12-31"})
    assert AuditEntry.objects.filter(action="employee.archive").count() == 1


def test_a_former_employee_comes_back(geneva, direction, technicien, login_client):
    _archive(technicien, actor=direction)
    geneva.set(*LAST_MINUTE)
    phone = login_client(technicien)
    geneva.set(*MIDNIGHT)
    client = login_client(direction)
    page = client.get(_url(technicien, "reinstate"))
    assert "Réintégrer cet employé ?" in _page(page)
    technicien.refresh_from_db()
    assert technicien.last_day == LAST_DAY
    client.post(_url(technicien, "reinstate"), {"last_day": "2026-12-31"})
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.is_active) == (None, True)
    assert technicien.employee.inactive_since is None
    assert _actions(technicien)[-1] == "employee.reinstate"
    # La session laissée ouverte ne revient pas ; le mot de passe, si.
    assert phone.get(reverse("accounts:profile")).status_code == 302
    assert post_login(Client(), technicien.username, PASSWORD).status_code == 302


def test_a_departure_to_come_is_cancelled_without_closing_anything(
    direction, technicien, login_client
):
    _archive(technicien, actor=direction)
    phone = login_client(technicien)
    client = login_client(direction)
    assert "Annuler le départ" in _page(client.get(_url(technicien, "detail")))
    client.post(_url(technicien, "reinstate"), {"last_day": "2026-12-31"})
    technicien.refresh_from_db()
    assert technicien.last_day is None
    assert phone.get(reverse("accounts:profile")).status_code == 200


@pytest.mark.parametrize("sent", [{}, {"last_day": "2026-12-30"}])
def test_reinstating_from_an_old_page_changes_nothing(direction, technicien, login_client, sent):
    _archive(technicien, actor=direction)
    response = login_client(direction).post(_url(technicien, "reinstate"), sent, follow=True)
    assert departures.CHANGED in _said(response)
    technicien.refresh_from_db()
    assert technicien.last_day == LAST_DAY


@pytest.mark.parametrize("purged", [False, True])
def test_reopening_from_the_account_page_never_leaves_a_blocking_date(
    geneva, direction, technicien, login_client, purged
):
    _archive(technicien, actor=direction)
    geneva.set(*MIDNIGHT)
    if purged:
        purge.purge()
    client = login_client(direction)
    assert "Réactiver le compte" in _page(client.get(_account(technicien)))
    client.post(reverse("accounts:reactivate", args=[technicien.pk]))
    technicien.refresh_from_db()
    assert (technicien.last_day, technicien.still_here()) == (None, True)
    assert Employee.objects.get(user=technicien).inactive_since is None
    assert post_login(Client(), technicien.username, PASSWORD).status_code == 302


def _account(person) -> str:
    return reverse("accounts:detail", args=[person.pk])


# Listes, recherche, Bureau -----------------------------------------------------------------------


@pytest.mark.parametrize("role", ["bureau", "direction"])
@pytest.mark.parametrize("purged", [False, True])
def test_the_list_keeps_former_employees_apart(
    request, geneva, direction, technicien, technicien_b, login_client, role, purged
):
    client = login_client(request.getfixturevalue(role))
    assert "Anciens employés" not in _page(client.get(reverse("staff:list")))
    _archive(technicien, actor=direction)
    page = _page(client.get(reverse("staff:list")))
    assert "Départ le 31.12.2026" in page
    assert "Anciens employés" not in page
    geneva.set(*MIDNIGHT)
    if purged:
        purge.purge()
    client = login_client(request.getfixturevalue(role))
    current, former = _page(client.get(reverse("staff:list"))).split("Anciens employés")
    assert technicien.display_name not in current
    assert technicien_b.display_name in current
    assert technicien.display_name in former
    assert "parti le 31.12.2026" in former
    found = _page(client.get(reverse("search"), {"q": technicien.last_name}))
    assert "inactif, parti le 31.12.2026" in found
    detail = _page(client.get(_url(technicien, "detail")))
    assert "Inactif" in detail
    assert "parti le 31.12.2026" in detail


def test_an_account_only_deactivated_stays_hidden_from_the_office(
    bureau, direction, technicien, login_client
):
    technicien.is_active = False
    technicien.close_sessions("is_active")
    office = login_client(bureau)
    assert technicien.display_name not in _page(office.get(reverse("staff:list")))
    for name in ("detail", "payslips", "employee_leave", "employee_absences"):
        assert office.get(_url(technicien, name)).status_code == 404
    page = _page(login_client(direction).get(reverse("staff:list")))
    assert "Désactivé" in page
    assert "Anciens employés" not in page
    # Archivé ensuite : la date de sortie l'ouvre au Bureau, l'accès reste fermé.
    _archive(technicien, date(2026, 12, 29), actor=direction)
    assert office.get(_url(technicien, "detail")).status_code == 200
    assert not technicien.is_active


def test_the_office_files_the_last_payslip_and_nothing_else(
    bureau, direction, technicien, login_client
):
    contract = documents.add(technicien, kind="contrat", uploaded=files.pdf(), actor=direction)
    _archive(technicien, date(2026, 12, 29), actor=direction)
    office = login_client(bureau)
    data = {"month": f"{MONTH:%Y-%m}", "file": files.pdf("salaire-fictif.pdf")}
    assert office.post(_url(technicien, "payslips"), data).status_code == 302
    payslip = documents.payslips_of(technicien).get()
    args = [technicien.pk, payslip.pk]
    assert office.get(reverse("staff:payslip_file", args=args)).status_code == 200
    # Contrats et autres documents : toujours inconnus du Bureau (D-422).
    detail = _page(office.get(_url(technicien, "detail")))
    assert _url(technicien, "documents") not in detail
    assert "Archiver" not in detail
    assert "Réintégrer" not in detail
    assert office.get(_url(technicien, "documents")).status_code == 403
    for name in ("document_file", "document_remove"):
        found = office.get(reverse(f"staff:{name}", args=[technicien.pk, contract.pk]))
        assert found.status_code == 403
    crossed = reverse("staff:payslip_file", args=[technicien.pk, contract.pk])
    assert office.get(crossed).status_code == 404
    assert office.get(_url(technicien, "edit")).status_code == 403


# Historique et heures ---------------------------------------------------------------------------


def test_the_history_keeps_the_name(geneva, bureau, direction, technicien, login_client):
    work = factories.planned(direction, [technicien], date(2026, 12, 29))
    documents.add_payslip(technicien, month=MONTH, uploaded=files.pdf(), actor=bureau)
    documents.add(technicien, kind="contrat", uploaded=files.pdf(), actor=direction)
    _archive(technicien, actor=direction)
    geneva.set(2027, 1, 1, 2, 30)
    purge.purge()
    assert list(work.assignments.values_list("worker", flat=True)) == [technicien.pk]
    assert EmployeeDocument.objects.filter(employee=technicien).count() == 2
    page = login_client(direction).get(reverse("interventions:detail", args=[work.number]))
    assert technicien.display_name in _page(page)


@pytest.mark.parametrize("purged", [False, True])
def test_hours_count_until_the_last_day_and_the_last_week_validates(
    geneva, direction, technicien, purged
):
    _archive(technicien, actor=direction)
    monday = date(2026, 12, 28)
    # Encore là le dernier jour : la semaine attend, les jours suivants ne comptent pas.
    geneva.set(2026, 12, 31, 14, 0)
    employed = days.employment(technicien)
    assert days.counts(technicien, employed, LAST_DAY)
    assert not days.counts(technicien, employed, date(2027, 1, 1))
    assert not employed.finished(monday, timezone.localdate())
    geneva.set(*MIDNIGHT)
    if purged:
        purge.purge()
        technicien.refresh_from_db()
    employed = days.employment(technicien)
    assert employed.last == LAST_DAY
    assert days.counts(technicien, employed, LAST_DAY)
    assert not days.counts(technicien, employed, date(2027, 1, 1))
    assert days.may_validate(technicien, monday)
    assert employed.finished(monday, timezone.localdate())
    assert technicien in weeks.people_of(monday, today=timezone.localdate())
    assert technicien not in weeks.people_of(date(2027, 1, 4), today=timezone.localdate())
    assert technicien in month_hours.people(date(2026, 12, 1), LAST_DAY)
    assert technicien not in month_hours.people(date(2027, 1, 1), date(2027, 1, 31))


def test_the_urgent_job_of_someone_gone_alerts_the_office(geneva, bureau, direction, technicien):
    work = factories.intervention(bureau, subject="Fuite fictive")
    _archive(technicien, actor=direction)
    geneva.set(*LAST_MINUTE)
    urgent.send_designated(
        work,
        worker=technicien,
        start=timezone.localtime().time(),
        duration=60,
        message="",
        version=work.version,
        actor=bureau,
    )
    assert urgent.fire_due_alerts(timezone.now()) == 0
    geneva.set(*MIDNIGHT)
    assert urgent.fire_due_alerts(timezone.now()) == 1


def test_the_clock_used_here_is_the_swiss_one(geneva):
    geneva.set(*MIDNIGHT)
    assert timezone.localtime().replace(tzinfo=None) == datetime(2027, 1, 1)


def test_the_start_date_never_comes_after_the_last_day(direction, technicien):
    departures.archive(technicien, LAST_DAY, actor=direction)
    technicien.refresh_from_db()
    fields = {"activity_rate": "100", "start_date": "2027-01-01"}
    late = EmployeeForm(fields, person=technicien)
    assert not late.is_valid() and "31.12.2026" in late.errors["start_date"][0]
    same = EmployeeForm(fields | {"start_date": "2026-12-31"}, person=technicien)
    assert "start_date" not in same.errors
