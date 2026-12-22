"""Écran « Rapport d'intervention » (F1, US1, D-194, R11, R12 ; contracts/routes.md).

La seule fin sur le terrain : l'adresse de la V1 y renvoie sans rien enregistrer ; un envoi
refusé revient avec les saisies et les traits ; un récapitulatif changé efface la signature et
porte la nouvelle empreinte ; le technicien ne voit jamais l'image ni de prix.
"""

import json
import re
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.interventions import fieldwork, visits
from apps.interventions.models import (
    Intervention,
    Status,
    TimeEntry,
    Visit,
    VisitProof,
    VisitSignature,
)
from tests import factories, field_ends, pages

pytestmark = pytest.mark.django_db

LINE = json.dumps([[[x, 200] for x in range(100, 400, 20)]])
NAME = "Camille Exemple"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def planned(bureau, technicien, technicien_b, today):
    return factories.planned(
        bureau,
        [technicien, technicien_b],
        today,
        onsite_contact=factories.person(name="Dominique Contact", phone="000 333 33 33"),
        onsite_contact_role="occupant",
        work_order_ref="BON-7788",
    )


def _url(name, intervention, *args):
    return reverse(f"field:{name}", args=[intervention.number, *args])


def _hours(intervention, actor, today):
    return fieldwork.record_hours(
        intervention,
        actor=actor,
        token=uuid.uuid4(),
        day=today,
        workers=[actor],
        duration_minutes=90,
    ).added[0]


def _signed(intervention, **data):
    return {
        "token": str(uuid.uuid4()),
        "shown": field_ends.shown(intervention),
        "outcome": "terminee",
        "proof": "signature",
        "signer_name": NAME,
        "strokes": LINE,
        **data,
    }


def _hidden(page, name):
    return re.search(rf'<input type="hidden" name="{name}"(?: value="([^"]*)")?', page).group(1)


def _status(intervention):
    intervention.refresh_from_db()
    return intervention.status


# Page ---------------------------------------------------------------------------------------


def test_the_page_shows_the_summary_the_choices_and_one_button(field, planned, technicien, today):
    _hours(planned, technicien, today)
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity="2", unit="pce", label="Joint"
    )
    response = field.get(_url("visit", planned))
    page = response.content.decode()
    assert response.status_code == 200
    assert '<h1 class="i-report">Rapport d\'intervention</h1>' in page
    assert f"{technicien.display_name} · " in page and "1 h 30" in page
    assert "Joint × 2" in page
    assert _hidden(page, "shown") == response.context["summary"].fingerprint()
    for value in ("terminee", "a_poursuivre"):
        assert f'name="outcome" value="{value}"' in page
    for value in VisitProof.values:
        assert f'name="proof" value="{value}"' in page
    assert re.search(r'<div class="signature-pad[^"]*" data-signature hidden>', page)
    assert 'aria-label="Zone de signature du client"' in page
    assert "core/signature.js" in page
    assert re.search(r"<noscript><p[^>]*>La signature au doigt demande JavaScript", page)
    form = re.search(r'<form[^>]*class="visit-form".*?</form>', page, re.S).group(0)
    assert form.count('type="submit"') == 1
    assert "Terminer et envoyer le rapport" in form
    assert 'enctype="multipart/form-data"' in page


def _inside(page: str, opening: str, mark: str) -> bool:
    """``mark`` vient avant la fin de la division ouverte par ``opening``."""
    head = page[page.index(opening) : page.index(mark)]
    return head.count("<div") > head.count("</div>")


def test_tablet_columns_keep_the_order_of_the_mockup(field, planned):
    """TAB-G15 (D-400) : le récapitulatif et ce qui lui manque dans une colonne ; l'issue, la
    signature et le bouton dans l'autre, visibles ensemble. Dans la page, l'ordre de s1-09."""
    page = field.get(_url("visit", planned)).content.decode()
    summary = '<div class="visit-summary">'
    inside = ('class="recap-card"', 'id="heures"', 'id="travaux"', 'id="photos-passage"')
    for mark in (*inside, 'id="materiel"', "Aucune heure n&#x27;est saisie."):
        assert _inside(page, summary, mark), mark
    assert not _inside(page, summary, 'class="visit-form"')
    marks = [
        summary,
        'class="recap-card"',
        'id="materiel"',
        'class="visit-form"',
        'name="outcome"',
        'name="proof"',
        "Terminer et envoyer le rapport",
    ]
    places = [page.index(mark) for mark in marks]
    assert places == sorted(places)


