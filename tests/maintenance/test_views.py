"""Écrans du bureau : saisie depuis la fiche d'un lieu, fiche, modification, suspension, reprise
et arrêt (US1, US3 ; contracts/routes.md). Lieux, demandeurs et comptes fictifs."""

import datetime

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.directory.models import Building, Location, LocationKind, Requester
from apps.maintenance import services
from apps.maintenance.forms import RuleForm
from apps.maintenance.models import MaintenanceRule, State
from tests import factories, pages

pytestmark = pytest.mark.django_db

D = datetime.date


@pytest.fixture
def agency():
    return factories.requester("Régie des Essais")


@pytest.fixture
def place(agency):
    return factories.location(factories.building(managing_agency=agency))


def _post(place, agency, **changes):
    data = {
        "location": place.pk,
        "requester_id": agency.pk,
        "subject": "Contrôle de la ventilation",
        "description": "Nettoyer les bouches d'aération.",
        "every": "1",
        "unit": "year",
        "next_due": "2027-09-15",
        "ends_on": "",
        "lead_days": "30",
    }
    data.update(changes)
    return data


def _messages(response) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_the_office_saves_a_rule_from_the_location_page(login_client, bureau, place, agency, today):
    office = login_client(bureau)
    page = office.get(reverse("maintenance:create"), {"lieu": place.pk}).content.decode()
    assert place.place in page
    # La régie de l'immeuble est proposée comme demandeur (T014).
    assert f'name="requester_id" value="{agency.pk}"' in page
    response = office.post(reverse("maintenance:create"), _post(place, agency))
    rule = MaintenanceRule.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("maintenance:detail", args=[rule.pk])
    assert (rule.first_due, rule.counts_from, rule.created_by) == (D(2027, 9, 15), today, bureau)
    assert (rule.location, rule.requester, rule.state) == (place, agency, State.ACTIVE)
    detail = pages.as_read(office.get(response["Location"]).content.decode())
    assert "Tous les ans" in detail
    assert "Échéance le <strong>15.09.2027</strong> · demande prévue le 16.08.2027" in detail
    assert "Entretien enregistré" in detail  # journal


# Regression: ISSUE-001 — jour de création déjà arrivé affiché « demande prévue le » (date passée)
# Found by /qa on 2026-12-19
# Report: .local/qa-f14/run-20261219T084209Z/qa-report-localhost-8799-2026-12-19.md
def test_the_detail_says_tomorrow_morning_for_a_creation_day_already_come(
    login_client, bureau, today
):
    """Entretien enregistré dix-neuf jours avant son échéance : la demande vient au passage
    suivant du serveur (spec, cas limites), la fiche ne montre pas une date passée."""
    rule = factories.maintenance_rule(bureau, first_due=D(2027, 7, 20), counts_from=today)
    url = reverse("maintenance:detail", args=[rule.pk])
    detail = pages.as_read(login_client(bureau).get(url).content.decode())
    assert "Échéance le <strong>20.07.2027</strong> · demande au plus tard demain matin" in detail
    assert "prévue le 20.06.2027" not in detail


def test_without_a_place_the_page_asks_for_one(login_client, bureau, place, today):
    office = login_client(bureau)
    page = office.get(reverse("maintenance:create")).content.decode()
    assert "Lieu de l'entretien" in page and 'name="subject"' not in page
    found = office.get(
        reverse("maintenance:create"), {"adresse": place.building.street_line}
    ).content.decode()
    assert f'href="?lieu={place.pk}"' in found
    unknown = office.get(reverse("maintenance:create"), {"lieu": "999999"}).content.decode()
    assert "Lieu de l'entretien" in unknown and 'name="subject"' not in unknown
    # Rien n'est créé dans le répertoire par la recherche.
    nothing = office.get(reverse("maintenance:create"), {"adresse": "Rue Inconnue 9"})
    assert "Aucun immeuble du répertoire" in nothing.content.decode()


