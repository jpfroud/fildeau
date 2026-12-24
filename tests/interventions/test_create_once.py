"""Intervention en une fois (spéc. 023) : cœur, service, formulaires, vues, droits et jeton.

Comptes et données fictifs (factories). Les auditeurs du planning sont remplacés par
``extensions.use`` quand un essai doit voir la cause transmise.
"""

import re
import threading
import uuid
from datetime import date, time

import pytest
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.http import QueryDict
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import billing, creation, extensions, forms_planning, planning, services
from apps.interventions.appointments import Appointment, AppointmentSlot
from apps.interventions.forms import RequestForm
from apps.interventions.forms_planning import prefill
from apps.interventions.models import FieldSubmission, Intervention, Status, TimeEntry
from apps.notifications.models import Notification
from tests import factories, files

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 21)


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, intervention, before, after, actor, cause=""):
        self.calls.append((intervention.pk, before, after, actor, cause))


# Cœur : la cause passe de « Planifier » aux auditeurs (tranche 1, T005) ----------------------


def test_the_cause_reaches_the_planning_listeners(bureau, technicien):
    job = factories.intervention(bureau)
    recorder = Recorder()
    with extensions.use(listeners=[recorder]):
        services.plan_intervention(
            job,
            appointment=Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN),
            workers=[technicien],
            version=job.version,
            actor=bureau,
            cause=extensions.ALREADY_DONE,
        )
    (_, before, after, actor, cause) = recorder.calls[0]
    assert (before.status, after.status) == (Status.A_PLANIFIER, Status.PLANIFIEE)
    assert (actor, cause) == (bureau, extensions.ALREADY_DONE)


def test_without_a_cause_planning_is_unchanged(bureau, technicien):
    job = factories.intervention(bureau)
    recorder = Recorder()
    with extensions.use(listeners=[recorder]):
        services.plan_intervention(
            job,
            appointment=Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN),
            workers=[technicien],
            version=job.version,
            actor=bureau,
        )
    assert recorder.calls[0][4] == ""


# Service : créer et planifier en un seul envoi (US1, T009, T010) ------------------------------

# Demande téléphonique, tout inconnu du répertoire. Données inventées.
PHONE_CALL = {
    "requester_id": "",
    "requester_name": "Régie Fictive du Lac SA",
    "requester_kind": "regie",
    "requester_phone": "000 000 00 00",
    "requester_email": "",
    "building_id": "",
    "street": "Avenue des Essais",
    "number": "12",
    "postal_code": "1000",
    "city": "Exempleville",
    "location_id": "",
    "location_kind": "logement",
    "floor": "2e",
    "designation": "App. 21",
    "contact_id": "",
    "contact_name": "Camille Exemple",
    "contact_phone": "000 111 11 11",
    "contact_role": "occupant",
    "description": "Fuite sous l'évier de la cuisine.",
    "priority": "normal",
    "work_order_ref": "",
    "invoice_id": "",
    "invoice_name": "",
    "invoice_kind": "",
    "invoice_phone": "",
    "invoice_email": "",
}
MORNING = Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN)


def _data() -> dict:
    form = RequestForm(PHONE_CALL, initial=RequestForm.INITIAL)
    assert form.is_valid(), form.errors
    return form.cleaned_data


def _create(actor, **extra):
    extra.setdefault("token", uuid.uuid4())
    return creation.create_and_plan(_data(), actor=actor, **extra)


def _actions(job) -> list[str]:
    entries = AuditEntry.objects.filter(object_id__in=(str(job.pk), job.number))
    return list(entries.order_by("pk").values_list("action", flat=True))


def test_without_appointment_it_stays_to_plan(bureau, technicien):
    created = _create(bureau)
    assert created.outcome == creation.SAVED
    assert created.intervention.status == Status.A_PLANIFIER
    assert not Notification.objects.filter(recipient=technicien).exists()


def test_a_day_and_a_worker_plan_it_and_tell_the_worker(bureau, technicien):
    created = _create(bureau, appointment=MORNING, workers=[technicien])
    assert created.outcome == creation.PLANNED
    assert created.intervention.status == Status.PLANIFIEE
    assert Notification.objects.filter(recipient=technicien).count() == 1
    actions = _actions(created.intervention)
    assert actions.index("intervention.create") < actions.index("intervention.appointment")


