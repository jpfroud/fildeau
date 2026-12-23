"""Ce que les congés, les absences et les fermetures disent (constats R28-1, R28-3, R44-4, R46-5,
R46-7, R46-8, R46-11 et R47-2 de la recette ; D-842). Données fictives."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.interventions.absences import add_absence
from apps.staff import balance, leave
from tests import factories
from tests.staff.conftest import leave_data, next_monday
from tests.staff.test_leave_pages import _text
from tests.worksites import make

pytestmark = pytest.mark.django_db

MINE = "/profil/conges/"


@pytest.fixture
def monday() -> date:
    """Un lundi de mars : jamais une semaine à cheval sur deux années."""
    return next_monday(date(timezone.localdate().year + 1, 3, 1))


def test_the_plural_starts_at_two():
    assert [balance.days_label(Decimal(value)) for value in ("0", "1", "1.5", "2")] == [
        "0 jour",
        "1 jour",
        "1,5 jour",
        "2 jours",
    ]


@pytest.mark.parametrize("decision", ["refuse", "cancel", "withdraw"])
def test_days_are_taken_only_once_accepted(login_client, direction, technicien, monday, decision):
    asked = leave.request_leave(leave_data(monday, monday + timedelta(days=4)), actor=technicien)
    client = login_client(technicien)
    address = f"{MINE}?annee={monday.year}"
    assert "5 jours demandés" in _text(client.get(address))
    if decision == "withdraw":
        leave.accept(asked.pk, actor=direction)
        assert "5 jours pris sur le solde" in _text(client.get(address))
    actor = technicien if decision == "cancel" else direction
    getattr(leave, decision)(asked.pk, actor=actor)
    page = _text(client.get(address))
    assert "5 jours demandés" in page and "pris sur le solde" not in page


def test_a_leave_over_two_years_says_the_days_of_each(login_client, direction, technicien):
    leave.add_leave(technicien, leave_data(date(2026, 12, 28), date(2027, 1, 8)), actor=direction)
    page = _text(login_client(technicien).get(f"{MINE}?annee=2027"))
    assert "4 jours en 2026, 6 jours en 2027, pris sur le solde" in page


def test_a_leave_on_free_days_is_refused(login_client, direction, technicien, monday):
    saturday = monday + timedelta(days=5)
    with pytest.raises(ValidationError, match="Vous ne travaillez pas ces jours-là"):
        leave.request_leave(leave_data(saturday, saturday + timedelta(days=1)), actor=technicien)
    data = {
        "kind": "vacances",
        "start_date": saturday.isoformat(),
        "end_date": saturday.isoformat(),
        "period": "journee",
    }
    for person in (technicien, direction):
        page = _text(login_client(person).post(reverse("staff:my_leave_new"), data))
        assert "Vous ne travaillez pas ces jours-là" in page
    leave.request_leave(leave_data(saturday, saturday + timedelta(days=2)), actor=technicien)


def test_my_leave_also_names_the_absences_the_office_noted(
    login_client, bureau, technicien, technicien_b, monday
):
    for person, reason in ((technicien, "formation"), (technicien_b, "autre")):
        add_absence(
            worker=person,
            start_date=monday,
            end_date=monday,
            period="journee",
            reason=reason,
            actor=bureau,
        )
    page = _text(login_client(technicien).get(f"{MINE}?annee={monday.year}"))
    assert "Absences notées par le bureau" in page
    assert "Formation, pas déduit des vacances" in page
    assert "Autre, pas déduit" not in page  # jamais celle d'une autre personne


def test_absences_show_the_office_too(login_client, direction, bureau, technicien, monday):
    leave.add_leave(bureau, leave_data(monday), actor=direction)
    leave.request_leave(leave_data(monday), actor=direction)  # en attente : pas une absence
    page = _text(login_client(bureau).get(reverse("planning:absences")))
    assert f"{bureau.display_name} Le {monday:%d.%m.%Y}" in page
    assert direction.display_name + " Le" not in page
    assert login_client(technicien).get(reverse("planning:absences")).status_code == 403


def test_a_closure_says_what_is_already_planned(login_client, direction, technicien, monday):
    client = login_client(direction)
    data = {
        "start_date": monday.isoformat(),
        "end_date": (monday + timedelta(days=1)).isoformat(),
        "label": "Pont",
    }
    tuesday = monday + timedelta(days=1)
    factories.planned(direction, [technicien], tuesday)
    site = make.worksite(direction)
    make.step(site, direction, start=tuesday, end=tuesday, team=[technicien])
    response = client.post(reverse("staff:closure_add"), data)
    page = client.get(response.url)
    assert "1 intervention et 1 étape sont déjà prévues ces jours-là" in _text(page)
    link = f"{reverse('planning:day')}?jour={tuesday.isoformat()}"
    assert link in page.content.decode()
    # Une étape ne se voit pas au planning un jour fermé : son chantier s'ouvre d'ici.
    assert reverse("worksites:detail", args=[site.number]) in page.content.decode()


def test_the_address_of_a_form_opens_a_page_with_a_way_back(login_client, direction, technicien):
    url = reverse("staff:closure_add")
    response = login_client(direction).get(url, headers={"accept": "text/html"})
    assert response.status_code == 405 and response["Allow"] == "POST"
    page = response.content.decode()
    assert "Retour à l'accueil" in page and "fermeture" not in page
    assert login_client(technicien).get(url, headers={"accept": "text/html"}).status_code == 403