def test_the_places_show_while_typing(login_client, bureau, place, today):
    """Constat R08-1 : les lieux s'affichent pendant la frappe, sans Entrée. Le champ redemande
    la page et en garde la liste des lieux ; sans script, Entrée la montre comme avant."""
    office = login_client(bureau)
    url = reverse("maintenance:create")
    page = office.get(url).content.decode()
    assert f'hx-get="{url}"' in page
    assert 'hx-trigger="input changed delay:300ms"' in page
    assert 'hx-select="#lieux"' in page and '<div id="lieux">' in page
    found = office.get(
        url, {"adresse": place.building.street_line}, headers={"HX-Request": "true"}
    ).content.decode()
    places = found.split('<div id="lieux">', 1)[1]
    assert f'href="?lieu={place.pk}"' in places


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"next_due": "2027-06-30"}, "next_due", "aujourd'hui ou plus tard"),
        ({"next_due": "31.02.2027"}, "next_due", "Indiquez une date"),
        ({"ends_on": "2027-09-01"}, "ends_on", "La fin est le 15.09.2027 ou plus tard"),
        ({"every": "0"}, "every", "de 1 à 999"),
        ({"every": "1000"}, "every", "de 1 à 999"),
        ({"every": "deux"}, "every", "nombre entier"),
        ({"lead_days": "366"}, "lead_days", "de 0 à 365"),
        ({"lead_days": "-1"}, "lead_days", "de 0 à 365"),
        ({"subject": "x" * 81}, "subject", "80 caractères au plus"),
        ({"subject": "   "}, "subject", "Indiquez l'objet"),
        ({"description": "   "}, "description", "Décrivez l'entretien."),
        ({"unit": "decade"}, "unit", "Choisissez l'unité."),
        ({"requester_id": "", "requester_name": ""}, "requester_name", "Indiquez le demandeur."),
        ({"requester_id": "999999"}, "requester_id", "plus dans le répertoire"),
        ({"location": ""}, "location", "Choisissez le lieu de l'entretien."),
    ],
)
def test_each_mistake_is_said_next_to_its_field(
    login_client, bureau, place, agency, today, changes, field, message
):
    response = login_client(bureau).post(
        reverse("maintenance:create"), _post(place, agency, **changes)
    )
    assert response.status_code == 200
    assert message in response.context["form"].errors[field][0]
    assert not MaintenanceRule.objects.exists()


def test_a_new_requester_is_added_like_for_a_request(login_client, bureau, place, agency, today):
    office = login_client(bureau)
    data = _post(
        place, agency, requester_id="", requester_name="Gérance Nouvelle", requester_kind="regie"
    )
    office.post(reverse("maintenance:create"), data)
    office.post(reverse("maintenance:create"), data)
    assert Requester.objects.filter(name="Gérance Nouvelle").count() == 1
    assert MaintenanceRule.objects.filter(requester__name="Gérance Nouvelle").count() == 2


def test_only_active_field_accounts_are_usual_workers(
    login_client, bureau, technicien, make_user, place, agency, today
):
    gone = make_user("tech.parti", role="technicien", is_active=False)
    assert list(RuleForm().fields["usual_workers"].queryset) == [technicien]
    office = login_client(bureau)
    refused = office.post(
        reverse("maintenance:create"), _post(place, agency, usual_workers=[gone.pk])
    )
    assert "usual_workers" in refused.context["form"].errors
    office.post(reverse("maintenance:create"), _post(place, agency, usual_workers=[technicien.pk]))
    assert list(MaintenanceRule.objects.get().usual_workers.all()) == [technicien]


def test_editing_the_subject_keeps_a_month_end_series(login_client, bureau, today):
    """Tous les mois depuis le 31.01 : la prochaine échéance montrée est le 30.09 ; réenregistrer
    sans changer le rythme ne repart pas du 30 (R1, FR-003)."""
    rule = factories.maintenance_rule(
        bureau, every=1, unit="month", first_due=D(2027, 1, 31), counts_from=D(2027, 9, 1)
    )
    office = login_client(bureau)
    page = office.get(reverse("maintenance:edit", args=[rule.pk]))
    assert page.context["form"].initial["next_due"] == D(2027, 9, 30)
    data = _post(
        rule.location,
        rule.requester,
        subject="Nouveau titre",
        description=rule.description,
        every="1",
        unit="month",
        next_due="2027-09-30",
        version=str(rule.version),
    )
    response = office.post(reverse("maintenance:edit", args=[rule.pk]), data)
    assert response.status_code == 302
    rule.refresh_from_db()
    assert (rule.subject, rule.first_due, rule.counts_from) == (
        "Nouveau titre",
        D(2027, 1, 31),
        D(2027, 9, 1),
    )
    assert [step.due for step in services.upcoming(rule)] == [
        D(2027, 9, 30),
        D(2027, 10, 31),
        D(2027, 11, 30),
    ]


