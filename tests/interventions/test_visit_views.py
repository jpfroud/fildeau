"""Écran « Rapport d'intervention » (F1, US1, D-194, R11, R12 ; contracts/routes.md).

La seule fin sur le terrain : l'adresse de la V1 y renvoie sans rien enregistrer ; un envoi
refusé revient avec les saisies et les traits ; un récapitulatif changé efface la signature et
porte la nouvelle empreinte ; le technicien ne voit jamais l'image ni de prix.
"""

import html
import json
import re
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.interventions import billing, fieldwork, photos, visits
from apps.interventions.models import (
    Intervention,
    Status,
    TimeEntry,
    Visit,
    VisitProof,
    VisitSignature,
)
from tests import factories, field_ends, files, pages

pytestmark = pytest.mark.django_db

LINE = json.dumps([[[x, 200] for x in range(100, 400, 20)]])
NAME = "Camille Exemple"
# Le rapport ferme l'intervention : renvoyé, il mène au bureau pour ce qui aurait changé (D-566).
ARRIVED_AND_CLOSED = (
    "Déjà enregistré : votre premier envoi était bien arrivé. Si vous avez changé quelque chose "
    "depuis, vérifiez ici et dites au bureau ce qui manque."
)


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
    page = pages.as_read(response.content.decode())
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


def test_the_report_reads_in_the_order_and_words_of_s1_09(field, planned):
    """D-404 : récapitulatif, « Travaux effectués », photos, matériel, puis les heures, avant
    l'issue et la signature ; aucune ligne d'issue écrite tant qu'aucune n'est choisie."""
    page = field.get(_url("visit", planned)).content.decode()
    marks = [
        'class="recap-card"',
        '<h2 id="travaux" class="card-title i-pen">Travaux effectués</h2>',  # dessin : D-598
        'id="photos-passage"',
        'id="materiel"',
        'id="heures"',
        'class="visit-form"',
        'name="outcome"',
    ]
    places = [page.index(mark) for mark in marks]
    assert places == sorted(places)
    assert "Résultat à choisir" not in page and "outcome-none" not in page
    assert (
        '<p class="outcome-line"><span class="outcome-terminee">Travaux terminés</span>'
        '<span class="outcome-a_poursuivre">Travaux à poursuivre</span></p>'
    ) in page
    # La page de saisie garde son nom : « Compte rendu ».
    assert '<span class="visually-hidden">Modifier le compte rendu</span>' in page


def test_material_and_duration_lead_to_their_entry_when_empty(field, planned):
    """T-E6 et T-E16 : sans matériel, une rangée « Aucun matériel noté, Ajouter » mène à la saisie ;
    sans heure, la durée dit « À saisir » et mène à la saisie des heures, retour au rapport."""
    page = field.get(_url("visit", planned)).content.decode()
    material = _url("material", planned) + "?retour=fin"
    row = f'<a class="row-link" href="{material}">Aucun matériel noté<span class="row-add">'
    assert row in page
    hours = _url("hours", planned) + "?retour=fin"
    assert f'<a class="duration duration-add" href="{hours}" data-worker-only>' in _recap(page)
    assert "À saisir" in _recap(page) and "Aucune" not in _recap(page)


def _worker_only(page: str) -> list[str]:
    """Les balises que « Le client signe » cache (site.css) : leur nom, leur id ou leur classe."""
    tags = re.findall(r"<(\w+)([^>]*\bdata-worker-only\b[^>]*)>", page)
    names = []
    for tag, attributes in tags:
        found = re.search(r'aria-labelledby="([^"]+)"', attributes) or re.search(
            r'class="([^"]+)"', attributes
        )
        names.append(found.group(1) if found else tag)
    return names


def test_the_client_page_leaves_out_what_only_the_worker_needs(field, planned, technicien, today):
    """Recette R13-3, R13-4 (D-761) : pendant que le client signe, ni rappel ni lien de l'ouvrier
    (durée « À saisir », crayon, « Saisir », « Ajouter une photo », « À compléter avant
    d'envoyer ») ni carte vide ; une carte remplie reste, sans son lien."""
    empty = _worker_only(field.get(_url("visit", planned)).content.decode())
    assert empty == [
        "duration duration-add",
        "travaux",
        "report-edit i-pen",
        "photos-passage",
        "li",
        "materiel",
        "heures",
        "see-all",
        "notice end-reminders",
    ]
    _hours(planned, technicien, today)
    fieldwork.save_report(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        text="Joint changé.",
        base=fieldwork.fingerprint(""),
    )
    filled = _worker_only(field.get(_url("visit", planned)).content.decode())
    assert filled == ["report-edit i-pen", "photos-passage", "li", "materiel", "see-all"]


