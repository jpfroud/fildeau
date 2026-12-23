"""« Conservation » demande avant d'effacer pour toujours (recette R57-3, D-711 ; FR-019, FR-020).

Choisir « 2 ans » effaçait dès la nuit suivante, sans question, sans nombre et sans trace pour la
Direction : un doigt qui glisse suffisait. La page dit maintenant ce que la prochaine nuit effacera,
avec les calculs de la tâche de nuit, et n'enregistre une durée qui efface qu'après une
confirmation. Des nombres seulement, jamais un nom.
"""

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import Absence
from apps.staff import documents, holidays, purge
from apps.staff.models import Employee, EmployeeDocument, LeaveEntitlement, LeaveRequest
from tests import factories, files
from tests.seen import second_one_is_told

pytestmark = pytest.mark.django_db

URL = "/conges/conservation/"
QUESTION = "Cette nuit seront effacés pour toujours"
KEEP = "Garder 2 ans et effacer"
SAVED = "Durée de conservation enregistrée."


def _at(year, month, day, hour=10, minute=0) -> datetime:
    return timezone.make_aware(datetime(year, month, day, hour, minute))


@pytest.fixture
def clock(monkeypatch):
    """Le jeudi 17.12.2026 à 10:00 : la prochaine nuit (le 18 à 2 h 30) garde deux ans, donc ce
    qui finit le 18.12.2024 ou après."""

    def set_to(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    set_to(_at(2026, 12, 17))
    return set_to


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


def leave_ending(person, last_day: date, *, actor) -> LeaveRequest:
    """Un congé accepté et son absence au planning, finis ce jour-là."""
    absence = Absence.objects.create(
        worker=person,
        start_date=last_day,
        end_date=last_day,
        period="journee",
        reason="conge",
        created_by=actor,
    )
    return LeaveRequest.objects.create(
        employee=person,
        kind="vacances",
        start_date=last_day,
        end_date=last_day,
        period="journee",
        status="accepted",
        created_by=person,
        decided_by=actor,
        decided_at=timezone.now(),
        absence=absence,
    )


@pytest.fixture
def old(clock, direction, technicien):
    """Un congé et son absence passés de deux ans cette nuit, d'autres qui restent."""
    leave_ending(technicien, date(2024, 12, 18), actor=direction)
    return leave_ending(technicien, date(2024, 12, 17), actor=direction)


def _hidden(page: str) -> dict:
    """Les champs cachés du formulaire de la question, tels que le navigateur les renvoie."""
    form = page[page.index("<form", page.index("</h1>")) :]
    pairs = re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form)
    return {name: value for name, value in pairs if name != "csrfmiddlewaretoken"}


def _page(response) -> str:
    """La page comme on la lit : espaces insécables lues comme des espaces (« 1 congé »), et rien
    entre deux balises qui se suivent (le retrait du gabarit)."""
    assert response.status_code == 200
    page = response.content.decode().replace("\u00a0", " ").replace("&nbsp;", " ")
    return re.sub(r">\s+<", "><", page)


def _ask(client, years) -> str:
    return _page(client.post(URL, {"retention_years": years}))


def test_a_duration_that_erases_asks_first(boss, direction, old):
    page = _ask(boss, "2")
    assert f"{QUESTION} : <strong>1 congé, 1 absence, 0 document</strong>." in page
    assert re.search(rf'<button type="submit" class="danger">{KEEP}</button>', page)
    assert re.search(rf'<a class="button secondary" href="{URL}">Annuler</a>', page)
    # Rien n'est choisi tant que personne n'a répondu.
    assert holidays.current_settings().retention_years is None
    assert not AuditEntry.objects.filter(action="staff.retention").exists()

    response = boss.post(URL, _hidden(page), follow=True)
    assert response.redirect_chain == [(URL, 302)]
    assert SAVED in response.content.decode()
    assert holidays.current_settings().retention_years == 2
    entry = AuditEntry.objects.get(action="staff.retention")
    assert (entry.actor, entry.old_value, entry.new_value) == (direction, "", "2")