@pytest.mark.parametrize("part", ["day", "worker"])
def test_a_day_alone_or_a_worker_alone_stays_to_plan(bureau, technicien, part):
    extra = {"appointment": MORNING} if part == "day" else {"workers": [technicien]}
    created = _create(bureau, **extra)
    assert created.outcome == creation.TO_PLAN
    assert created.intervention.status == Status.A_PLANIFIER


def test_the_counted_duration_is_saved_after_the_planning(bureau, technicien):
    created = _create(bureau, appointment=MORNING, workers=[technicien], counted=150)
    assert created.intervention.counted_minutes == 150
    actions = _actions(created.intervention)
    assert actions.index("intervention.appointment") < actions.index("intervention.counted")


def test_an_overlap_is_said_after_saving_without_blocking(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY)
    created = _create(bureau, appointment=MORNING, workers=[technicien])
    assert created.intervention.status == Status.PLANIFIEE
    assert len(created.conflicts) == 1


def test_a_refused_worker_creates_nothing(bureau, technicien):
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    before = Intervention.objects.count()
    with pytest.raises(ValidationError):
        _create(bureau, appointment=MORNING, workers=[technicien])
    assert Intervention.objects.count() == before
    assert not FieldSubmission.objects.exists()


def test_the_same_form_twice_saves_once(bureau, technicien):
    token = uuid.uuid4()
    first = _create(bureau, appointment=MORNING, workers=[technicien], token=token)
    again = _create(bureau, appointment=MORNING, workers=[technicien], token=token)
    assert again.replayed and again.intervention == first.intervention
    assert again.outcome == creation.PLANNED
    assert Intervention.objects.filter(description=PHONE_CALL["description"]).count() == 1


def test_a_form_sent_by_another_account_is_refused(bureau, direction):
    token = uuid.uuid4()
    _create(bureau, token=token)
    with pytest.raises(ValidationError, match="Ce formulaire a déjà servi"):
        _create(direction, token=token)


def test_another_integrity_error_is_not_taken_for_a_twin(bureau, monkeypatch):
    def broken(**kwargs):
        raise IntegrityError('duplicate key value violates unique constraint "autre_contrainte"')

    monkeypatch.setattr(FieldSubmission.objects, "create", broken)
    with pytest.raises(IntegrityError):
        _create(bureau)


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_sends_of_one_form_create_one_intervention(bureau):
    """Deux envois du même formulaire en même temps, sur deux connexions (D-463, R2)."""
    token = uuid.uuid4()
    data = _data()
    started = threading.Event()
    results, errors = [], []

    def first():
        try:
            with transaction.atomic():
                results.append(creation.create_and_plan(data, token=token, actor=bureau))
                started.wait(timeout=10)
        except Exception as error:  # noqa: BLE001 - rapporté par l'essai
            errors.append(error)
        finally:
            connection.close()

    def second():
        try:
            started.set()
            with transaction.atomic():
                results.append(creation.create_and_plan(data, token=token, actor=bureau))
        except Exception as error:  # noqa: BLE001 - rapporté par l'essai
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert errors == []
    assert len({result.intervention.pk for result in results}) == 1
    assert FieldSubmission.objects.filter(token=token).count() == 1


# Travail déjà fait (US3, T022, D-461) ---------------------------------------------------------


@pytest.fixture
def geneva_today(monkeypatch):
    """Aujourd'hui à Genève : le mardi 22.12.2026."""
    monkeypatch.setattr(planning, "today", lambda: date(2026, 12, 22))


def test_work_already_done_is_completed_silently(bureau, technicien, geneva_today):
    created = _create(bureau, appointment=MORNING, workers=[technicien], counted=90, done=True)
    job = created.intervention
    assert created.outcome == creation.DONE
    assert job.status == Status.TERMINEE and job.counted_minutes == 90
    assert not Notification.objects.exists()
    assert not TimeEntry.objects.filter(intervention=job).exists()
    assert job in billing.ready_to_invoice(bureau)
    actions = _actions(job)
    assert actions.index("intervention.create") < actions.index("intervention.appointment")
    assert actions.index("intervention.appointment") < actions.index("intervention.counted")
    statuses = AuditEntry.objects.filter(object_id=str(job.pk), action="intervention.status")
    assert list(statuses.order_by("pk").values_list("new_value", flat=True)) == [
        "Planifiée",
        "Terminée",
    ]