def test_the_page_shows_no_price_billing_or_contact(field, planned):
    page = field.get(_url("visit", planned)).content.decode()
    hidden = ("BON-7788", "Dominique", "000 333", "CHF", "Prix", "factur", "Régie")
    pages.assert_absent(page, hidden)


def _recap(page) -> str:
    found = re.search(r'<section class="recap-card".*?</section>', page, re.S)
    return found.group(0) if found else ""


def test_the_client_sees_the_subject_never_the_description(field, planned):
    """Récapitulatif pour le client (FR-006, revue de sécurité F1) : l'objet, sinon le numéro ;
    jamais la description, texte du bureau qui peut porter facturation ou coordonnées."""
    Intervention.objects.filter(pk=planned.pk).update(
        subject="", description="Facturer au propriétaire, M. Exemple 079 000 00 00."
    )
    page = field.get(_url("visit", planned)).content.decode()
    pages.assert_absent(page, "Facturer")
    assert f"Intervention {planned.number}" in _recap(page)
    Intervention.objects.filter(pk=planned.pk).update(subject="Fuite à la cuisine")
    assert "Fuite à la cuisine" in _recap(field.get(_url("visit", planned)).content.decode())


def test_a_closed_intervention_sends_back_to_the_detail(field, planned):
    factories.force_status(planned, Status.TERMINEE)
    response = field.get(_url("visit", planned))
    assert response.status_code == 302 and response.url == _url("detail", planned)


def test_the_detail_leads_to_the_new_screen(field, planned):
    page = field.get(_url("detail", planned)).content.decode()
    assert f'href="{_url("visit", planned)}"' in page
    assert f'href="{_url("end", planned)}"' not in page


# L'adresse de la V1 (R11) -------------------------------------------------------------------


def test_the_old_address_redirects_without_recording(field, planned):
    assert field.get(_url("end", planned)).url == _url("visit", planned)
    old_page = {"token": str(uuid.uuid4()), "outcome": "terminee"}
    response = field.post(_url("end", planned), old_page)
    assert response.status_code == 302 and response.url == _url("visit", planned)
    htmx = field.post(_url("end", planned), old_page, HTTP_HX_REQUEST="true")
    assert htmx["HX-Redirect"] == _url("visit", planned)
    assert _status(planned) == Status.PLANIFIEE
    assert not Visit.objects.exists()


def test_the_old_address_stays_closed_to_others(login_client, make_user, planned):
    other = login_client(make_user("tech.autre", role="technicien"))
    assert other.get(_url("end", planned)).status_code == 404
    assert other.post(_url("visit", planned), _signed(planned)).status_code == 404
    assert not Visit.objects.exists()


# Envoi --------------------------------------------------------------------------------------


def test_a_signed_report_is_recorded_and_confirmed(field, planned, technicien, today):
    entry = _hours(planned, technicien, today)
    response = field.post(_url("visit", planned), _signed(planned))
    assert response.status_code == 302 and response.url == _url("detail", planned)
    assert "Rapport envoyé au bureau." in field.get(response.url).content.decode()
    visit = Visit.objects.get()
    assert visit.signer_name == NAME and VisitSignature.objects.filter(visit=visit).exists()
    assert TimeEntry.objects.get(pk=entry.pk).visit == visit
    assert _status(planned) == Status.TERMINEE


def test_htmx_sends_back_to_the_detail(field, planned):
    response = field.post(_url("visit", planned), _signed(planned), HTTP_HX_REQUEST="true")
    assert response["HX-Redirect"] == _url("detail", planned)


def test_the_same_send_twice_records_one_visit(field, planned):
    data = _signed(planned)
    field.post(_url("visit", planned), data)
    response = field.post(_url("visit", planned), data)
    assert "Déjà enregistré" in field.get(response.url).content.decode()
    assert Visit.objects.count() == 1


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"signer_name": ""}, fieldwork.NAME_REQUIRED),
        ({"strokes": ""}, visits.SIGNATURE_MISSING),
        ({"strokes": json.dumps([[[1, 1], [2, 2]]])}, visits.SIGNATURE_TOO_SHORT),
        ({"strokes": "[[[true, 1]]]"}, visits.SIGNATURE_UNREADABLE),
        ({"proof": ""}, fieldwork.PROOF_REQUIRED),
        ({"outcome": ""}, fieldwork.OUTCOME_REQUIRED),
    ],
)
def test_a_refused_send_keeps_what_was_entered(field, planned, data, message):
    sent = _signed(planned, remark="", **data)
    response = field.post(_url("visit", planned), sent, HTTP_HX_REQUEST="true")
    page = response.content.decode()
    assert response.status_code == 200 and response["HX-Push-Url"] == "false"
    assert escape(message) in page
    assert _hidden(page, "strokes") == (escape(sent["strokes"]) or None)  # redessinés (R12)
    assert _hidden(page, "token") == sent["token"]
    if sent["signer_name"]:
        assert f'value="{NAME}"' in page
    assert not Visit.objects.exists() and _status(planned) == Status.PLANIFIEE


