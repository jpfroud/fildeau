"""Absences des intervenants : service, page et alertes (T018 à T021).

US3, FR-012 à FR-015, FR-021, R3, R6, R7, SC-005, SC-006. Données fictives.
"""

import html
import re
import threading
from datetime import date, time, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import planning, services
from apps.interventions.absences import add_absence, remove_absence
from apps.interventions.appointments import Appointment
from apps.interventions.models import Absence, Status
from tests import factories
from tests.locks import wait_until_a_connection_waits_for_a_lock

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 13)
DAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(planning, "today", lambda: TODAY)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def add(worker, actor, start=DAY, end=None, period="journee", reason="conge"):
    return add_absence(
        worker=worker,
        start_date=start,
        end_date=end or start,
        period=period,
        reason=reason,
        actor=actor,
    )


def journal(action):
    return list(
        AuditEntry.objects.filter(action=action).values_list("object_id", "old_value", "new_value")
    )


def form(person, **data):
    payload = {
        "worker": person.pk,
        "start_date": "2026-12-14",
        "end_date": "",
        "period": "journee",
        "reason": "conge",
    }
    payload.update(data)
    return payload


# Service -------------------------------------------------------------------------------------


def test_adding_an_absence_journals_codes_and_no_name(bureau, technicien):
    added = add(technicien, bureau, DAY, DAY + timedelta(days=4), "matin", "formation")
    absence = added.absence
    assert (absence.created_by, absence.removed_at, added.alerts) == (bureau, None, [])
    assert journal("absence.add") == [
        (str(absence.pk), "", f"worker={technicien.pk} 2026-12-14..2026-12-18 matin formation")
    ]
    assert "Terrain" not in AuditEntry.objects.get(action="absence.add").new_value


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("journee", "journee"),
        ("journee", "matin"),
        ("matin", "journee"),
        ("apres_midi", "apres_midi"),
    ],
)
def test_an_overlapping_absence_is_refused(bureau, technicien, first, second):
    add(technicien, bureau, DAY, DAY + timedelta(days=2), first)
    with pytest.raises(ValidationError) as error:
        add(technicien, bureau, DAY + timedelta(days=2), DAY + timedelta(days=5), second)
    assert error.value.messages == [
        "Une absence de Tom Terrain couvre déjà ces jours : retirez-la d'abord."
    ]
    assert Absence.objects.count() == 1


def test_morning_and_afternoon_of_the_same_days_are_two_absences(bureau, technicien):
    add(technicien, bureau, DAY, DAY + timedelta(days=1), "matin")
    add(technicien, bureau, DAY, DAY + timedelta(days=1), "apres_midi")
    assert Absence.objects.count() == 2


def test_other_workers_and_removed_absences_do_not_block(bureau, technicien, technicien_b):
    first = add(technicien, bureau).absence
    add(technicien_b, bureau)
    remove_absence(first.pk, actor=bureau)
    add(technicien, bureau)
    assert Absence.objects.filter(removed_at__isnull=True).count() == 2


def test_past_days_are_admitted(bureau, technicien):
    add(technicien, bureau, date(2026, 1, 5), date(2026, 1, 9))
    assert Absence.objects.get().start_date == date(2026, 1, 5)


@pytest.mark.parametrize(
    "extra", [{"is_field_worker": False}, {"is_active": False}, {"role": "bureau"}]
)
def test_only_active_field_workers_can_be_absent(bureau, make_user, extra):
    extra = {"role": "technicien", **extra}
    if extra["role"] == "bureau":
        extra["is_field_worker"] = False
    worker = make_user("autre.compte", **extra)
    with pytest.raises(ValidationError) as error:
        add(worker, bureau)
    assert error.value.messages == ["Choisissez un intervenant."]
    assert not Absence.objects.exists()


def test_the_service_refuses_accounts_outside_the_office(technicien, technicien_b, bureau):
    with pytest.raises(PermissionDenied):
        add(technicien_b, technicien)
    absence = add(technicien_b, bureau).absence
    with pytest.raises(PermissionDenied):
        remove_absence(absence.pk, actor=technicien)
    assert Absence.objects.get().removed_at is None


