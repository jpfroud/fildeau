"""Deux Directions corrigent la même fiche (recette R48-7, R49-4, R46-13 ; D-661) : la seconde,
page ouverte avant l'enregistrement de la première, est avertie et rien n'est écrit ; la
correction de la première reste. Mécanisme commun : ``apps/core/seen.py``, ``tests/seen.py``.
Données fictives."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.seen import LATEST
from apps.staff import leave, schedules
from apps.staff.forms import WorkScheduleForm
from apps.staff.models import LeaveEntitlement
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db
YEAR = timezone.localdate().year + 1


@pytest.fixture
def two(login_client, direction, make_user):
    """Deux Directions, chacune dans son navigateur."""
    other = make_user("direction.deux", role="direction", first_name="Dora", last_name="Deux")
    return login_client(direction), login_client(other)


def test_account_page_never_gives_back_a_role_just_taken(two, bureau):
    """R48-7 : le rôle retiré ne revient pas quand l'autre page ne corrige que le prénom."""
    url = reverse("accounts:detail", args=[bureau.pk])
    second_one_is_told(
        *two, url, change={"role": "technicien"}, other={"first_name": "Basilia"}, label="Rôle"
    )
    bureau.refresh_from_db()
    assert (bureau.role, bureau.first_name) == ("technicien", "Basile")


def test_employee_sheet_keeps_the_phone_just_corrected(two, technicien):
    """R49-4 : le numéro corrigé par la première reste ; l'e-mail de la seconde attend."""
    url = reverse("staff:edit", args=[technicien.pk])
    second_one_is_told(
        *two,
        url,
        change={"work_phone": "000 111 22 77"},
        other={"work_email": "terrain@exemple.invalid"},
        label="Téléphone professionnel",
    )
    technicien.employee.refresh_from_db()
    assert technicien.employee.work_phone == "000 111 22 77"
    assert technicien.employee.work_email != "terrain@exemple.invalid"


def _right(client, person) -> dict:
    """La saisie du droit annuel, telle que la page d'une personne l'affiche."""
    response = client.get(f"{reverse('staff:employee_leave', args=[person.pk])}?annee={YEAR}")
    form = response.context["entitlement_form"]
    assert f'name="seen" value="{form["seen"].value()}"' in response.content.decode()
    return {name: form[name].value() for name in form.fields if form[name].value() is not None}


def test_annual_right_of_one_person_is_not_overwritten(two, direction, technicien):
    """R46-13 : 27 jours ; la première met 28, la seconde, page déjà ouverte, met 26."""
    leave.save_entitlement(technicien, YEAR, Decimal(27), Decimal(0), actor=direction)
    first, second = two
    data_first, data_second = _right(first, technicien), _right(second, technicien)
    url = reverse("staff:entitlement", args=[technicien.pk])
    assert first.post(url, data_first | {"days": "28"}).status_code == 302
    response = second.post(url, data_second | {"days": "26"})
    page = response.content.decode()
    assert response.status_code == 200 and LATEST in page and escape("Droit annuel") in page
    assert LeaveEntitlement.objects.get(employee=technicien, year=YEAR).days == 28


def _lines(client) -> dict:
    """La saisie de « Droits annuels » : chaque ligne, sa valeur lue et son empreinte."""
    response = client.get(f"{reverse('staff:entitlements')}?annee={YEAR}")
    data = {"year": YEAR}
    for line in response.context["lines"]:
        form = line.form
        for name, field in form.fields.items():
            value = form[name].value()
            data[form.add_prefix(name)] = "" if value is None else value
            if field.show_hidden_initial:
                data[form.add_initial_prefix(name)] = "" if value is None else value
    return data


def test_annual_rights_page_refuses_a_line_changed_meanwhile(two, direction, technicien):
    """R46-13 : la même chose sur « Droits annuels », une empreinte par ligne."""
    leave.save_entitlement(technicien, YEAR, Decimal(27), Decimal(0), actor=direction)
    first, second = two
    data_first, data_second = _lines(first), _lines(second)
    url = reverse("staff:entitlements")
    days = f"e{technicien.pk}-days"
    assert first.post(url, data_first | {days: "28"}).status_code == 302
    response = second.post(url, data_second | {days: "26"})
    page = response.content.decode()
    assert response.status_code == 200 and LATEST in page
    assert escape(technicien.display_name) in page
    assert LeaveEntitlement.objects.get(employee=technicien, year=YEAR).days == 28


def test_work_days_keep_the_change_just_saved(two, technicien):
    """R46-13 : jours de travail changés à partir d'aujourd'hui par la première ; la seconde,
    qui propose une autre date, est avertie de la case qu'elle remettrait."""
    today = timezone.localdate()
    worked = schedules.values_of(schedules.in_force(technicien, today))
    name = next(field for field, value in worked.items() if value)
    label = str(WorkScheduleForm().fields[name].label)
    url = reverse("staff:schedule", args=[technicien.pk])
    later = today.replace(day=1).replace(year=YEAR).isoformat()
    second_one_is_told(*two, url, change={name: "false"}, other={"valid_from": later}, label=label)
    assert not schedules.values_of(schedules.in_force(technicien, today))[name]


def test_a_page_opened_once_saves_normally(two, technicien):
    """Une seule page ouverte : l'enregistrement passe, comme avant."""
    url = reverse("staff:edit", args=[technicien.pk])
    first, _ = two
    data = opened(first, url)
    assert first.post(url, data | {"job_title": "Chef d'équipe"}).status_code == 302
    technicien.employee.refresh_from_db()
    assert technicien.employee.job_title == "Chef d'équipe"