def test_work_done_today_is_accepted(bureau, technicien, geneva_today):
    today = Appointment(date(2026, 12, 22), date(2026, 12, 22), AppointmentSlot.MATIN)
    created = _create(bureau, appointment=today, workers=[technicien], done=True)
    assert created.intervention.status == Status.TERMINEE


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"appointment": MORNING}, creation.DONE_NEEDS),
        ({"workers": "technicien"}, creation.DONE_NEEDS),
        (
            {
                "appointment": Appointment(
                    date(2026, 12, 23), date(2026, 12, 23), AppointmentSlot.MATIN
                ),
                "workers": "technicien",
            },
            creation.DONE_IN_FUTURE,
        ),
    ],
)
def test_the_service_checks_work_already_done_again(
    bureau, technicien, geneva_today, extra, message
):
    if extra.get("workers") == "technicien":
        extra = {**extra, "workers": [technicien]}
    before = Intervention.objects.count()
    with pytest.raises(ValidationError, match=message):
        _create(bureau, done=True, **extra)
    assert Intervention.objects.count() == before


def test_the_form_puts_each_rule_under_its_field(office, technicien, geneva_today):
    future = _post(
        office,
        start_date="2026-12-21",
        end_date="2026-12-23",
        slot="matin",
        workers=[technicien.pk],
        already_done="on",
    )
    assert future.status_code == 200
    assert future.context["appointment_form"].errors == {"end_date": [creation.DONE_IN_FUTURE]}
    missing = _post(office, start_date="2026-12-21", slot="matin", already_done="on")
    assert missing.context["appointment_form"].errors == {"already_done": [creation.DONE_NEEDS]}
    assert not Intervention.objects.filter(description=PHONE_CALL["description"]).exists()


def test_saving_work_already_done_says_where_it_went(office, technicien, geneva_today):
    response = _post(
        office, start_date="2026-12-21", slot="matin", workers=[technicien.pk], already_done="on"
    )
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    assert _messages(response) == [
        f"Intervention {job.number} enregistrée et terminée : elle est dans « À facturer »."
    ]
    # Cahier de recette, V3 : ses heures ne sont pas créées, la fiche propose de les ajouter.
    assert response.url == f"/interventions/{job.number}/?fait=1"
    page = office.get(response.url).content.decode()
    assert (
        f"Travail déjà fait : les heures de {technicien.display_name} ne sont pas ajoutées à sa "
        "semaine."
    ) in page
    assert f'href="/interventions/{job.number}/heures/?fait=1">Ajouter ses heures</a>' in page


def test_the_hours_prompt_speaks_of_each_worker_and_leaves_with_hours(
    office, technicien, technicien_b, geneva_today
):
    response = _post(
        office,
        start_date="2026-12-21",
        slot="matin",
        workers=[technicien.pk, technicien_b.pk],
        already_done="on",
    )
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    page = office.get(response.url).content.decode()
    assert "ne sont pas ajoutées à leur semaine." in page
    assert "Ajouter leurs heures</a>" in page
    # Sans l'enregistrement, ou une fois une heure saisie, la fiche n'en parle plus.
    plain = office.get(f"/interventions/{job.number}/").content.decode()
    assert "Travail déjà fait : les heures" not in plain
    TimeEntry.objects.create(
        intervention=job,
        worker=technicien,
        day=date(2026, 12, 21),
        duration_minutes=120,
        entered_by=technicien,
    )
    assert "Travail déjà fait : les heures" not in office.get(response.url).content.decode()


def _checked(page, worker) -> bool:
    return bool(re.search(rf'name="worker" value="{worker.pk}"[^>]*checked', page))


