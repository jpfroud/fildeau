"""Ajouter puis compléter un employé, ses jours de travail, son départ (constats R44-5, R45-1 à
R45-4, R45-6 et R48-4 de la recette ; D-843). Données fictives."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import open_work
from apps.accounts.models import User
from apps.interventions import services
from apps.interventions.appointments import Appointment
from apps.staff import leave, photos, schedules
from apps.staff.models import HALF_DAY_FIELDS, Employee, WorkSchedule
from tests import factories
from tests.staff.test_leave_pages import _text
from tests.staff.test_new_employee import PERSON
from tests.timesheets.conftest import set_company_hours

pytestmark = pytest.mark.django_db

WORKED = {
    name: "on"
    for name in HALF_DAY_FIELDS
    if name.startswith(("monday", "tuesday", "wednesday", "thursday"))
}


def _picture():
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (32, 32), "navy").save(out, "PNG")
    return photos.reduce(_upload(out.getvalue()))


def _upload(content):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile("portrait.png", content, content_type="image/png")


def test_a_part_time_leads_to_the_work_days_then_the_card_empties(login_client, direction):
    client = login_client(direction)
    refused = _text(client.post(reverse("staff:new"), PERSON | {"working_time": "partiel"}))
    assert "Choisissez le taux d'activité." in refused
    data = PERSON | {"working_time": "partiel", "activity_rate": "80"}
    response = client.post(reverse("staff:new"), data)
    person = User.objects.get(username="elodie.de-la-fontaine")
    assert response.url == reverse("staff:schedule", args=[person.pk])
    assert Employee.objects.get(user=person).activity_rate == 80
    card = reverse("staff:detail", args=[person.pk])
    year = timezone.localdate().year
    page = _text(client.get(card))
    listed = page.split("À compléter")[-1]
    assert listed.index("Jours de travail") < listed.index(f"Droit aux vacances {year}")
    client.post(response.url, {"valid_from": "2027-01-04", **WORKED})
    leave.save_entitlement(person, year, 20, 0, actor=direction)
    assert "À compléter Photo" in _text(client.get(card))
    photos.set_photo(person, _picture(), actor=direction)
    assert 'id="a-completer"' not in client.get(card).content.decode()


def test_a_full_time_owes_no_work_days_and_the_office_sees_no_card(
    login_client, direction, bureau, technicien
):
    client = login_client(direction)
    client.post(reverse("staff:new"), PERSON | {"working_time": "plein", "activity_rate": "50"})
    person = User.objects.get(username="elodie.de-la-fontaine")
    assert Employee.objects.get(user=person).activity_rate == 100
    page = client.get(reverse("staff:detail", args=[person.pk])).content.decode()
    assert "Droit aux vacances" in page and f'href="/employes/{person.pk}/jours' in page
    listed = '<li><a class="row-link" href="{}"'
    assert listed.format(reverse("staff:schedule", args=[person.pk])) not in page
    page = login_client(bureau).get(reverse("staff:detail", args=[technicien.pk]))
    assert "a-completer" not in page.content.decode()


def test_the_provisional_password_rule_is_the_same_sentence(login_client, direction, technicien):
    client = login_client(direction)
    until = timezone.localtime() + timedelta(days=30)
    rule = f"à changer à la première connexion, avant le {until:%d.%m.%Y}"
    assert rule in _text(client.get(reverse("staff:new")))
    response = client.post(reverse("staff:new"), PERSON)
    assert rule in _text(client.get(response.url))
    person = User.objects.get(username="elodie.de-la-fontaine")
    account = _text(client.get(reverse("accounts:detail", args=[person.pk])))
    assert rule in account
    assert rule in _text(client.get(reverse("accounts:password_reset", args=[technicien.pk])))


def test_the_history_never_names_a_closed_day(login_client, direction, technicien):
    set_company_hours()  # du lundi au vendredi
    url = reverse("staff:schedule", args=[technicien.pk])
    client = login_client(direction)
    closed = {name: "on" for name in HALF_DAY_FIELDS if name.startswith(("sat", "sun"))}
    client.post(url, {"valid_from": "2027-01-04", **WORKED, **closed})
    page = _text(client.get(url))
    assert "Lun, mar, mer, jeu" in page and "sam" not in page.split("Historique")[1].lower()
    # Rien de coché un jour ouvert : refusé, et dit.
    page = _text(client.post(url, {"valid_from": "2027-02-01", **closed}))
    assert "Cochez au moins une demi-journée" in page
    assert WorkSchedule.objects.count() == 1
    full = dict.fromkeys(HALF_DAY_FIELDS, True) | {"saturday_morning": False}
    assert (
        schedules.shown_summary(full, schedules.opened_fields())
        == "chaque demi-journée où l'entreprise travaille"
    )


def test_each_person_sees_only_her_photo_in_her_profile(
    login_client, direction, technicien, technicien_b
):
    photos.set_photo(technicien, _picture(), actor=direction)
    address = reverse("staff:photo", args=[technicien.pk])
    mine = login_client(technicien)
    assert f'src="{address}?v=' in mine.get(reverse("accounts:profile")).content.decode()
    assert mine.get(address).status_code == 200
    other = login_client(technicien_b)
    assert "profile-photo" not in other.get(reverse("accounts:profile")).content.decode()
    assert other.get(address).status_code == 404


def test_after_each_settled_thing_the_list_is_one_touch_away(
    login_client, direction, bureau, technicien, technicien_b
):
    """Constat R48-4 : la suite se propose sous le message, et « ‹ » de la fiche y revient."""
    job = factories.planned(bureau, [technicien], date(2027, 3, 1))
    listed = reverse("accounts:open_work", args=[technicien.pk])
    client = login_client(direction)
    sheet = reverse("interventions:detail", args=[job.number])
    assert listed not in client.get(sheet).content.decode()
    client.get(listed)
    assert f'href="{listed}"' in client.get(sheet).content.decode()  # la flèche
    job.refresh_from_db()
    services.plan_intervention(
        job,
        appointment=Appointment(date(2027, 3, 1), date(2027, 3, 1), "journee"),
        workers=[technicien_b],
        version=job.version,
        actor=direction,
    )
    client.post(reverse("accounts:unlock", args=[technicien.pk]))
    page = _text(client.get(reverse("staff:detail", args=[technicien.pk])))
    assert f"Revenir à « Encore au nom de {technicien.display_name} »" in page
    # Une fois : l'enregistrement d'après peut ne rien avoir à voir (T3b-2).
    client.post(reverse("accounts:unlock", args=[technicien.pk]))
    page = _text(client.get(reverse("staff:detail", args=[technicien.pk])))
    assert "Revenir à « Encore" not in page
    # Une heure après, plus rien n'est proposé.
    client.get(listed)
    session = client.session
    session[open_work.FROM_LIST] |= {"until": "2026-01-01T00:00:00+00:00"}
    session.save()
    client.post(reverse("accounts:unlock", args=[technicien.pk]))
    page = _text(client.get(reverse("staff:detail", args=[technicien.pk])))
    assert "Revenir à « Encore" not in page