def test_changing_the_rhythm_restarts_the_series_from_today(login_client, bureau, rule, today):
    data = _post(
        rule.location,
        rule.requester,
        subject=rule.subject,
        description=rule.description,
        every="3",
        unit="month",
        next_due="2027-10-15",
        version=str(rule.version),
    )
    login_client(bureau).post(reverse("maintenance:edit", args=[rule.pk]), data)
    rule.refresh_from_db()
    assert (rule.every, rule.first_due, rule.counts_from) == (3, D(2027, 10, 15), today)


def test_a_stale_form_changes_nothing(login_client, bureau, rule, today):
    office = login_client(bureau)
    old_version = rule.version
    MaintenanceRule.objects.filter(pk=rule.pk).update(version=old_version + 1)
    data = _post(
        rule.location,
        rule.requester,
        subject="Écrasé ?",
        description=rule.description,
        every="6",
        unit="month",
        next_due="2027-08-31",
        version=str(old_version),
    )
    response = office.post(reverse("maintenance:edit", args=[rule.pk]), data)
    assert response.status_code == 200
    assert services.STALE in _messages(response)
    rule.refresh_from_db()
    assert rule.subject == "Détartrage du chauffe-eau"


def test_suspend_resume_and_stop(login_client, bureau, rule, today):
    office = login_client(bureau)
    office.post(reverse("maintenance:suspend", args=[rule.pk]), {"version": rule.version})
    rule.refresh_from_db()
    assert rule.state == State.SUSPENDED
    office.post(reverse("maintenance:resume", args=[rule.pk]), {"version": rule.version})
    rule.refresh_from_db()
    assert (rule.state, rule.counts_from) == (State.ACTIVE, today)
    confirm = office.get(reverse("maintenance:stop", args=[rule.pk])).content.decode()
    assert "définitif" in confirm and "Suspendre" in confirm
    office.post(reverse("maintenance:stop", args=[rule.pk]), {"version": rule.version})
    rule.refresh_from_db()
    assert rule.state == State.STOPPED
    # Arrêté : ni modification ni reprise ; la fiche reste lisible, sans bouton.
    edit = office.get(reverse("maintenance:edit", args=[rule.pk]))
    assert edit["Location"] == reverse("maintenance:detail", args=[rule.pk])
    refused = office.post(reverse("maintenance:resume", args=[rule.pk]), {"version": rule.version})
    assert services.STOPPED in _messages(refused)
    rule.refresh_from_db()
    assert rule.state == State.STOPPED
    detail = office.get(reverse("maintenance:detail", args=[rule.pk])).content.decode()
    assert "Arrêté" in detail and reverse("maintenance:edit", args=[rule.pk]) not in detail


def test_a_double_click_on_suspend_does_nothing_more(login_client, bureau, rule, today):
    office = login_client(bureau)
    for _ in range(2):
        office.post(reverse("maintenance:suspend", args=[rule.pk]), {"version": 1})
    rule.refresh_from_db()
    assert (rule.state, rule.version) == (State.SUSPENDED, 2)


def test_a_late_rule_is_edited_without_changing_its_date(login_client, bureau, rule, monkeypatch):
    """Passage pas encore fait : l'échéance du 31.08 est passée et sans demande. Corriger l'objet
    garde la série et sa date ; aucune erreur « aujourd'hui ou plus tard »."""
    from django.utils import timezone

    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: D(2027, 9, 2))
    office = login_client(bureau)
    page = office.get(reverse("maintenance:edit", args=[rule.pk]))
    assert page.context["form"].initial["next_due"] == D(2027, 8, 31)
    data = _post(
        rule.location,
        rule.requester,
        subject="Objet corrigé",
        description=rule.description,
        every="6",
        unit="month",
        next_due="2027-08-31",
        version=str(rule.version),
    )
    response = office.post(reverse("maintenance:edit", args=[rule.pk]), data)
    assert response.status_code == 302
    rule.refresh_from_db()
    assert (rule.subject, rule.first_due, rule.counts_from) == (
        "Objet corrigé",
        D(2027, 8, 31),
        D(2027, 8, 31),
    )


