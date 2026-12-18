"""Objet et titre d'une intervention (F1, D-190, FR-001 à FR-003, R6).

Une seule règle de titre (``text.headline``) : l'objet, sinon la première phrase de la
description coupée à 80 caractères ; le tableau de bord coupe le titre plus court.
"""

from datetime import date

import pytest

from apps.interventions import planning
from apps.interventions.models import Intervention, Priority
from apps.interventions.text import TITLE_CHARS, headline, squeeze
from tests import factories

pytestmark = pytest.mark.django_db

LONG = (
    "Remplacement du chauffe-eau électrique de 100 litres dans la buanderie, au sous-sol. "
    "Clés chez le concierge."
)


def test_headline_cuts_the_first_sentence_at_80_characters_on_a_whole_word():
    title = headline(LONG)
    assert title == "Remplacement du chauffe-eau électrique de 100 litres dans la buanderie, au…"
    assert len(title) <= TITLE_CHARS + 1
    assert headline("Fuite d'eau. Le locataire a coupé l'eau.") == "Fuite d'eau"


def test_squeeze_reduces_spaces_and_empties_blank_values():
    assert squeeze("  Fuite   sous\névier ") == "Fuite sous évier"
    assert squeeze("   ") == ""
    assert squeeze(None) == ""


def test_title_is_the_subject_when_given(bureau):
    item = factories.intervention(bureau, description=LONG)
    Intervention.objects.filter(pk=item.pk).update(subject="Chauffe-eau à remplacer")
    item.refresh_from_db()
    assert item.title == "Chauffe-eau à remplacer"


def test_title_without_subject_is_the_start_of_the_description(bureau):
    item = factories.intervention(bureau, description=LONG)
    item.refresh_from_db()
    assert item.subject == ""
    assert item.title == headline(LONG)


def test_dashboard_label_is_the_title_cut_short(bureau):
    item = factories.intervention(bureau, description=LONG, priority=Priority.URGENT)
    Intervention.objects.filter(pk=item.pk).update(subject="Chauffe-eau à remplacer d'urgence")
    lines = planning.urgent_open(Intervention.objects.all())
    assert lines[0].label == "Chauffe-eau à remplacer…"


# Saisie et modification de l'objet (FR-001, FR-003, FR-029) ----------------------------------


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _create(client, **changes):
    from tests.interventions.test_create import PHONE_CALL

    return client.post("/interventions/nouvelle/", {**PHONE_CALL, **changes})


def test_a_new_request_keeps_its_subject_with_spaces_reduced(office):
    response = _create(office, subject="  Fuite   sous l'évier  ")
    assert response.status_code == 302
    item = Intervention.objects.get()
    assert (item.subject, item.title) == ("Fuite sous l'évier", "Fuite sous l'évier")


def test_a_subject_of_spaces_is_empty(office):
    _create(office, subject="   ")
    item = Intervention.objects.get()
    assert item.subject == "" and item.title == "Fuite sous l'évier de la cuisine"


def test_a_subject_over_80_characters_is_refused(office):
    response = _create(office, subject="x" * 81)
    assert response.status_code == 200
    assert "L&#x27;objet fait 80 caractères au plus." in response.content.decode()
    assert not Intervention.objects.exists()
    assert _create(office, subject="y" * 80).status_code == 302


def test_the_subject_is_changed_at_any_status_and_journalised(office, bureau):
    from apps.core.models import AuditEntry
    from tests.interventions.test_edit import _form

    item = factories.intervention(bureau)
    factories.force_status(item, "facturee")
    item.refresh_from_db()
    url = f"/interventions/{item.number}/modifier/"
    assert office.post(url, _form(item, subject="Chauffe-eau")).status_code == 302
    item.refresh_from_db()
    assert item.subject == "Chauffe-eau"
    entry = AuditEntry.objects.get(action="intervention.update")
    assert (entry.field, entry.old_value, entry.new_value) == ("subject", "", "Chauffe-eau")
    journal = office.get(f"/interventions/{item.number}/journal/").content.decode()
    assert "Objet" in journal
    page = office.get(url).content.decode()
    assert 'name="subject" value="Chauffe-eau"' in page


def test_the_technician_cannot_change_the_subject(login_client, technicien, bureau):
    item = factories.planned(bureau, [technicien], date(2026, 12, 14))
    client = login_client(technicien)
    response = client.post(f"/interventions/{item.number}/modifier/", {"subject": "Changé"})
    assert response.status_code == 403
    item.refresh_from_db()
    assert item.subject == ""


def test_tracking_and_exports_show_the_title(office, bureau):
    from apps.interventions import tracking

    item = factories.intervention(bureau)
    Intervention.objects.filter(pk=item.pk).update(subject="=Formule piégée")
    item = tracking.filter_interventions(Intervention.objects.all(), {}).get()
    cells = tracking.row(item)
    assert tracking.COLUMNS[2] == "Objet" and cells[2] == "=Formule piégée"
    csv = office.get("/exports/liste.csv?etat=toutes").content.decode("utf-8-sig")
    assert '"Objet"' in csv.splitlines()[0]
    assert "'=Formule piégée" in csv  # neutralisée (D-050)