def test_hours_of_work_already_done_are_prefilled_and_accepted(
    office, technicien, technicien_b, geneva_today
):
    """Recettes R18-1 et R18-2 : le jour du travail déjà fait devient la réception ; « Ajouter
    leurs heures » met le formulaire en tête, jour, début, fin et première personne remplis ;
    les heures de ce jour passé sont acceptées, puis la personne suivante est proposée."""
    _post(
        office,
        start_date="2026-12-21",
        slot="heure",
        start_time="19:00",
        end_time="21:00",
        workers=[technicien.pk, technicien_b.pk],
        already_done="on",
    )
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    received = timezone.localtime(job.created_at)
    assert (received.date(), received.time()) == (date(2026, 12, 21), time(19))
    url = f"/interventions/{job.number}/heures/"
    first, second = sorted([technicien, technicien_b], key=planning.name_order)
    page = office.get(f"{url}?fait=1").content.decode()
    assert (
        page.index('id="ajouter"') < page.index('id="saisies"') < page.index('id="duree-comptee"')
    )
    assert 'name="day" value="2026-12-21"' in page
    assert 'name="start_time" value="19:00"' in page
    assert 'name="end_time" value="21:00"' in page
    assert _checked(page, first) and not _checked(page, second)
    hours = {"day": "2026-12-21", "start_time": "19:00", "end_time": "21:00"}
    job.refresh_from_db()
    added = office.post(f"{url}?fait=1", {"version": job.version, "worker": first.pk, **hours})
    assert added.status_code == 302 and added.url == f"{url}?fait=1"
    page = office.get(added.url).content.decode()
    assert _checked(page, second) and not _checked(page, first)
    job.refresh_from_db()
    last = office.post(f"{url}?fait=1", {"version": job.version, "worker": second.pk, **hours})
    assert last.status_code == 302 and last.url == url
    assert TimeEntry.objects.filter(intervention=job, day=date(2026, 12, 21)).count() == 2
    # Les heures saisies : la liste reprend sa place en tête, le formulaire en bas.
    page = office.get(url).content.decode()
    assert page.index('id="saisies"') < page.index('id="ajouter"')


# Vues : « Nouvelle intervention » passe toujours par create_and_plan (US1, T011, R3) -----------

URL = "/interventions/nouvelle/"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


# La partie « Rendez-vous », toujours ouverte (FR-001, D-467).
APPOINTMENT = '<fieldset class="section appointment">'


def _post(client, **changes):
    return client.post(URL, {**PHONE_CALL, "token": str(uuid.uuid4()), **changes})


def test_an_appointment_error_keeps_the_attachment_notice(office, settings, tmp_path):
    """FR-015 : le navigateur ne garde pas les fichiers ; l'avis de les joindre à nouveau reste
    là quand c'est le rendez-vous qui est faux, et rien n'est enregistré."""
    settings.MEDIA_ROOT = tmp_path / "media"
    response = _post(
        office, work_order_file=files.pdf("bon.pdf"), start_date="2026-12-21", slot="heure"
    )
    page = response.content.decode()
    assert response.status_code == 200
    assert "Joignez à nouveau vos fichiers" in page
    assert APPOINTMENT in page
    # Les pièces jointes restent ouvertes, même au téléphone, pour les joindre à nouveau (D-468).
    assert '<details class="section fold attachments" open>' in page
    assert not Intervention.objects.filter(description=PHONE_CALL["description"]).exists()
    assert files.stored_files(settings.MEDIA_ROOT) == []


def _messages(response) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_saving_without_appointment_keeps_the_old_message(office):
    response = _post(office)
    assert response.status_code == 302
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    assert _messages(response) == [f"Intervention {job.number} enregistrée."]
    assert FieldSubmission.objects.filter(intervention=job).exists()


def test_saving_with_a_day_and_a_worker_plans_it(office, technicien):
    response = _post(office, start_date="2026-12-21", slot="matin", workers=[technicien.pk])
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    assert job.status == Status.PLANIFIEE
    assert _messages(response)[0].startswith(
        f"Intervention {job.number} enregistrée et planifiée : lundi 21.12.2026, le matin, avec "
    )