def test_what_is_announced_is_what_the_night_erases(
    boss, clock, direction, technicien, old, django_capture_on_commit_callbacks
):
    """Une seule règle pour l'annonce et pour la nuit : congés, absences, droits annuels et
    documents d'un employé parti."""
    for year in (2023, 2024):
        LeaveEntitlement.objects.create(
            employee=technicien, year=year, days=Decimal("25"), updated_by=direction
        )
    Absence.objects.create(
        worker=technicien,
        start_date=date(2020, 3, 2),
        end_date=date(2020, 3, 3),
        period="matin",
        reason="formation",
        created_by=direction,
    )
    document = documents.add(technicien, kind="contrat", uploaded=files.pdf(), actor=direction)
    EmployeeDocument.objects.filter(pk=document.pk).update(uploaded_at=_at(2023, 5, 4))
    technicien.is_active = False
    technicien.save()
    Employee.objects.filter(user=technicien).update(inactive_since=date(2024, 12, 1))

    told = "1 congé, 2 absences, 1 droit annuel, 1 document"
    page = _ask(boss, "2")
    assert f"{QUESTION} : <strong>{told}</strong>." in page
    assert boss.post(URL, _hidden(page)).status_code == 302
    before = _page(boss.get(URL))
    assert f"<dt>Cette nuit</dt><dd>{told}</dd>" in before
    assert "Rien n'a encore été effacé" in before

    clock(_at(2026, 12, 18, 2, 30))
    with django_capture_on_commit_callbacks(execute=True):
        purge.purge()
    clock(_at(2026, 12, 18, 9))
    after = _page(boss.get(URL))
    assert f"<dt>Le dernier effacement</dt><dd>Le 18.12.2026 : {told}</dd>" in after
    # La nuit suivante prend le lendemain : le congé fini le 18.12.2024 a passé les deux ans.
    assert "<dt>Cette nuit</dt><dd>1 congé, 1 absence, 0 document</dd>" in after


def test_a_number_that_changed_asks_again(boss, direction, technicien_b, old):
    page = _ask(boss, "2")
    leave_ending(technicien_b, date(2023, 6, 5), actor=direction)
    page = _page(boss.post(URL, _hidden(page)))
    assert f"{QUESTION} : <strong>2 congés, 2 absences, 0 document</strong>." in page
    assert "Ces nombres ont changé" in page
    assert holidays.current_settings().retention_years is None
    assert boss.post(URL, _hidden(page)).status_code == 302
    assert holidays.current_settings().retention_years == 2


@pytest.mark.parametrize("years", ["", "3", "10"])
def test_a_duration_that_erases_nothing_is_saved_at_once(boss, old, years):
    purge.save_retention(5, actor=old.decided_by)
    response = boss.post(URL, {"retention_years": years}, follow=True)
    assert response.redirect_chain == [(URL, 302)]
    assert SAVED in response.content.decode()
    assert holidays.current_settings().retention_years == (int(years) if years else None)


def test_the_same_duration_never_asks_again(boss, direction, old):
    purge.save_retention(2, actor=direction)
    response = boss.post(URL, {"retention_years": "2"}, follow=True)
    assert response.redirect_chain == [(URL, 302)]
    assert "Rien n&#x27;a changé." in response.content.decode()


def test_without_a_duration_the_night_erases_nothing(boss, old):
    page = _page(boss.get(URL))
    assert "<dt>Cette nuit</dt><dd>Rien ne sera effacé</dd>" in page


def test_the_photo_of_a_closed_account_is_announced_too(boss, clock, direction, technicien):
    """Elle part la nuit suivante même sans durée choisie (FR-006) : la page ne dit pas « rien »."""
    Employee.objects.filter(user=technicien).update(photo="staff-photos/essai.jpg")
    technicien.is_active = False
    technicien.save()
    page = _page(boss.get(URL))
    told = "0 congé, 0 absence, 0 document, 1 photo de compte désactivé"
    assert f"<dt>Cette nuit</dt><dd>{told}</dd>" in page
    # Choisir une durée n'y change rien : pas de question pour elle.
    assert boss.post(URL, {"retention_years": "2"}).status_code == 302