def test_an_absence_during_planned_work_gives_an_alert(bureau, technicien):
    work = factories.planned(bureau, [technicien], DAY + timedelta(days=1), "matin")
    afternoon = factories.planned(bureau, [technicien], DAY + timedelta(days=2), "apres_midi")
    done = factories.planned(bureau, [technicien], DAY, "matin")
    factories.force_status(done, Status.TERMINEE)
    added = add(technicien, bureau, DAY, DAY + timedelta(days=3), "matin")
    assert added.alerts == [
        f"Attention : Tom Terrain a l'intervention {work.number} le mardi 15.12.2026 (matin)."
    ]
    assert afternoon.number not in " ".join(added.alerts)
    assert Absence.objects.count() == 1  # l'alerte ne bloque pas


def test_removing_marks_and_journals_once(bureau, technicien):
    absence = add(technicien, bureau).absence
    assert remove_absence(absence.pk, actor=bureau) is True
    absence.refresh_from_db()
    assert absence.removed_by == bureau and absence.removed_at is not None
    assert remove_absence(absence.pk, actor=bureau) is False
    assert journal("absence.remove") == [
        (str(absence.pk), f"worker={technicien.pk} 2026-12-14..2026-12-14 journee conge", "")
    ]
    assert Absence.objects.count() == 1  # rien n'est effacé


def test_planning_an_absent_worker_gives_an_alert(bureau, technicien, technicien_b):
    add(technicien, bureau, DAY, DAY + timedelta(days=1), "apres_midi", "formation")
    item = factories.intervention(bureau)
    item.refresh_from_db()
    result = services.plan_intervention(
        item,
        appointment=Appointment(DAY, DAY + timedelta(days=2), "journee", None, None),
        workers=[technicien, technicien_b],
        version=item.version,
        actor=bureau,
    )
    # Le motif (« formation ») ne sort pas d'« Absences » (constat R05-3, D-771).
    assert result.absences == [
        "Attention : absence de Tom Terrain du lundi 14.12.2026 au mardi 15.12.2026 (après-midi)."
    ]


def test_planning_outside_the_absence_gives_no_alert(bureau, technicien):
    add(technicien, bureau, DAY, period="apres_midi")
    item = factories.intervention(bureau)
    item.refresh_from_db()
    result = services.plan_intervention(
        item,
        appointment=Appointment(DAY, DAY, "heure", time(8), time(10)),
        workers=[technicien],
        version=item.version,
        actor=bureau,
    )
    assert result.absences == []


# Concurrence (FR-013, R7) ----------------------------------------------------------------------


def _race(first, second):
    """``first`` garde sa transaction ouverte jusqu'à ce que ``second`` attende un verrou."""
    inside, release = threading.Event(), threading.Event()
    outcomes, errors = {}, []

    def run(name, action, hold):
        try:
            with transaction.atomic():
                outcomes[name] = action()
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except ValidationError as error:
            outcomes[name] = error.messages
        except Exception as error:  # remonté par l'assertion des appelants
            errors.append(error)
        finally:
            connection.close()

    holder = threading.Thread(target=run, args=("first", first, True))
    holder.start()
    assert inside.wait(timeout=10)
    latecomer = threading.Thread(target=run, args=("second", second, False))
    latecomer.start()
    wait_until_a_connection_waits_for_a_lock()
    release.set()
    for thread in (holder, latecomer):
        thread.join(timeout=30)
    assert errors == []
    return outcomes


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_overlapping_absences_never_both_pass(bureau, technicien):
    outcomes = _race(
        lambda: add(technicien, bureau, DAY, DAY + timedelta(days=2)).absence.pk,
        lambda: add(technicien, bureau, DAY + timedelta(days=1), period="matin").absence.pk,
    )
    assert outcomes["second"] == [
        "Une absence de Tom Terrain couvre déjà ces jours : retirez-la d'abord."
    ]
    assert list(Absence.objects.values_list("pk", flat=True)) == [outcomes["first"]]


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_removals_journal_once(bureau, technicien):
    absence = add(technicien, bureau).absence
    outcomes = _race(
        lambda: remove_absence(absence.pk, actor=bureau),
        lambda: remove_absence(absence.pk, actor=bureau),
    )
    assert outcomes == {"first": True, "second": False}
    assert AuditEntry.objects.filter(action="absence.remove").count() == 1


# Page « Absences » -------------------------------------------------------------------------------