def test_an_error_keeps_everything(office, technicien):
    response = _post(office, start_date="2026-12-21", slot="heure", workers=[technicien.pk])
    assert response.status_code == 200
    page = response.content.decode()
    assert PHONE_CALL["description"].replace("'", "&#x27;") in page
    assert APPOINTMENT in page and 'name="start_date" value="2026-12-21"' in page
    assert not Intervention.objects.filter(description=PHONE_CALL["description"]).exists()


def test_a_page_opened_before_the_update_still_saves(office):
    """Sans jeton (page ouverte avant la mise en ligne) : enregistrée, rien n'est perdu (D-071)."""
    response = office.post(URL, PHONE_CALL)
    assert response.status_code == 302
    job = Intervention.objects.get(description=PHONE_CALL["description"])
    assert FieldSubmission.objects.filter(intervention=job).count() == 1


def test_a_damaged_token_is_refused_without_saving(office):
    response = _post(office, token="pas-un-jeton")
    assert response.status_code == 200
    page = response.content.decode()
    assert "Ce formulaire est incomplet : recommencez depuis sa dernière version." in page
    assert '<a href="">Ouvrir la dernière version</a>' in page
    assert not Intervention.objects.filter(description=PHONE_CALL["description"]).exists()


def test_the_same_page_sent_twice_opens_the_first_intervention(office):
    token = str(uuid.uuid4())
    first = office.post(URL, {**PHONE_CALL, "token": token})
    again = office.post(URL, {**PHONE_CALL, "token": token})
    assert again.status_code == 302 and again.url == first.url
    assert Intervention.objects.filter(description=PHONE_CALL["description"]).count() == 1


def test_a_page_sent_by_another_account_is_refused(login_client, bureau, direction):
    token = str(uuid.uuid4())
    login_client(bureau).post(URL, {**PHONE_CALL, "token": token})
    response = login_client(direction).post(URL, {**PHONE_CALL, "token": token})
    assert response.status_code == 200
    assert creation.FORM_USED in response.content.decode()
    assert creation.FORM_USED.endswith('<a href="">Ouvrir la dernière version</a>')


# Préremplissage depuis l'adresse (US4, T025, FR-013, contrat avec le lot L4b) ---------------


def _prefill(**params):
    query = QueryDict(mutable=True)
    for name, value in params.items():
        query.setlist(name, value if isinstance(value, list) else [value])
    return prefill(query)


def test_the_parameter_names_and_moments_are_frozen():
    """Le planning (lot L4b) ouvre la page avec ces noms et ces valeurs : les changer le casse."""
    names = (
        forms_planning.PREFILL_DAY,
        forms_planning.PREFILL_WORKER,
        forms_planning.PREFILL_SLOT,
        forms_planning.PREFILL_START,
        forms_planning.PREFILL_END,
    )
    assert names == ("jour", "personne", "moment", "debut", "fin")
    assert set(AppointmentSlot.values) == {"matin", "apres_midi", "journee", "heure"}


def test_every_right_value_is_taken(technicien, technicien_b):
    initial = _prefill(
        jour="2026-12-28",
        personne=[str(technicien.pk), str(technicien_b.pk)],
        moment="heure",
        debut="07:30",
        fin="11:00",
    )
    assert sorted(initial.pop("workers")) == sorted([technicien.pk, technicien_b.pk])
    assert initial == {
        "start_date": date(2026, 12, 28),
        "slot": "heure",
        "start_time": time(7, 30),
        "end_time": time(11),
    }


@pytest.mark.parametrize(
    "params",
    [
        {"jour": "2026-02-30"},
        {"jour": "28.12.2026"},
        {"jour": "1999-12-28"},
        {"personne": "abc"},
        {"personne": "999999"},
        {"moment": "soir"},
        {"debut": "07:30", "fin": "11:00"},  # sans moment=heure
        {"moment": "matin", "debut": "07:30"},  # heures seulement avec « heure »
        {},
    ],
)
def test_a_wrong_or_absent_value_is_ignored_silently(params):
    initial = _prefill(**params)
    if params.get("moment") == "matin":
        assert initial == {"slot": "matin"}
    else:
        assert initial == {}