@pytest.mark.parametrize(
    ("value", "told"),
    [
        (
            "limite=2024-12-18 demandes=3 absences=1 droits=2 documents=0 photos=0",
            "3 congés, 1 absence, 2 droits annuels, 0 document",
        ),
        # Lignes d'avant les documents (lot L6), ou d'une nuit sans durée choisie.
        (
            "limite=2024-12-18 demandes=0 absences=4 droits=0 photos=2",
            "0 congé, 4 absences, 0 document, 2 photos de comptes désactivés",
        ),
        ("photos=1", "0 congé, 0 absence, 0 document, 1 photo de compte désactivé"),
    ],
)
def test_the_last_line_of_the_journal_is_read_whatever_its_age(boss, clock, value, told):
    AuditEntry.objects.create(action="staff.purge", new_value=value, at=_at(2026, 12, 16, 2, 31))
    page = _page(boss.get(URL))
    assert f"<dt>Le dernier effacement</dt><dd>Le 16.12.2026 : {told}</dd>" in page


def test_the_next_night_is_the_one_of_the_server(clock):
    """La tâche passe à 2 h 30, heure suisse : la limite annoncée est celle de ce jour-là."""
    timer = Path(django_settings.BASE_DIR) / "deploy" / "systemd" / "fildeau-backup.timer"
    assert f"OnCalendar=*-*-* {purge.NIGHT:%H:%M}:00" in timer.read_text(encoding="utf-8")
    for moment, day in (
        (_at(2026, 12, 17, 0, 10), date(2026, 12, 17)),
        (_at(2026, 12, 17, 2, 29), date(2026, 12, 17)),
        (_at(2026, 12, 17, 2, 30), date(2026, 12, 18)),
        (_at(2026, 12, 31, 23, 50), date(2027, 1, 1)),
    ):
        clock(moment)
        assert purge.next_night() == day


@pytest.mark.parametrize("role", ["bureau", "technicien", "sous_traitant", None])
def test_only_the_direction_answers(client, login_client, make_user, boss, direction, old, role):
    """Un essai par rôle, avec la réponse juste d'une page de la Direction : rien n'est choisi, et
    aucun nombre ne se lit."""
    answer = _hidden(_ask(boss, "2"))
    if role == "sous_traitant":
        client = login_client(factories.subcontractor(factories.company(direction)))
    elif role:
        client = login_client(make_user(f"autre-{role}.test", role))
    for response in (
        client.get(URL),
        client.post(URL, {"retention_years": "2"}),
        client.post(URL, answer),
    ):
        assert response.status_code == (403 if role else 302)
        assert "1\u00a0absence" not in response.content.decode()
        if not role:
            assert response.url.startswith("/connexion/?next=")
    assert holidays.current_settings().retention_years is None
    assert not AuditEntry.objects.filter(action="staff.retention").exists()


def test_two_people_of_the_direction(boss, login_client, make_user, clock):
    """D-661 : la durée que la première vient de choisir n'est pas remplacée sans un mot."""
    second = login_client(make_user("direction.deux.test", role="direction"))
    second_one_is_told(
        boss,
        second,
        reverse("staff:retention"),
        change={"retention_years": "10"},
        other={"retention_years": "5"},
        label="Durée de conservation",
    )
    assert holidays.current_settings().retention_years == 10


def test_a_choice_made_during_the_question_is_not_replaced(
    boss, login_client, make_user, direction, old
):
    """La durée est relue à la confirmation : une autre personne a choisi 10 ans entre-temps."""
    data = {"retention_years": "2", "seen": boss.get(URL).context["form"]["seen"].value()}
    question = _page(boss.post(URL, data))
    assert QUESTION in question
    purge.save_retention(10, actor=make_user("direction.deux.test", role="direction"))
    page = _page(boss.post(URL, _hidden(question)))
    assert "Rien n'est enregistré, pour ne pas effacer" in page.replace("&#x27;", "'")
    assert holidays.current_settings().retention_years == 10