# « Ajouter cette adresse » (V-B2, décision 22 du plan bureau, D-431) ---------------------------


def _new_address(agency, **changes):
    """Entretien à une adresse que Fildeau ne connaît pas : les champs de « Nouvelle demande »."""
    data = {
        "nouvelle": "1",
        "requester_id": agency.pk,
        "street": "Rue des Bains",
        "number": "12",
        "postal_code": "1205",
        "city": "Genève",
        "location_kind": LocationKind.PARTIE_COMMUNE,
        "designation": "Chaufferie",
        "subject": "Contrôle de la chaudière",
        "description": "Ramonage et réglage du brûleur.",
        "every": "1",
        "unit": "year",
        "next_due": "2027-09-15",
        "ends_on": "",
        "lead_days": "30",
    }
    data.update(changes)
    return data


def test_the_search_offers_to_add_an_address_or_a_place(login_client, bureau, place, today):
    office = login_client(bureau)
    unknown = office.get(reverse("maintenance:create"), {"adresse": "Rue des Bains 12"})
    page = unknown.content.decode()
    assert "Aucun immeuble du répertoire" in page and "Ajouter cette adresse" in page
    assert "?nouvelle=1&amp;adresse=Rue%20des%20Bains%2012" in page
    known = office.get(reverse("maintenance:create"), {"adresse": place.building.street_line})
    assert f"?nouvelle=1&amp;immeuble={place.building.pk}" in known.content.decode()
    # « Ajouter un lieu dans cet immeuble » : l'immeuble choisi, sa régie proposée comme demandeur.
    inside = office.get(
        reverse("maintenance:create"), {"nouvelle": "1", "immeuble": place.building.pk}
    ).content.decode()
    assert f'name="building_id" value="{place.building.pk}"' in inside
    assert f'name="requester_id" value="{place.building.managing_agency_id}"' in inside
    assert 'name="street"' not in inside
    form = office.get(
        reverse("maintenance:create"), {"nouvelle": "1", "adresse": "Rue des Bains 12"}
    ).content.decode()
    assert 'id="picker-building"' in form and 'id="picker-location"' in form
    assert '<div hidden><div id="picker-concierge"></div></div>' in form  # rendu avec l'immeuble
    assert 'name="street" value="Rue des Bains"' in form
    assert 'name="number" value="12"' in form
    assert '<input type="hidden" name="nouvelle" value="1">' in form
    assert 'name="location" value=' not in form
    # G1 : « mois » d'abord et choisi au départ, jamais « jours ».
    assert '<option value="month" selected>mois</option>' in form
    assert form.index('value="month"') < form.index('value="day"')


@pytest.mark.parametrize(
    ("typed", "street", "number"),
    [
        ("Rue des Bains 12a", "Rue des Bains", "12a"),
        ("Rue des Bains 12 a", "Rue des Bains", "12 a"),
        ("Route 66 3", "Route 66", "3"),
        ("Rue des Bains", "Rue des Bains", ""),
        ("12", "12", ""),
        ("a" + " " * 98 + "b", "a" + " " * 98 + "b", ""),  # revue CodeQL : rien de lent
    ],
)
def test_the_typed_address_gives_the_street_and_its_number(
    login_client, bureau, typed, street, number
):
    """« Ajouter cette adresse » (D-431) : le numéro, avec ou sans sa lettre, vient de la fin."""
    form = (
        login_client(bureau)
        .get(reverse("maintenance:create"), {"nouvelle": "1", "adresse": typed})
        .content.decode()
    )
    assert f'name="street" value="{street}"' in form
    assert f'name="number" value="{number}"' in form


def test_a_rule_at_a_new_address_creates_its_building_and_place_once(
    login_client, bureau, agency, today
):
    office = login_client(bureau)
    buildings, places = Building.objects.count(), Location.objects.count()
    response = office.post(reverse("maintenance:create"), _new_address(agency))
    rule = MaintenanceRule.objects.get()
    assert response.status_code == 302
    location = rule.location
    assert (location.building.street, location.building.number) == ("Rue des Bains", "12")
    assert location.building.managing_agency == agency  # immeuble d'une régie (D-025)
    assert (location.kind, location.designation) == (LocationKind.PARTIE_COMMUNE, "Chaufferie")
    office.post(reverse("maintenance:create"), _new_address(agency, street=" rue des bains "))
    assert (Building.objects.count(), Location.objects.count()) == (buildings + 1, places + 1)
    assert MaintenanceRule.objects.filter(location=location).count() == 2