def test_the_duration_shows_the_hours_once_entered(field, planned, technicien, today):
    _hours(planned, technicien, today)
    recap = _recap(field.get(_url("visit", planned)).content.decode())
    assert '<strong class="duration-value">1 h 30</strong>' in recap
    assert "duration-add" not in recap


def test_a_reopened_intervention_says_what_the_signed_report_holds(
    field, planned, technicien, bureau
):
    """Recette R19-1 (D-762) : rouverte, l'intervention garde sa photo et son matériel dans le
    rapport déjà signé ; le nouveau rapport le dit (jamais « Photos (0) » sans un mot) et ne
    les reprend pas, comme les heures « depuis le dernier passage »."""
    page = field.get(_url("visit", planned)).content.decode()
    assert "Déjà dans" not in page  # aucun passage encore
    reduced = photos.reduce(files.image("chantier.jpg", "JPEG", (64, 48)))
    fieldwork.add_photos(planned, [reduced], actor=technicien, token=uuid.uuid4())
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity="1", unit="pce", label="Joint"
    )
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    billing.apply(planned, billing.REOPEN, actor=bureau, version=planned.version)
    signed = timezone.localdate(Visit.objects.get(intervention=planned).recorded_at)
    page = field.get(_url("visit", planned)).content.decode()
    photos_card = page[page.index('id="photos-passage"') : page.index('id="materiel"')]
    assert "Photos (0)</h2>" in photos_card
    assert f'<p class="hint already">Déjà dans le rapport du {signed:%d.%m} : 1 photo.</p>' in (
        photos_card
    )
    material = page[page.index('id="materiel"') : page.index('id="heures"')]
    line = f"Déjà dans le rapport du {signed:%d.%m} : 1 ligne de matériel."
    assert f'<p class="hint already">{line}</p>' in material
    assert "Aucun matériel noté" in material and "Joint" not in material


def test_the_recap_writes_the_street_and_the_town(field, planned):
    """T-E16 : la rue et la ville, comme la fiche et s1-09 ; le numéro postal coupait la ligne."""
    building = planned.location.building
    recap = _recap(field.get(_url("visit", planned)).content.decode())
    assert f"{escape(building.street_line)}, {escape(building.city)}</p>" in recap
    assert f"{building.postal_code} {escape(building.city)}" not in recap


def test_the_signature_frame_invites_to_sign(field, planned):
    page = field.get(_url("visit", planned)).content.decode()
    assert '<span class="signature-placeholder" aria-hidden="true">Signer ici</span>' in page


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


@pytest.mark.parametrize(
    ("data", "then"),
    [
        ({}, "L'intervention est terminée."),
        (
            {"outcome": "a_poursuivre", "kind": "autre", "reason": "Joint à commander"},
            "L'intervention attend une nouvelle date.",
        ),
    ],
)
def test_the_report_is_answered_by_one_green_message(field, planned, data, then):
    """Recette R10-14 : le message dit l'envoi et la suite ; « vous ne pouvez plus la modifier »
    ne le contredit plus dessous. Quand on y revient, la fiche à poursuivre l'explique ; la fiche
    « Terminée » propose « Un oubli ? » (recette R60-1, D-809)."""
    response = field.post(_url("visit", planned), _signed(planned, **data))
    sheet = field.get(response.url).content.decode()
    assert sheet.count('<li class="message') == 1
    assert f"Rapport envoyé au bureau. {escape(then)}</li>" in sheet
    assert "vous ne pouvez plus la modifier" not in sheet
    again = field.get(response.url).content.decode()
    assert again.count("vous ne pouvez plus la modifier") == (1 if data else 0)
    assert again.count("Un oubli ?") == (0 if data else 1)


@pytest.mark.parametrize("name", ["visit", "hours", "report"])
def test_a_closed_screen_opened_again_says_it_once(field, planned, name):
    """Recette R11-1 : la flèche « Retour » du téléphone après « Terminer » ne montre plus deux
    fois la même phrase, en bleu puis en jaune."""
    field.post(_url("visit", planned), _signed(planned))
    field.get(_url("detail", planned))  # le message de l'envoi est lu
    response = field.get(_url(name, planned))
    assert response.url == _url("detail", planned)
    sheet = field.get(response.url).content.decode()
    assert sheet.count("dites au bureau ce qui doit changer.") == 1


