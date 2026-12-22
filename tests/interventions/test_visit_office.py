"""Passages et signatures côté bureau (F1, US5, FR-016 à FR-018, FR-025 ; revue T10).

La fiche montre chaque passage dans l'ordre, avec sa preuve, sa marque et le récapitulatif
signé ; l'image vient d'une adresse du bureau seul, sans cache ; les requêtes de la fiche ne
croissent pas avec le nombre de passages.
"""

import json
import re
import uuid
from datetime import time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.interventions import billing, corrections, fieldwork
from apps.interventions.models import ContinueReason, Status, Visit, VisitProof
from tests import factories, field_ends, pages

pytestmark = pytest.mark.django_db

LINE = json.dumps([[[x, 200] for x in range(100, 400, 20)]])
NAME = "Camille Exemple"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def planned(bureau, technicien, today):
    return factories.planned(bureau, [technicien], today)


def _hours(intervention, actor, day, start=8, end=10):
    return fieldwork.record_hours(
        intervention,
        actor=actor,
        token=uuid.uuid4(),
        day=day,
        workers=[actor],
        start_time=time(start),
        end_time=time(end),
    ).added[0]


def _material(intervention, actor, label="Joint fibre"):
    return fieldwork.add_material(
        intervention, actor=actor, token=uuid.uuid4(), quantity="2", unit="pce", label=label
    ).added[0]


def _signed_continue(intervention, actor, reason="Robinet à commander"):
    return field_ends.to_continue(
        intervention,
        actor=actor,
        token=uuid.uuid4(),
        kind=ContinueReason.AUTRE,
        reason=reason,
        proof=VisitProof.SIGNATURE,
        signer_name=NAME,
        strokes=LINE,
    )


def _replan(intervention, bureau, technicien, day):
    intervention.refresh_from_db()
    return factories.planned(bureau, [technicien], day, intervention_=intervention)


def _fiche(client, intervention) -> str:
    return client.get(reverse("interventions:detail", args=[intervention.number])).content.decode()


def _section(page) -> str:
    found = re.search(r'<section[^>]*aria-labelledby="passages"[^>]*>.*?</section>', page, re.S)
    return found.group(0) if found else ""


def test_the_fiche_lists_each_visit_in_order_with_its_proof(
    office, planned, bureau, technicien, today
):
    _hours(planned, technicien, today)
    _signed_continue(planned, technicien)
    _replan(planned, bureau, technicien, today + timedelta(days=1))
    field_ends.finish(
        planned, actor=technicien, token=uuid.uuid4(), remark="Avis laissé dans la boîte"
    )
    first, second = Visit.objects.order_by("recorded_at", "pk")

    section = _section(pages.as_read(_fiche(office, planned)))

    assert section.index("À poursuivre ·") < section.index("Intervention terminée ·")
    assert f"enregistré par {technicien.display_name}" in section
    assert "Motif de « À poursuivre » : Robinet à commander" in section
    signature = reverse("interventions:visit_signature", args=[planned.number, first.pk])
    assert f'<img src="{signature}" alt="Signature de {NAME}"' in section
    assert f"Signé par {NAME}" in section
    assert "Client absent : Avis laissé dans la boîte" in section
    assert str(second.pk) not in re.findall(r"/passages/(\d+)/signature/", section)
    # Le récapitulatif signé, relu par ``Summary`` : les heures du premier passage seulement.
    assert section.count("Récapitulatif montré au client") == 2
    assert "08:00–10:00 (2 h)" in section
    assert "Corrigé par le bureau" not in section


def test_without_visits_there_is_no_section(office, planned):
    page = _fiche(office, planned)
    assert "Passages et signatures" not in page
    assert "Ajouté après le dernier passage" not in page


def test_an_office_correction_marks_the_visit_and_keeps_the_signed_summary(
    office, planned, bureau, technicien, today
):
    entry = _hours(planned, technicien, today)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=planned.version,
        day=today,
        start_time=time(8),
        end_time=time(11),
    )
    marked_at = timezone.localtime(planned.time_entries.get(pk=entry.pk).removed_at).strftime(
        "%d.%m.%Y à %H:%M"
    )

    section = _section(_fiche(office, planned))

    assert (
        f"Corrigé par le bureau après la signature, le {marked_at} par {bureau.display_name}."
        in section
    )
    assert "08:00–10:00 (2 h)" in section  # le récapitulatif signé ne change pas
    assert "08:00–11:00" not in section
    # Ce que le client a lu et signé : « Travaux effectués », comme le rapport (D-404).
    assert "<dt>Travaux effectués</dt>" in section and "<dt>Compte rendu</dt>" not in section