def test_the_first_right_value_of_a_repeated_parameter_wins(technicien):
    initial = _prefill(
        jour=["faux", "2026-12-28", "2026-12-29"],
        moment=["soir", "journee", "matin"],
        personne=["x", str(technicien.pk), "999999"],
    )
    assert initial["start_date"] == date(2026, 12, 28)
    assert initial["slot"] == "journee"
    assert initial["workers"] == [technicien.pk]


def test_hours_need_the_precise_moment(technicien):
    initial = _prefill(moment="heure", debut=["25:00", "08:15"], fin="pas-une-heure")
    assert initial == {"slot": "heure", "start_time": time(8, 15)}


def test_an_inactive_or_office_account_is_not_checked(technicien, bureau):
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    assert _prefill(personne=[str(technicien.pk), str(bureau.pk)]) == {}


def test_the_page_opens_prefilled_and_saves_nothing(office, technicien):
    before = (Intervention.objects.count(), FieldSubmission.objects.count())
    page = office.get(
        URL, {"jour": "2026-12-28", "personne": technicien.pk, "moment": "matin"}
    ).content.decode()
    assert APPOINTMENT in page
    assert 'name="start_date" value="2026-12-28"' in page
    assert re.search(rf'value="{technicien.pk}"[^>]*\bchecked>', page)
    assert re.search(r'value="matin"[^>]*\bchecked', page)
    assert "Sous chaque nom, sa journée du lundi 28.12.2026." in page
    assert (Intervention.objects.count(), FieldSubmission.objects.count()) == before


def test_without_parameters_the_part_is_open_and_empty(office):
    """FR-001, D-467 : toujours ouverte, au téléphone comme au bureau ; vide, rien ne change."""
    page = office.get(URL, {"jour": "faux"}).content.decode()
    assert APPOINTMENT in page and '<details class="appointment' not in page
    assert re.search(r'<input type="date" name="start_date"(?![^>]*\bvalue=)[^>]*>', page)
    assert not re.search(r'<input type="checkbox" name="workers"[^>]*\bchecked>', page)


# Page plus courte (relecture de la PR 77, D-468) -----------------------------------------------


def test_the_page_is_three_groups_with_the_button_last(office):
    page = office.get(URL).content.decode()
    groups = ("request-who", "request-what", "request-more")
    order = [page.index(f'<div class="{name}"') for name in groups]
    assert order == sorted(order)
    assert page.index('<div class="actions request-actions">') > order[-1]
    assert page.index('<fieldset class="section demand">') < page.index(APPOINTMENT)


def test_invoice_is_folded_until_it_has_a_value_or_an_error(office):
    page = office.get(URL).content.decode()
    assert '<details class="section fold invoice">' in page
    assert "<summary>Facturer à quelqu'un d'autre</summary>" in page
    response = _post(office, description="", invoice_name="Régie Facture SA")
    assert response.status_code == 200
    assert '<details class="section fold invoice" open>' in response.content.decode()


@pytest.mark.parametrize(
    ("sent", "opened"),
    [
        ({"city": ""}, False),  # la localité oubliée
        ({"requester_kind": ""}, False),  # le type du demandeur : un seul « Type » à l'écran
        ({"invoice_email": "client@exemple"}, True),
        ({"invoice_id": "999999"}, True),  # disparu du répertoire : une erreur, rien d'écrit
    ],
)
def test_a_mistake_elsewhere_leaves_the_invoice_part_folded(office, sent, opened):
    """Constat R25-11 : ouverte avec quatre champs vides et sans erreur, elle fait croire qu'il
    faut les remplir ; seul le champ oublié attire l'œil."""
    response = _post(office, **sent)
    page = response.content.decode()
    assert response.status_code == 200 and 'class="errorlist"' in page
    assert ('<details class="section fold invoice" open>' in page) is opened


def test_attachments_fold_on_a_phone_only_when_empty(office):
    """Ouvertes dans la page (sans script, et dès 1024 px) ; le script les replie au téléphone,
    sauf si elles reviennent avec une erreur ou des fichiers à joindre à nouveau."""
    page = office.get(URL).content.decode()
    assert '<details class="section fold attachments" open data-fold-below="64rem">' in page


