"""Itinéraire et contact sur place d'un chantier (lot L5, rang 12, D-487 ; spec 011, US9).

L'adresse du chantier mène à l'itinéraire par le lien des interventions (``route_url`` : Google
Maps partout, iPhone et iPad compris, D-480). Le bureau note, s'il le veut, un contact sur
place (nom, téléphone) ; toute l'équipe du chantier le lit et l'appelle d'un toucher
(« Appeler »). Données fictives seulement.
"""

import html
from datetime import UTC, datetime
from urllib.parse import urlencode

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import services
from apps.worksites.models import Worksite
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

NAME = "Camille Exemple"
PHONE = "022 000 00 00"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile"
DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    moment = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)


def _data(requester, building, **values):
    return {
        "name": "Immeuble des Essais – colonnes",
        "requester_id": requester.pk,
        "building_id": building.pk,
        **values,
    }


def _detail(client, site, agent=DESKTOP):
    url = reverse("worksites:detail", args=[site.number])
    return client.get(url, headers={"user-agent": agent})


def _escaped(url: str) -> str:
    return url.replace("&", "&amp;")


# Saisie par le bureau ------------------------------------------------------------------------


def test_the_office_notes_a_contact_on_site(office):
    requester, building = factories.requester(), factories.building()
    data = _data(requester, building, contact_name=f"  {NAME} ", contact_phone="022  000 00 00")
    response = office.post(reverse("worksites:create"), data)
    assert response.status_code == 302
    site = Worksite.objects.get()
    assert (site.contact_name, site.contact_phone) == (NAME, PHONE)


def test_the_contact_is_optional(office):
    requester, building = factories.requester(), factories.building()
    assert office.post(reverse("worksites:create"), _data(requester, building)).status_code == 302
    site = Worksite.objects.get()
    assert (site.contact_name, site.contact_phone) == ("", "")
    page = html.unescape(office.get(reverse("worksites:create")).content.decode())
    assert "Contact sur place" in page and 'name="contact_phone"' in page
    # L'aide dit qui le lit, et ne propose pas un locataire : un sous-traitant ne voit jamais un
    # occupant (spec 018, FR-021 ; D-563).
    assert "Concierge ou responsable sur place. Visible par l'équipe du chantier" in page
    assert "sous-traitants compris : ni prix ni nom de régie." in page
    assert "locataire" not in page


@pytest.mark.parametrize("phone", ["appelez-moi", "022 000 00 00 ou 079", "<script>"])
def test_a_phone_with_letters_is_refused(office, phone):
    requester, building = factories.requester(), factories.building()
    data = _data(requester, building, contact_name=NAME, contact_phone=phone)
    response = office.post(reverse("worksites:create"), data)
    assert response.status_code == 200
    assert "Chiffres, espaces et « + ( ) - . » seulement." in response.content.decode()
    assert not Worksite.objects.exists()


def test_the_office_changes_the_contact_and_it_is_journaled(office, bureau):
    site = make.worksite(bureau, contact_name=NAME, contact_phone=PHONE)
    url = reverse("worksites:edit", args=[site.number])
    page = office.get(url).content.decode()
    assert f'value="{NAME}"' in page and f'value="{PHONE}"' in page
    data = _data(site.requester, site.building, contact_name="Noé Rivière", contact_phone="")
    data.update(quote_reference=site.quote_reference, quote_amount=str(site.quote_amount))
    assert office.post(url, data).status_code == 302
    site.refresh_from_db()
    assert (site.contact_name, site.contact_phone) == ("Noé Rivière", "")
    entries = AuditEntry.objects.filter(action="worksite.update", object_id=site.pk)
    assert {(entry.field, entry.old_value, entry.new_value) for entry in entries} >= {
        ("contact_name", NAME, "Noé Rivière"),
        ("contact_phone", PHONE, ""),
    }


def test_a_page_opened_before_the_update_keeps_the_contact(office, bureau):
    """Une fiche ouverte avant la mise en ligne n'a pas ces champs : son envoi ne les efface
    pas (D-071)."""
    site = make.worksite(bureau, contact_name=NAME, contact_phone=PHONE)
    data = _data(site.requester, site.building, name="Renommée")
    data.update(quote_reference=site.quote_reference, quote_amount=str(site.quote_amount))
    assert office.post(reverse("worksites:edit", args=[site.number]), data).status_code == 302
    site.refresh_from_db()
    assert (site.name, site.contact_name, site.contact_phone) == ("Renommée", NAME, PHONE)


def test_the_field_never_writes_the_contact(field, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    data = _data(site.requester, site.building, contact_name="Intrus", contact_phone="000")
    assert field.post(reverse("worksites:edit", args=[site.number]), data).status_code == 403
    site.refresh_from_db()
    assert (site.contact_name, site.contact_phone) == ("", "")


# Lecture par l'équipe ------------------------------------------------------------------------


def test_the_team_reads_the_contact_and_calls_it(field, bureau, technicien):
    site = make.worksite(bureau, team=[technicien], contact_name=NAME, contact_phone=PHONE)
    page = _detail(field, site).content.decode()
    assert NAME in page and PHONE in page
    assert 'href="tel:0220000000"' in page and "Appeler" in page


def test_a_subcontractor_of_a_step_reads_it_too(login_client, bureau):
    site = make.worksite(bureau, contact_name=NAME, contact_phone=PHONE)
    person = factories.subcontractor(factories.company(bureau))
    make.step(site, bureau, team=[person])
    page = _detail(login_client(person), site).content.decode()
    assert NAME in page and 'href="tel:0220000000"' in page
    assert make.CLIENT not in page


def test_without_a_phone_there_is_no_call_button(field, bureau, technicien):
    site = make.worksite(bureau, team=[technicien], contact_name=NAME)
    page = _detail(field, site).content.decode()
    assert NAME in page and 'href="tel:' not in page


def test_without_a_contact_nothing_is_shown(field, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    page = _detail(field, site).content.decode()
    assert "Contact sur place" not in page and 'href="tel:' not in page


def test_a_worker_outside_the_team_reads_nothing(login_client, bureau, technicien_b):
    site = make.worksite(bureau, contact_name=NAME, contact_phone=PHONE)
    response = _detail(login_client(technicien_b), site)
    assert response.status_code == 404
    assert NAME not in response.content.decode()


# Itinéraire ----------------------------------------------------------------------------------


def test_the_address_leads_to_the_route(field, office, bureau, technicien):
    site = make.worksite(bureau, team=[technicien])
    address = str(site.building)
    google = "https://www.google.com/maps/dir/?" + urlencode({"api": "1", "destination": address})
    for client in (field, office):
        page = _detail(client, site).content.decode()
        assert _escaped(google) in page and "Itinéraire" in page
        # Google Maps aussi sur iPhone (D-480, rang 22 des demandes manquantes).
        on_iphone = _detail(client, site, IPHONE).content.decode()
        assert _escaped(google) in on_iphone and "maps.apple.com" not in on_iphone


def test_the_route_of_an_intervention_is_unchanged(bureau, technicien):
    """Le même lien sert l'intervention, par son lieu (D-035, D-480)."""
    from apps.interventions.views_field import route_url

    mine = factories.planned(bureau, [technicien], make.today())
    address = str(mine.location.building)
    assert route_url(mine) == "https://www.google.com/maps/dir/?" + urlencode(
        {"api": "1", "destination": address}
    )


def test_the_service_refuses_a_contact_too_long(bureau):
    site = make.worksite(bureau)
    with pytest.raises(ValidationError):
        services.update_worksite(site, actor=bureau, contact_name="x" * 121)
