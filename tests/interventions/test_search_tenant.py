"""Le logement d'une locataire (recette du 22.12.2026, R22-4, D-794).

Son nom trouve les travaux dont elle est le contact, et ceux de son logement pendant qu'elle y
habitait : pas ceux de l'occupant d'avant, dont on dirait à tort « nous sommes déjà venus chez
elle ». Noms et adresses inventés.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions.models import Intervention
from tests import factories

from .searches import done, group, lives, tracking

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


ENTRY = date(2025, 3, 5)


@pytest.fixture
def home():
    """M. Basile Ancien y a habité dix ans ; Agathe Truelle y est entrée le 05.03.2025."""
    home = factories.location(factories.building(street="Rue des Tests", number="4"))
    home.former = factories.person("Basile Ancien", phone="078 000 12 34")
    home.tenant = factories.person("Agathe Truelle", phone="079 000 56 78")
    lives(home.former, home, date(2015, 1, 1), ENTRY)
    lives(home.tenant, home, ENTRY)
    return home


def test_a_tenant_finds_the_works_of_her_time_only(office, bureau, home):
    old = done(bureau, home, date(2020, 8, 10)).number
    eve = done(bureau, home, ENTRY - timedelta(days=1)).number
    first = done(bureau, home, ENTRY).number
    recent = done(bureau, home, date(2026, 6, 1)).number
    for typed in ("Truelle", "079 000 56 78", "Truelle rue des Tests"):
        assert group(bureau, typed) == [recent, first] == tracking(office, typed), typed
    # Le locataire d'avant garde les siens, et pas ceux d'après son départ.
    for typed in ("Basile", "078 000 12 34", "Ancien Tests 4"):
        assert group(bureau, typed) == [eve, old] == tracking(office, typed), typed


def test_the_contact_is_always_found(bureau, home):
    """Contact d'un travail ailleurs, ou d'avant son arrivée : c'est elle qui a appelé."""
    before = done(bureau, home, date(2020, 8, 10), onsite_contact=home.tenant).number
    elsewhere = done(bureau, factories.location(), ENTRY, onsite_contact=home.tenant).number
    assert group(bureau, "Truelle") == [elsewhere, before]


def test_the_visit_counts_not_the_day_it_was_asked(bureau, technicien, home):
    """Demandé avant son entrée, fait après : c'était chez elle."""
    job = factories.planned(bureau, [technicien], ENTRY + timedelta(days=5), location_=home)
    Intervention.objects.filter(pk=job.pk).update(
        created_at=datetime(2025, 3, 1, 9, tzinfo=UTC), status="terminee"
    )
    assert group(bureau, "Truelle") == [job.number]
    assert group(bureau, "Basile") == []


def test_the_day_is_the_swiss_one(bureau, home):
    job = done(bureau, home, ENTRY)
    # 23 h 30 en temps universel, la veille : déjà le 05.03 en Suisse.
    midnight = datetime(2025, 3, 4, 23, 30, tzinfo=UTC)
    Intervention.objects.filter(pk=job.pk).update(created_at=midnight)
    assert group(bureau, "Truelle") == [job.number] and group(bureau, "Basile") == []


def test_what_is_still_to_do_belongs_to_who_lives_there_now(bureau, home, monkeypatch):
    """Reçue du temps de M. Ancien, pas encore planifiée : les deux noms la trouvent."""
    now = datetime(2026, 12, 22, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    job = factories.intervention(bureau, location_=home)
    Intervention.objects.filter(pk=job.pk).update(created_at=datetime(2025, 3, 1, 9, tzinfo=UTC))
    assert group(bureau, "Truelle") == [job.number] == group(bureau, "Basile")
    # Annulée, elle ne se fera pas chez elle.
    factories.force_status(job, "annulee")
    assert group(bureau, "Truelle") == [] and group(bureau, "Basile") == [job.number]


def test_see_all_of_a_person_says_the_same(office, bureau, home):
    """« Voir toutes » de sa fiche (R09-6) : ni les travaux de l'occupant d'avant."""
    done(bureau, home, date(2020, 8, 10))
    recent = done(bureau, home, date(2026, 6, 1)).number
    assert tracking(office, "", personne=home.tenant.pk) == [recent]
    url = reverse("directory:person", args=[home.tenant.pk])
    assert "Interventions (1)" in office.get(url).content.decode()