def test_htmx_sends_back_to_the_detail(field, planned):
    response = field.post(_url("visit", planned), _signed(planned), HTTP_HX_REQUEST="true")
    assert response["HX-Redirect"] == _url("detail", planned)


def test_the_same_send_twice_records_one_visit(field, planned):
    data = _signed(planned)
    field.post(_url("visit", planned), data)
    response = field.post(_url("visit", planned), data)
    assert ARRIVED_AND_CLOSED in field.get(response.url).content.decode()
    assert Visit.objects.count() == 1


def test_a_double_tap_reads_that_the_first_send_closed_it(field, planned, monkeypatch):
    """Au même instant, le second envoi a ouvert l'intervention avant que le premier la ferme :
    le message suit l'état enregistré, pas celui de l'ouverture."""
    record = fieldwork.record_visit

    def twice(*args, **values):
        record(*args, **values)
        return record(*args, **values)

    monkeypatch.setattr(fieldwork, "record_visit", twice)
    response = field.post(_url("visit", planned), _signed(planned))
    assert ARRIVED_AND_CLOSED in field.get(response.url).content.decode()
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


def test_a_refused_send_names_each_missing_card_with_a_link(field, planned):
    # Relecture du Safari d'iPhone (R-97, R-31) : le bandeau nomme ce qui manque, avec un lien
    # vers la carte, qui porte le même nom.
    sent = _signed(planned, remark="", outcome="", proof="")
    page = field.post(_url("visit", planned), sent, HTTP_HX_REQUEST="true").content.decode()
    outcome, proof = escape(fieldwork.OUTCOME_REQUIRED), escape(fieldwork.PROOF_REQUIRED)
    assert f'<a class="error-link" href="#resultat" data-field="outcome">{outcome}</a>' in page
    assert f'<a class="error-link" href="#signature" data-field="proof">{proof}</a>' in page
    assert 'id="resultat"' in page and 'id="signature"' in page
    assert fieldwork.OUTCOME_REQUIRED.startswith("Choisissez le résultat")
    assert fieldwork.PROOF_REQUIRED.startswith("Faites signer le client")


def test_each_reminder_leads_to_the_page_that_settles_it(field, planned):
    # Relecture du Safari d'iPhone (R-101) : un titre, et un lien sur chaque ligne.
    page = field.get(_url("visit", planned)).content.decode()
    assert "À compléter avant d'envoyer" in page
    hours, report = _url("hours", planned), _url("report", planned)
    no_hours = escape("Aucune heure n'est saisie.")
    assert f'<a href="{hours}?retour=fin">{no_hours}</a>' in page
    assert f'<a href="{report}?retour=fin">Le compte rendu est vide.</a>' in page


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
    sheet = field.get(response.url).content.decode()
    assert sheet.count("dites au bureau ce qui doit changer.") == 1
    assert "Votre rapport n&#x27;a pas été gardé (la signature) : " in sheet
    assert Visit.objects.count() == 1


@pytest.mark.parametrize(
    ("data", "said"),
    [
        ({"proof": "absent"}, " (« Client absent »)"),
        ({"proof": "refus", "remark": "Revenir."}, " (« Refus de signer », la remarque)"),
        ({"outcome": "a_poursuivre", "proof": "absent"}, " (« À poursuivre », « Client absent »)"),
        ({"outcome": "", "proof": "", "strokes": ""}, ""),
    ],
)
def test_the_second_worker_reads_what_was_not_kept(field, planned, technicien_b, data, said):
    """Recette R11-1 (D-817) : à deux, le premier rapport gagne ; l'autre lit une fois, en une
    phrase, que le sien n'est pas gardé et ce qu'il disait."""
    sent = _signed(planned, **data)
    field_ends.finish(planned, actor=technicien_b, token=uuid.uuid4())
    sheet = html.unescape(field.get(field.post(_url("visit", planned), sent).url).content.decode())
    text = (
        f"Votre rapport n'a pas été gardé{said} : l'intervention {planned.number} est déjà "
        "« Terminée », dites au bureau ce qui doit changer."
    )
    assert sheet.count(text) == 1
    assert sheet.count("dites au bureau ce qui doit changer.") == 1
    assert Visit.objects.count() == 1