def _report_section(page) -> str:
    found = re.search(r'<section aria-labelledby="compte-rendu">.*?</section>', page, re.S)
    return found.group(0) if found else ""


def test_a_report_correction_marks_the_report_not_the_visit(
    office, planned, bureau, technicien, today
):
    """Le passage garde sa copie signée ; le compte rendu changé porte « Modifié après le
    dernier passage » (FR-016, revue de sécurité F1), jamais la marque des lignes."""
    _hours(planned, technicien, today)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    assert "Modifié après le dernier passage" not in _fiche(office, planned)
    corrections.save_report(planned, actor=bureau, version=planned.version, text="Vu au bureau.")
    page = _fiche(office, planned)
    assert "Corrigé par le bureau" not in _section(page)
    assert "Modifié après le dernier passage" in _report_section(page)


def test_lines_added_after_the_last_visit_are_marked(office, planned, bureau, technicien, today):
    _hours(planned, technicien, today)
    _material(planned, technicien, label="Joint couvert")
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    corrections.add_material(
        planned, actor=bureau, version=planned.version, quantity="1", unit="pce", label="Vanne"
    )
    page = _fiche(office, planned)
    assert page.count("Ajouté après le dernier passage") == 1
    assert re.search(r"Vanne.*?Ajouté après le dernier passage", page, re.S)
    assert not re.search(r"Joint couvert[^<]*<span class=\"hint\">[^<]*</span> <span", page)


def test_the_office_finishing_creates_no_visit(office, planned, bureau, technicien, today):
    _hours(planned, technicien, today)
    planned.refresh_from_db()
    billing.apply(planned, billing.COMPLETE, actor=bureau, version=planned.version)
    planned.refresh_from_db()
    assert planned.status == Status.TERMINEE
    assert not Visit.objects.exists()
    assert "Passages et signatures" not in _fiche(office, planned)


def test_the_fiche_queries_do_not_grow_with_the_visits(office, planned, bureau, technicien, today):
    _hours(planned, technicien, today)
    _signed_continue(planned, technicien)
    with CaptureQueriesContext(connection) as one:
        _fiche(office, planned)
    for days, start in ((1, 13), (2, 15)):
        _replan(planned, bureau, technicien, today + timedelta(days=days))
        _hours(planned, technicien, today, start=start, end=start + 1)  # jamais un jour à venir
        _signed_continue(planned, technicien)
    planned.refresh_from_db()
    corrections.remove_hours(
        planned, planned.time_entries.first().pk, actor=bureau, version=planned.version
    )
    assert Visit.objects.count() == 3
    with CaptureQueriesContext(connection) as three:
        page = _fiche(office, planned)
    assert len(_section(page).split('class="visit-item"')) == 4
    assert len(three) == len(one)


# Image de la signature (FR-017) ---------------------------------------------------------------


def _signature_url(intervention, visit):
    return reverse("interventions:visit_signature", args=[intervention.number, visit.pk])


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_office_gets_the_signature_without_cache(
    request, login_client, planned, technicien, role
):
    _signed_continue(planned, technicien)
    visit = Visit.objects.get()
    client = login_client(request.getfixturevalue(role))

    response = client.get(_signature_url(planned, visit))

    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert response.content == bytes(visit.signature.image)


def test_the_technician_never_gets_the_signature(login_client, planned, technicien):
    _signed_continue(planned, technicien)
    visit = Visit.objects.get()
    response = login_client(technicien).get(_signature_url(planned, visit))
    assert response.status_code == 403
    assert b"PNG" not in response.content


def test_a_signature_is_found_only_in_its_intervention(office, planned, bureau, technicien, today):
    _signed_continue(planned, technicien)
    visit = Visit.objects.get()
    other = factories.planned(bureau, [technicien], today)
    field_ends.finish(other, actor=technicien, token=uuid.uuid4())  # « Client absent »
    absent = Visit.objects.get(intervention=other)

    assert office.get(_signature_url(other, visit)).status_code == 404
    assert office.get(_signature_url(other, absent)).status_code == 404
    missing = reverse("interventions:visit_signature", args=[planned.number, 999999])
    assert office.get(missing).status_code == 404
    assert office.post(_signature_url(planned, visit)).status_code == 405