def test_a_new_place_in_a_known_building(login_client, bureau, place, agency, today):
    data = _new_address(
        agency,
        building_id=place.building.pk,
        street="",
        number="",
        postal_code="",
        city="",
        location_kind=LocationKind.LOGEMENT,
        floor="3",
        designation="App. 31",
    )
    login_client(bureau).post(reverse("maintenance:create"), data)
    location = MaintenanceRule.objects.get().location
    assert location.building == place.building and location.pk != place.pk
    assert (location.floor, location.designation) == ("3", "App. 31")


@pytest.mark.parametrize(
    ("changes", "field", "message"),
    [
        ({"street": "  "}, "street", "Indiquez la rue."),
        ({"postal_code": "12"}, "postal_code", "Le NPA compte 4 chiffres"),
        ({"city": ""}, "city", "Indiquez la localité."),
        ({"designation": ""}, "designation", "Indiquez l'emplacement de la partie commune."),
        ({"building_id": "999999"}, "building_id", "plus dans le répertoire"),
    ],
)
def test_a_new_address_is_checked_like_a_request(
    login_client, bureau, agency, today, changes, field, message
):
    buildings = Building.objects.count()
    response = login_client(bureau).post(
        reverse("maintenance:create"), _new_address(agency, **changes)
    )
    assert response.status_code == 200
    assert message in response.context["form"].errors[field][0]
    assert 'id="picker-building"' in response.content.decode()  # la saisie reste à l'écran
    assert Building.objects.count() == buildings and not MaintenanceRule.objects.exists()


def test_a_rule_moves_to_a_new_address(login_client, bureau, rule, today):
    office = login_client(bureau)
    url = reverse("maintenance:edit", args=[rule.pk])
    page = office.get(url, {"changer": "1", "adresse": "Rue des Bains 12"}).content.decode()
    assert "?changer=1&amp;nouvelle=1&amp;adresse=Rue%20des%20Bains%2012" in page
    form = office.get(url, {"changer": "1", "nouvelle": "1"}).content.decode()
    assert 'id="picker-building"' in form and 'value="Détartrage du chauffe-eau"' in form
    data = _new_address(
        rule.requester,
        subject=rule.subject,
        description=rule.description,
        every=str(rule.every),
        unit=rule.unit,
        next_due="2027-08-31",
        version=str(rule.version),
    )
    office.post(url, data)
    rule.refresh_from_db()
    assert (rule.location.building.street, rule.location.designation) == (
        "Rue des Bains",
        "Chaufferie",
    )


def test_the_rule_sheet_reads_once_and_marks_the_final_gesture(login_client, bureau, rule):
    """F10 : le rythme une fois, « Demandeur » en lien, une deuxième carte titrée,
    « Arrêter définitivement » en contour rouge, une icône de calendrier."""
    office = login_client(bureau)
    page = pages.as_read(office.get(reverse("maintenance:detail", args=[rule.pk])).content.decode())
    requester = reverse("directory:requester", args=[rule.requester.pk])
    assert f'<a href="{requester}">{rule.requester.name}</a>' in page
    assert '<h2 id="entretien-details" class="card-title">Entretien</h2>' in page
    assert 'class="button danger-outline"' in page and ">Arrêter définitivement</a>" in page
    assert 'class="page-title i-calendar rule-heading"' in page
    # V-F10 : le même calendrier sur la saisie, la modification et l'arrêt, jamais « recharger ».
    for url in (
        reverse("maintenance:create"),
        reverse("maintenance:edit", args=[rule.pk]),
        reverse("maintenance:stop", args=[rule.pk]),
    ):
        form = office.get(url).content.decode()
        assert 'class="page-title i-calendar"' in form and "i-refresh" not in form, url
    status = page[page.index('<p class="detail-status">') :]
    assert "<dt>Rythme</dt>" in page and "· enregistré le" in status.split("</p>")[0]