@pytest.mark.parametrize(
    ("name", "lost"),
    [
        ("hours", "Vos heures n'ont pas été gardées"),
        ("report", "Votre compte rendu n'a pas été gardé"),
    ],
)
def test_hours_and_text_sent_too_late_say_they_are_lost(field, planned, technicien_b, name, lost):
    page = field.get(_url(name, planned)).content.decode()
    data = {"token": str(uuid.uuid4()), "text": "Joint changé.", "base": "0" * 64}
    assert f'action="{_url(name, planned)}"' in page
    field_ends.finish(planned, actor=technicien_b, token=uuid.uuid4())
    sheet = html.unescape(field.get(field.post(_url(name, planned), data).url).content.decode())
    assert sheet.count(f"{lost} : l'intervention {planned.number} est déjà « Terminée »") == 1
    assert sheet.count("dites au bureau ce qui doit changer.") == 1


# Personne sur place (recette R13-5, D-810) ---------------------------------------------------

DOOR = {"outcome": "a_poursuivre", "kind": "acces_impossible", "access": "occupant_absent"}


def _checked(page, name) -> list[str]:
    inputs = re.findall(rf'<input type="radio" name="{name}"[^>]*>', page)
    return [re.search(r'value="([^"]*)"', item).group(1) for item in inputs if " checked" in item]


def test_a_closed_door_is_said_from_the_sheet_before_starting(field, planned, technicien):
    """Un lien, puis la seule raison à choisir ; il s'en va dès que le travail a commencé."""
    door = f"{_url('visit', planned)}?acces=1"
    link = f'href="{door}#resultat">Personne sur place ?</a>'
    assert link in field.get(_url("detail", planned)).content.decode()
    page = field.get(door).content.decode()
    assert (_checked(page, "outcome"), _checked(page, "kind"), _checked(page, "access")) == (
        ["a_poursuivre"],
        ["acces_impossible"],
        [],
    )
    assert _checked(field.get(_url("visit", planned)).content.decode(), "outcome") == []
    fieldwork.start(planned, actor=technicien, token=uuid.uuid4())
    assert "Personne sur place ?" not in field.get(_url("detail", planned)).content.decode()


def test_each_closed_door_page_has_its_own_token(field, planned):
    """Le compte rendu suivant, d'une autre intervention ou d'une autre personne, n'est ni refusé
    ni pris pour un second envoi du premier."""
    door = f"{_url('visit', planned)}?acces=1"
    tokens = {
        re.search(r'name="token" value="([^"]+)"', field.get(door).content.decode()).group(1)
        for _ in range(2)
    }
    assert len(tokens) == 2


@pytest.mark.parametrize("left", [{"proof": ""}, {"proof": "signature"}])
def test_an_absent_occupant_is_an_absent_client(field, planned, left):
    """La signature n'est pas redemandée ; une signature commencée avant n'est pas gardée."""
    response = field.post(_url("visit", planned), _signed(planned, **DOOR, **left))
    assert response.status_code == 302
    visit = Visit.objects.get()
    assert (visit.proof, visit.signer_name) == (VisitProof.ABSENT, "")
    assert not VisitSignature.objects.exists()
    assert _status(planned) == Status.A_POURSUIVRE
    assert planned.continue_access == "occupant_absent"


@pytest.mark.parametrize("access", ["cle_indisponible", "acces_refuse"])
def test_another_closed_door_still_asks_for_the_proof(field, planned, access):
    data = _signed(planned, **DOOR | {"access": access}, proof="")
    page = pages.as_read(field.post(_url("visit", planned), data).content.decode())
    assert fieldwork.PROOF_REQUIRED in page
    assert not Visit.objects.exists()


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
    page = pages.as_read(field.get(_url("detail", planned)).content.decode())
    visit = Visit.objects.get()
    when = timezone.localtime(visit.recorded_at).strftime("%d.%m.%Y à %H:%M")
    assert f"Intervention terminée · Signé par {NAME} le {when}" in page


def test_the_detail_shows_a_mention(field, planned):
    data = _signed(planned, outcome="a_poursuivre", kind="autre", reason="Pièce à commander")
    field.post(_url("visit", planned), data | {"proof": "absent", "remark": "Avis laissé"})
    page = pages.as_read(field.get(_url("detail", planned)).content.decode())
    assert "À poursuivre · Client absent, le " in page
    assert "Signé par" not in page


def test_the_technician_never_gets_the_signature_image(field, planned):
    field.post(_url("visit", planned), _signed(planned))
    page = field.get(_url("detail", planned)).content.decode()
    assert "data:image/png" not in page
    assert not re.search(r"<img[^>]*(signature|passage)", page)
