"""Intervention déjà faite, importée d'un tableur (lot L7, T057 ; D-476, D-478, D-045).

``create_closed_intervention`` est la seule création d'une intervention close : « Terminée » sans
numéro de facture, « Facturée » avec ; numéro de l'année du jour d'intervention ; demande datée
de ce jour ; rendez-vous d'un jour sans intervenant ; une entrée de journal « Importée » et
aucune notification. Données fictives.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory.models import Person
from apps.interventions import billing, services, text
from apps.interventions.appointments import AppointmentSlot
from apps.interventions.models import Intervention, InterventionCounter, Status
from apps.interventions.services import create_closed_intervention
from apps.notifications.models import Notification
from tests import factories

DAY = date(2025, 3, 4)
WORK = "Remplacement du mitigeur de la cuisine. Joint du siphon refait."


def _closed(actor, **extra):
    given = {
        "requester": factories.requester(),
        "location": factories.location(),
        "description": WORK,
        "day": DAY,
    }
    return create_closed_intervention(actor=actor, **{**given, **extra})


@pytest.mark.django_db
def test_without_an_invoice_number_it_is_completed(direction):
    made = _closed(direction, description=f"  {WORK}\n")
    assert (made.status, made.invoice_ref) == (Status.TERMINEE, "")
    # D-478 : le travail va dans la description, l'objet reste vide (titre : début du travail).
    assert (made.subject, made.description) == ("", WORK)
    assert made.created_by == direction


@pytest.mark.django_db
def test_with_an_invoice_number_it_is_invoiced(bureau):
    made = _closed(bureau, invoice_ref="  F-2025   014 ")
    assert (made.status, made.invoice_ref) == (Status.FACTUREE, "F-2025 014")


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["=1+1", "+41", "-5", "@total", "x" * 41])
def test_the_invoice_number_follows_the_rule_of_the_office(direction, reference):
    with pytest.raises(ValidationError):
        _closed(direction, invoice_ref=reference)
    # Refusée avant tout : ni intervention ni numéro pris.
    assert not Intervention.objects.exists()
    assert not InterventionCounter.objects.exists()


@pytest.mark.django_db
def test_a_creation_that_fails_leaves_nothing_behind(direction, monkeypatch):
    """Tout ou rien : ni occupant au répertoire, ni numéro pris, ni intervention."""

    def broken(*args, **values):
        raise RuntimeError("panne")

    monkeypatch.setattr(services, "record", broken)
    with pytest.raises(RuntimeError):
        _closed(direction, occupant="Mme Occupante Fictive")
    assert not Person.objects.filter(name="Mme Occupante Fictive").exists()
    assert not Intervention.objects.exists() and not InterventionCounter.objects.exists()


def test_one_rule_for_the_invoice_number_with_its_messages():
    """La règle de la saisie (D-045) vit dans text.py ; la facturation la reprend telle quelle."""
    assert billing.clean_reference is text.clean_reference
    for written, message in (
        ("=1+1", text.REFERENCE_FORMAT),
        ("x" * 41, "La référence fait 40 caractères au plus."),
        ("   ", "Indiquez la référence de la facture bexio."),
    ):
        with pytest.raises(ValidationError) as refused:
            text.clean_reference(written)
        assert refused.value.messages == [message]


@pytest.mark.django_db
def test_the_number_is_of_the_year_of_the_day_and_the_request_of_that_day(direction):
    InterventionCounter.objects.create(year=2025, last_number=41)
    made = _closed(direction)
    assert made.number == "2025-0042"
    # Demande au début du jour d'intervention, heure suisse (« Depuis », « Sans bon reçu »).
    assert made.created_at == datetime.combine(DAY, time.min, tzinfo=ZoneInfo("Europe/Zurich"))
    assert InterventionCounter.objects.get(year=2025).last_number == 42


@pytest.mark.django_db
def test_a_one_day_appointment_without_any_worker(direction):
    made = _closed(direction)
    assert (made.appointment_start_date, made.appointment_end_date) == (DAY, DAY)
    assert made.appointment_slot == AppointmentSlot.JOURNEE
    assert (made.start_time, made.end_time) == (None, None)
    assert not made.assignments.exists()


@pytest.mark.django_db
def test_one_journal_entry_imported_and_no_notification(direction, login_client):
    made = _closed(direction, invoice_ref="F-1")
    entries = AuditEntry.objects.filter(object_type="intervention", object_id=str(made.pk))
    # Ni « Demande créée » ni changement de statut : une seule entrée, à l'instant de l'import.
    entry = entries.get()
    assert (entry.action, entry.actor, entry.new_value) == (
        "intervention.import",
        direction,
        made.number,
    )
    assert entry.at > made.created_at
    assert not Notification.objects.exists()
    page = login_client(direction).get(reverse("interventions:journal", args=[made.number]))
    assert "Importée" in page.content.decode()


@pytest.mark.django_db
def test_the_sheet_says_the_day_of_the_import(direction, login_client):
    """R56-14, D-823 : « Reçue le … à 00:00 » serait une heure que personne n'a notée."""
    made = _closed(direction, occupant="Mme Exemple")
    client = login_client(direction)
    page = client.get(reverse("interventions:detail", args=[made.number])).content.decode()
    today = f"{timezone.localdate():%d.%m.%Y}"
    assert f"Reprise d'Excel le {today}</p>" in page
    assert "Reçue le" not in page and "Mme Exemple" in page
    # Une demande ordinaire, même datée de minuit, garde sa phrase.
    usual = factories.intervention(direction)
    Intervention.objects.filter(pk=usual.pk).update(created_at=made.created_at)
    page = client.get(reverse("interventions:detail", args=[usual.number])).content.decode()
    assert "Reçue le 04.03.2025 à 00:00" in page and "Reprise d'Excel" not in page


@pytest.mark.django_db
def test_a_worker_never_opens_an_imported_sheet(direction, technicien, login_client):
    """Sans intervenant, et facturée : ni la fiche, ni l'occupant, ni la facture (D-823)."""
    made = _closed(direction, invoice_ref="F-1", occupant="Mme Exemple")
    for name in ("interventions:detail", "field:detail"):
        answer = login_client(technicien).get(reverse(name, args=[made.number]))
        assert answer.status_code in (403, 404)
        assert "Mme Exemple" not in answer.content.decode()


@pytest.mark.django_db
def test_only_an_office_account_creates_it(technicien):
    with pytest.raises(PermissionDenied):
        _closed(technicien)
    assert not Intervention.objects.exists()