def test_a_mention_needs_neither_name_nor_strokes(field, planned):
    data = _signed(planned, proof="refus", signer_name="", strokes="", remark="A refusé")
    assert field.post(_url("visit", planned), data).status_code == 302
    visit = Visit.objects.get()
    assert (visit.proof, visit.remark) == (VisitProof.REFUS, "A refusé")


def test_a_changed_summary_clears_the_signature(field, planned, technicien_b, today):
    sent = _signed(planned)
    _hours(planned, technicien_b, today)  # le collègue saisit pendant la signature
    response = field.post(_url("visit", planned), sent)
    page = response.content.decode()
    assert response.status_code == 200
    assert escape(fieldwork.SummaryChangedError().message) in page
    assert _hidden(page, "strokes") is None  # signature effacée
    assert _hidden(page, "shown") == field_ends.shown(planned)  # nouvelle empreinte
    assert f'value="{NAME}"' in page and "1 h 30" in page
    assert not Visit.objects.exists()
    assert not AuditEntry.objects.filter(action="visit.record").exists()


def test_a_refused_send_with_a_stale_summary_says_so(field, planned, technicien_b, today):
    sent = _signed(planned, signer_name="")
    _hours(planned, technicien_b, today)
    page = field.post(_url("visit", planned), sent).content.decode()
    assert escape(fieldwork.SummaryChangedError().message) in page
    assert escape(fieldwork.NAME_REQUIRED) in page
    assert _hidden(page, "strokes") is None


def test_a_colleague_who_finished_first_closes_the_screen(field, planned, technicien_b):
    sent = _signed(planned)
    field_ends.finish(planned, actor=technicien_b, token=uuid.uuid4())
    response = field.post(_url("visit", planned), sent)
    assert response.status_code == 302
    assert "vous ne pouvez plus la modifier" in field.get(response.url).content.decode()
    assert Visit.objects.count() == 1


# Après le passage (FR-010, FR-016) ----------------------------------------------------------


def test_a_covered_line_cannot_be_removed_from_the_field(field, planned, technicien, today):
    entry = _hours(planned, technicien, today)
    data = _signed(planned, outcome="a_poursuivre", kind="autre", reason="Pièce à commander")
    field.post(_url("visit", planned), data)
    Intervention.objects.filter(pk=planned.pk).update(status=Status.EN_COURS)
    response = field.post(_url("hours_remove", planned, entry.pk))
    assert "seul le bureau peut les corriger" in field.get(response.url).content.decode()
    assert TimeEntry.objects.get(pk=entry.pk).removed_at is None


def test_the_detail_shows_the_outcome_and_who_signed(field, planned, technicien_b):
    field.post(_url("visit", planned), _signed(planned))
    page = field.get(_url("detail", planned)).content.decode()
    visit = Visit.objects.get()
    when = timezone.localtime(visit.recorded_at).strftime("%d.%m.%Y à %H:%M")
    assert f"Intervention terminée · Signé par {NAME} le {when}" in page


def test_the_detail_shows_a_mention(field, planned):
    data = _signed(planned, outcome="a_poursuivre", kind="autre", reason="Pièce à commander")
    field.post(_url("visit", planned), data | {"proof": "absent", "remark": "Avis laissé"})
    page = field.get(_url("detail", planned)).content.decode()
    assert "À poursuivre · Client absent, le " in page
    assert "Signé par" not in page


def test_the_technician_never_gets_the_signature_image(field, planned):
    field.post(_url("visit", planned), _signed(planned))
    page = field.get(_url("detail", planned)).content.decode()
    assert "data:image/png" not in page
    assert not re.search(r"<img[^>]*(signature|passage)", page)