def test_absences_page_lists_current_and_recent_ones(office, bureau, technicien, technicien_b):
    later = add(technicien, bureau, DAY + timedelta(days=10)).absence
    current = add(technicien_b, bureau, TODAY - timedelta(days=2), DAY).absence
    recent = add(technicien, bureau, date(2026, 11, 2), date(2026, 11, 14)).absence
    old = add(technicien_b, bureau, date(2026, 10, 1), date(2026, 11, 13)).absence
    removed = add(technicien_b, bureau, DAY + timedelta(days=20)).absence
    remove_absence(removed.pk, actor=bureau)
    page = office.get(reverse("planning:absences")).content.decode()
    shown = [
        absence
        for absence in (recent, current, later, old, removed)
        if reverse("planning:absence_remove", args=[absence.pk]) in page
    ]
    assert shown == [recent, current, later]
    assert page.index(f"/{recent.pk}/retirer/") < page.index(f"/{current.pk}/retirer/")
    assert page.index(f"/{current.pk}/retirer/") < page.index(f"/{later.pk}/retirer/")
    assert "du vendredi 11.12.2026 au lundi 14.12.2026, toute la journée chaque jour" in page
    assert '<a href="/planning/absences/" aria-current="page">Absences</a>' in page


def test_the_form_offers_active_field_workers_only(office, technicien, make_user):
    make_user("parti", "technicien", is_active=False, first_name="Parti", last_name="Ailleurs")
    make_user("assis", "bureau", first_name="Assis", last_name="Bureau")
    page = office.get(reverse("planning:absences")).content.decode()
    assert "Tom Terrain" in page
    assert "Parti Ailleurs" not in page and "Assis Bureau" not in page
    # D-394 : mots courts dans le formulaire, une seule ligne au téléphone ; l'aide dit la règle.
    reasons = re.findall(r'<label for="id_reason_\d">.*?>\s*([^<>]+?)\s*</label>', page, re.S)
    assert reasons == ["Congé", "Formation", "Autre"]
    assert "Un congé noté ici n'est pas déduit des vacances." in html.unescape(page)
    assert "maladie" not in page.lower() and "santé" in page  # le rappel, jamais un motif
    # E-B1 (D-394) : le Bureau ne saisit pas de congé ; il sait à qui le demander.
    assert "Des vacances ? Demandez à la Direction de les saisir dans « Congés / Vacances »" in page
    assert reverse("staff:leave") not in page


def test_the_day_is_prefilled(office, technicien):
    page = office.get(reverse("planning:absences"), {"jour": "2026-12-16"}).content.decode()
    assert 'value="2026-12-16"' in page


def test_adding_from_the_page(office, technicien, bureau):
    work = factories.planned(bureau, [technicien], DAY)
    response = office.post(reverse("planning:absences"), form(technicien, end_date="2026-12-15"))
    assert response.status_code == 302 and response.url == reverse("planning:absences")
    page = office.get(response.url).content.decode()
    assert "Absence enregistrée." in page
    # Un avis, puis chaque travail sous l'absence avec son lien, son lieu et son client, tant
    # qu'il n'est pas déplacé (constats R28-13, R28-14, D-842).
    text = html.unescape(page).replace("\xa0", " ")
    assert "Attention : Tom Terrain a un travail prévu ces jours-là, à déplacer" in text
    listed = html.unescape(office.get(response.url).content.decode())
    assert f'<span class="nobr">{work.number}</span>,</span></a>' in listed
    assert f"{work.location.building.street} {work.location.building.number}" in listed
    assert work.requester.name in listed and "le lundi 14.12.2026" in listed
    work.refresh_from_db()
    services.plan_intervention(
        work,
        appointment=Appointment(DAY + timedelta(days=9), DAY + timedelta(days=9), "journee"),
        workers=[technicien],
        version=work.version,
        actor=bureau,
    )
    assert "À déplacer" not in office.get(response.url).content.decode()
    absence = Absence.objects.get()
    assert (absence.start_date, absence.end_date) == (DAY, DAY + timedelta(days=1))


def test_without_anyone_in_the_field_the_page_leads_to_the_employees(office):
    """Constat R28-19 (D-842) : pas de formulaire à remplir pour rien."""
    page = html.unescape(office.get(reverse("planning:absences")).content.decode())
    assert "Personne n'intervient encore sur le terrain" in page
    assert 'name="start_date"' not in page and "Ajouter une absence" not in page
    assert f'href="{reverse("staff:list")}">Voir « Employés »' in page