def test_short_choices_and_helps(office):
    page = office.get(URL).content.decode()
    assert 'class="radios inline"' in page  # rôle du contact, à la suite
    assert 'class="radios two-columns"' in page  # créneau, deux colonnes au téléphone
    assert (
        "Elle est « Terminée », dans « À facturer » ; personne n'est prévenu. "
        "Ajoutez ensuite les heures à la semaine de l'intervenant."
    ) in page


def test_formats_once_and_who_sees_each_file(office):
    """Retouche de la PR 77 (D-468) : les formats une fois au-dessus des tuiles ; sous chacune,
    qui voit le fichier, ce que fait l'application (bon caché, autres documents « Bureau
    seulement » d'avance, D-643)."""
    page = office.get(URL).content.decode().replace("&#x27;", "'")
    assert page.count("20 Mo au plus par fichier") == 1
    assert "PDF ou images, 20 Mo au plus par fichier." in page
    assert "Caché au technicien ; vous pourrez le lui montrer." in page
    assert "« Bureau seulement » d'avance ; vous pourrez les montrer au technicien." in page


def test_the_lodging_label_follows_the_kind_without_script(office):
    page = office.get(URL).content.decode()
    assert (
        '<label for="id_designation"><span class="for-lodging">N° ou nom du logement</span>'
        '<span class="for-common">Emplacement</span></label>'
    ) in page


def test_the_email_has_its_own_line_and_the_phone_its_width(office):
    page = office.get(URL).content.decode()
    assert re.search(r'<div class="field wide">\s*<label for="id_requester_email">E-mail ', page)
    assert '<div class="field tel">' in page


def test_the_edit_page_saves_with_a_short_button(office, bureau):
    """Règle commune du lot L2 : le bouton d'une modification s'appelle « Enregistrer »,
    « Annuler » à sa droite ; la création garde « Enregistrer l'intervention »."""
    item = factories.intervention(bureau)
    page = office.get(f"/interventions/{item.number}/modifier/").content.decode()
    actions = page[page.index('<div class="actions request-actions">') :]
    actions = actions[: actions.index("</div>")]
    button = '<button type="submit" class="cta i-check">Enregistrer</button>'
    assert re.search(rf'{re.escape(button)}\s*<a class="button secondary"', actions)
    page = office.get(URL).content.decode()
    label = '<span>Enregistrer<span class="label-more"> l\'intervention</span></span>'
    assert f"{label}</button>" in page


def test_files_are_who_sees_them_after_saving(office):
    """La phrase sous chaque tuile dit vrai : le bon est caché au technicien, les autres
    documents lui sont visibles (D-020)."""
    response = office.post(
        URL,
        {
            **PHONE_CALL,
            "work_order_file": files.pdf("bon.pdf"),
            "documents": [files.pdf("plan.pdf")],
        },
    )
    assert response.status_code == 302, response.content.decode()[:2000]
    created = Intervention.objects.get(number=response.url.split("/")[-2])
    seen = {item.original_name: item.visible_to_field for item in created.attachments.all()}
    # Le bon et les autres documents restent au bureau d'avance (D-020, D-643).
    assert seen == {"bon.pdf": False, "plan.pdf": False}


# Droits (US5, T027, TM-095) ------------------------------------------------------------------


@pytest.fixture
def field_accounts(login_client, technicien, bureau):
    company = factories.company(bureau)
    partner = factories.subcontractor(company, username="partenaire.test")
    return [login_client(technicien), login_client(partner)]


def test_field_accounts_are_refused_everywhere(field_accounts, technicien):
    for client in field_accounts:
        assert client.get(URL).status_code == 403
        assert client.post(URL, {**PHONE_CALL, "token": str(uuid.uuid4())}).status_code == 403
        refused = client.get("/interventions/intervenants-du-jour/", {"start_date": "2026-12-21"})
        assert refused.status_code == 403
        assert "workers-day" not in refused.content.decode()
        assert "Sous chaque nom" not in refused.content.decode()
    assert not Intervention.objects.filter(description=PHONE_CALL["description"]).exists()