def test_an_empty_last_day_means_one_day(office, technicien):
    office.post(reverse("planning:absences"), form(technicien))
    assert Absence.objects.get().end_date == DAY


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"worker": ""}, "Choisissez un intervenant."),
        ({"start_date": ""}, "Indiquez le premier jour."),
        ({"start_date": "1999-12-31"}, "Indiquez le premier jour."),
        ({"start_date": "pas une date"}, "Indiquez le premier jour."),
        ({"end_date": "2026-12-13"}, "Le dernier jour ne peut pas précéder le premier."),
        (
            {"end_date": "2027-12-15"},
            "Une absence couvre 366 jours au plus : saisissez la suite à part.",
        ),
        ({"end_date": "2101-01-01", "start_date": "2100-12-31"}, "Indiquez le dernier jour."),
        ({"period": ""}, "Choisissez le moment."),
        ({"period": "heure"}, "Choisissez le moment."),
        ({"reason": ""}, "Choisissez un motif."),
        ({"reason": "maladie"}, "Choisissez un motif."),
    ],
)
def test_form_errors_are_in_simple_french(office, technicien, data, error):
    response = office.post(reverse("planning:absences"), form(technicien, **data))
    assert response.status_code == 200
    page = response.content.decode()
    assert error.replace("'", "&#x27;") in page
    assert "L'absence n'est pas enregistrée" in page
    assert not Absence.objects.exists()


def test_366_days_is_the_limit(office, technicien):
    response = office.post(reverse("planning:absences"), form(technicien, end_date="2027-12-14"))
    assert response.status_code == 302
    assert Absence.objects.get().end_date == date(2027, 12, 14)


def test_a_non_field_worker_is_refused_by_the_form(office, technicien, make_user):
    other = make_user("assis", "bureau")
    response = office.post(reverse("planning:absences"), form(other))
    assert "Choisissez un intervenant." in response.content.decode()


def test_an_overlap_is_explained_on_the_page(office, bureau, technicien):
    add(technicien, bureau)
    response = office.post(reverse("planning:absences"), form(technicien, period="matin"))
    assert response.status_code == 200
    assert "Une absence de Tom Terrain couvre déjà ces jours : retirez-la d&#x27;abord." in (
        response.content.decode()
    )
    assert Absence.objects.count() == 1


def test_removing_from_the_page(office, bureau, technicien):
    absence = add(technicien, bureau).absence
    url = reverse("planning:absence_remove", args=[absence.pk])
    assert office.get(url).status_code == 405
    response = office.post(url)
    assert response.status_code == 302
    assert "Absence retirée." in office.get(response.url).content.decode()
    again = office.post(url)
    assert "Cette absence était déjà retirée." in office.get(again.url).content.decode()
    assert AuditEntry.objects.filter(action="absence.remove").count() == 1


def test_planning_page_shows_the_absence_alert(office, bureau, technicien):
    add(technicien, bureau, reason="autre")
    item = factories.intervention(bureau)
    item.refresh_from_db()
    response = office.post(
        reverse("interventions:plan", args=[item.number]),
        {
            "start_date": "2026-12-14",
            "end_date": "",
            "slot": "matin",
            "start_time": "",
            "end_time": "",
            "workers": [technicien.pk],
            "version": item.version,
        },
    )
    assert response.status_code == 302
    page = office.get(response.url).content.decode()
    # Sans le motif (constat R05-3, D-771).
    assert "Attention : absence de Tom Terrain le lundi 14.12.2026 (journée)." in page


# Écrans du terrain (FR-021, SC-005) --------------------------------------------------------------


def test_field_screens_show_only_his_own_absences_in_his_week(
    login_client, bureau, technicien, technicien_b
):
    """L'accueil et « Mon planning » ne parlent d'aucune absence ; « Ma semaine » dit le
    motif neutre de ses propres jours d'absence, comme « Mes heures » (D-401) ; jamais ceux
    d'un autre."""
    factories.planned(bureau, [technicien], DAY)
    add(technicien, bureau, DAY, period="apres_midi", reason="formation")
    add(technicien_b, bureau, DAY + timedelta(days=1), reason="conge")
    client = login_client(technicien)
    for url in ("/", reverse("field:planning")):
        page = client.get(url).content.decode().lower()
        assert "absen" not in page and "formation" not in page and "congé" not in page, url
    week = client.get(reverse("field:week") + "?semaine=2026-12-14").content.decode()
    assert '<p class="day-note">Formation l&#x27;après-midi</p>' in week
    assert "congé" not in week.lower() and "absen" not in week.lower()
