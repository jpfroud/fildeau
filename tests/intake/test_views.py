"""Écrans des bons reçus (spec 009) : droits, dépôt, fiche, formulaire prérempli, actions,
état de la relève. FR-001, FR-014 à FR-020, FR-025 à FR-030 ; critères du backlog F3."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.middleware import CONTENT_SECURITY_POLICY
from apps.intake import services
from apps.intake.models import (
    MailboxProblem,
    MailboxState,
    OrderStatus,
    Problem,
    ReadFrom,
    Reading,
    ReceivedOrder,
    Source,
)
from apps.intake.views import FILE_POLICY, created_message, initial_for
from apps.interventions.models import (
    Attachment,
    AttachmentKind,
    ContactRole,
    Intervention,
)
from tests import factories, files, pages
from tests.files import image_bytes
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .conftest import upload

pytestmark = pytest.mark.django_db

ORDER_ROUTES = ("intake:detail", "intake:file", "intake:create_request", "intake:attach")
ORDER_ROUTES += ("intake:dismiss", "intake:delete")


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _routes(order):
    routes = [reverse("intake:inbox"), reverse("intake:upload"), reverse("intake:mailbox")]
    routes += [reverse(name, args=[order.pk]) for name in ORDER_ROUTES]
    return routes


def test_technician_gets_403_everywhere(login_client, technicien, deposit):
    order = deposit()
    client = login_client(technicien)
    for url in _routes(order):
        assert client.get(url).status_code == 403, url
    assert client.post(reverse("intake:restore", args=[order.pk])).status_code == 403
    assert (
        client.post(reverse("intake:upload"), {"bons": upload(samples.bon_pdf())}).status_code
        == 403
    )
    assert ReceivedOrder.objects.count() == 1


def test_anonymous_is_sent_to_the_login(client, deposit):
    order = deposit()
    for url in _routes(order):
        response = client.get(url)
        assert response.status_code == 302 and "/connexion/" in response["Location"], url


def test_mailbox_page_is_for_the_direction_only(office, login_client, direction):
    assert office.get(reverse("intake:mailbox")).status_code == 403
    assert login_client(direction).get(reverse("intake:mailbox")).status_code == 200


# Dépôt et formulaire prérempli (critères : « un bon PDF devient une demande préremplie »).


def test_pdf_bon_becomes_a_prefilled_request(office, regie, media):
    response = office.post(reverse("intake:upload"), {"bons": upload(samples.bon_pdf())})
    order = ReceivedOrder.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("intake:detail", args=[order.pk])
    detail = office.get(response["Location"]).content.decode()
    assert samples.REGIE in detail and samples.REFERENCE in detail
    assert "Rue des Essais 12, 1000 Exempleville" in detail

    url = reverse("intake:create_request", args=[order.pk])
    page = office.get(url).content.decode()
    assert samples.REGIE in page
    assert f'value="{samples.REFERENCE}"' in page
    assert 'value="Rue des Essais"' in page and 'value="1000"' in page
    assert "Bon de travail : <strong>bon.pdf</strong>" in page
    assert 'name="work_order_file"' not in page
    # « Annuler » ramène au bon, comme le retour de l'en-tête (R-70).
    detail_url = reverse("intake:detail", args=[order.pk])
    assert f'<a class="button secondary" href="{detail_url}">Annuler</a>' in page

    data = PHONE_CALL | {
        "requester_id": str(regie.pk),
        "requester_name": "",
        "requester_kind": "",
        "street": samples.STREET,
        "number": samples.NUMBER,
        "work_order_ref": samples.REFERENCE,
    }
    response = office.post(url, data | {"documents": [files.image("plan.png")]})
    intervention = Intervention.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("interventions:detail", args=[intervention.number])
    assert intervention.requester == regie and intervention.work_order_ref == samples.REFERENCE
    bon = Attachment.objects.get(intervention=intervention, kind=AttachmentKind.BON)
    assert not bon.visible_to_field and bon.original_name == "bon.pdf"
    assert Attachment.objects.filter(kind=AttachmentKind.DOCUMENT).count() == 1
    order.refresh_from_db()
    assert order.status == OrderStatus.DEMANDE and order.intervention == intervention
    message = office.get(response["Location"]).content.decode()
    assert "avec le bon et 1 autre document en pièces jointes" in message


def test_create_request_with_errors_keeps_the_bon(office, deposit):
    order = deposit()
    url = reverse("intake:create_request", args=[order.pk])
    response = office.post(url, PHONE_CALL | {"description": ""})
    assert response.status_code == 200
    assert "L'intervention n'est pas enregistrée" in response.content.decode()
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER and order.has_file


def test_the_four_proposals_show_on_the_bon_and_prefill_the_request(office, deposit):
    """Spéc. 026 (US1) : contact, téléphone, étage et problème lus dans le PDF, avec leur
    provenance sur la fiche, préremplis dans « Créer l'intervention »."""
    order = deposit(samples.full_pdf())
    detail = pages.as_read(office.get(reverse("intake:detail", args=[order.pk])).content.decode())
    for label in ("Contact sur place", "Téléphone du contact", "Étage", "Problème"):
        assert f"<dt>{label}</dt>" in detail
    assert samples.TENANT in detail and samples.TENANT_PHONE in detail
    assert escape(samples.PROBLEM) in detail
    assert detail.count("· lu dans le PDF") == 4
    page = office.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    assert f'value="{samples.TENANT}"' in page
    assert f'value="{samples.TENANT_PHONE}"' in page
    assert f'value="{samples.FLOOR}"' in page
    assert escape(samples.PROBLEM) in page


def test_the_concierge_named_beside_the_tenant_shows_on_the_bon(office, deposit):
    """Demande A10, D-618 : un bon qui nomme un locataire et un concierge propose les deux ;
    sans concierge, la fiche n'a pas de ligne « Concierge »."""
    both = deposit(
        samples.text_pdf(
            f"Locataire : {samples.TENANT}, tél. {samples.TENANT_PHONE}",
            "Concierge : M. Jean Fictif, natel 079 000 00 08",
        )
    )
    detail = pages.as_read(office.get(reverse("intake:detail", args=[both.pk])).content.decode())
    assert "<dt>Concierge</dt>" in detail
    assert "M. Jean Fictif" in detail and "079 000 00 08" in detail
    alone = deposit(samples.full_pdf())
    page = office.get(reverse("intake:detail", args=[alone.pk])).content.decode()
    assert "<dt>Concierge</dt>" not in page


def test_initial_for_fills_the_contact_the_floor_and_the_description():
    """data-model.md « Formulaire prérempli » : rôle lu, sinon « Occupant » ; description : le
    problème lu, jamais le texte brut de l'e-mail (R04-2, D-743)."""
    order = ReceivedOrder(
        proposed_contact_name="M. Jean Fictif",
        proposed_contact_role=ContactRole.CONCIERGE,
        proposed_contact_phone="079 000 00 08",
        proposed_floor="sous-sol",
        proposed_problem="Brûleur en panne.",
    )
    initial = initial_for(order)
    assert initial["contact_name"] == "M. Jean Fictif"
    assert initial["contact_role"] == ContactRole.CONCIERGE
    assert initial["contact_phone"] == "079 000 00 08"
    assert initial["floor"] == "sous-sol"
    assert initial["description"] == "Brûleur en panne."
    line = ReceivedOrder(
        problem=Problem.NO_ATTACHMENT,
        proposed_contact_name="Mme Rose Fictif",
        message_text="Bonjour,\nLa porte du garage reste bloquée.\nCordialement,\nLa régie",
    )
    initial = initial_for(line)
    assert initial["contact_role"] == ContactRole.OCCUPANT
    assert "description" not in initial
    assert "floor" not in initial and "contact_phone" not in initial
    assert "description" not in initial_for(ReceivedOrder())


def test_the_provenance_of_the_body_is_said_on_the_bon(office):
    """Un e-mail sans pièce jointe : propositions « lu dans l'e-mail » ; rien de lu : « Aucun »,
    et rien ne promet que la description reprendra le texte (D-743)."""
    line = services.store_problem(
        Problem.NO_ATTACHMENT,
        envelope=services.Envelope(message_key="t" * 64),
        body="Contact sur place : M. Paul Fictif, 079 000 00 03",
    )
    assert line.contact_read_from == ReadFrom.EMAIL and not line.proposed_problem
    detail = pages.as_read(office.get(reverse("intake:detail", args=[line.pk])).content.decode())
    assert "M. Paul Fictif" in detail and "079 000 00 03" in detail
    assert detail.count(escape("· lu dans l'e-mail")) == 2
    assert re.search(r"<dt>Problème</dt>\s*<dd>Aucun</dd>", detail)
    assert "la description reprendra" not in detail


def test_a_proposal_without_its_source_ends_without_a_separator(office, regie):
    """D-407 : « Demandeur proposé » et les autres propositions ne finissent jamais par « · » quand
    rien ne dit d'où elles viennent."""
    line = services.store_problem(
        Problem.NO_ATTACHMENT, envelope=services.Envelope(message_key="u" * 64)
    )
    ReceivedOrder.objects.filter(pk=line.pk).update(
        proposed_requester=regie,
        proposed_from="",
        proposed_contact_name="M. Paul Fictif",
        proposed_contact_phone="079 000 00 03",
        proposed_floor="3e",
        proposed_problem="Fuite sous l'évier.",
    )
    detail = pages.as_read(office.get(reverse("intake:detail", args=[line.pk])).content.decode())
    facts = detail[detail.index("Demandeur proposé") : detail.index("</dl>")]
    assert regie.name in facts and "M. Paul Fictif" in facts and "Fuite sous l" in facts
    assert "·" not in facts


def test_photo_arrives_without_extraction(office):
    response = office.post(
        reverse("intake:upload"), {"bons": upload(samples.photo(), "bon.jpg", "image/jpeg")}
    )
    order = ReceivedOrder.objects.get()
    assert response.status_code == 302
    assert order.reading == Reading.NONE and order.is_photo
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert f'<img class="intake-photo" src="{reverse("intake:file", args=[order.pk])}"' in page
    assert 'alt="Photo du bon bon.jpg"' in page
    assert "Lecture du PDF" not in page
    assert 'data-kind="photo"' in page


def test_the_bon_page_says_only_what_helps(office, deposit):
    """Liste t1 n° 13 (N-G13) : le bon à droite dès 1280 px, sans le poids du fichier ; rien sur
    la lecture quand elle a réussi, seulement ce qui empêche de proposer."""
    order = deposit()
    assert order.reading == Reading.FOUND
    page = office.get(reverse("intake:detail", args=[order.pk])).content.decode()
    assert '<div class="with-document"><div class="document-main">' in page
    assert "data-document-pane" in page
    assert f'data-src="{reverse("intake:file", args=[order.pk])}"' in page
    assert "Lecture du PDF" not in page and "Texte lu" not in page
    assert not re.search(r"\d\s?(octets|Ko|Mo)\b", page)
    scanned = deposit(samples.text_pdf())
    page = samples.as_read(office.get(reverse("intake:detail", args=[scanned.pk])))
    assert "Ce PDF est une image : il n&#x27;est pas lu, recopiez le bon." in page


def test_several_files_make_several_bons(office):
    sent = [upload(samples.bon_pdf()), upload(samples.photo(), "photo.jpg", "image/jpeg")]
    response = office.post(reverse("intake:upload"), {"bons": sent})
    assert response.status_code == 302 and response["Location"] == reverse("intake:inbox")
    assert ReceivedOrder.objects.filter(source=Source.DEPOT).count() == 2


@pytest.mark.parametrize(
    ("sent", "message"),
    [
        ([], "Choisissez au moins un fichier."),
        ([upload(b"<html></html>", "bon.pdf")], "ni un PDF ni une image"),
        ([upload(samples.bon_pdf(), "bon.jpg", "image/jpeg")], "ne correspond pas"),
    ],
    ids=["aucun", "faux-pdf", "mauvaise-extension"],
)
def test_refused_upload_stores_nothing(office, media, sent, message):
    response = office.post(reverse("intake:upload"), {"bons": sent})
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not ReceivedOrder.objects.exists()
    assert not media.exists() or files.stored_files(media) == []


def test_more_than_ten_files_are_refused(office):
    sent = [upload(samples.bon_pdf(), f"bon-{index}.pdf") for index in range(11)]
    response = office.post(reverse("intake:upload"), {"bons": sent})
    assert "10 fichiers au plus" in response.content.decode()
    assert not ReceivedOrder.objects.exists()


def test_manual_upload_works_without_the_mailbox(office):
    assert not MailboxState.objects.exists()
    office.post(reverse("intake:upload"), {"bons": upload(samples.bon_pdf())})
    assert ReceivedOrder.objects.count() == 1
    assert "en panne" not in office.get(reverse("intake:inbox")).content.decode()


# Liste, fiche, fichier.


def test_inbox_lists_to_process_first_with_filters_and_search(office, bureau):
    oldest = factories.received_order(subject="Bon ancien", sender="a@regie-fictive.test")
    newest = factories.received_order(subject="Bon récent", sender="b@autre-regie.test")
    factories.received_order(status="sans_suite", subject="Publicité fictive")
    oldest.received_at = timezone.now() - timedelta(days=2)
    oldest.save(update_fields=["received_at"])
    page = office.get(reverse("intake:inbox")).content.decode()
    assert page.index("Bon ancien") < page.index("Bon récent")
    assert "Publicité fictive" not in page
    assert "À traiter (2)" in page and "Sans suite (1)" in page and "Traités (0)" in page
    dismissed = office.get(reverse("intake:inbox") + "?etat=sans-suite").content.decode()
    assert "Publicité fictive" in dismissed and "Bon ancien" not in dismissed
    found = office.get(reverse("intake:inbox") + "?q=autre-regie").content.decode()
    assert "Bon récent" in found and "Bon ancien" not in found
    assert newest.pk
    assert '<th scope="col">Lu sur le bon</th>' in page


def test_the_inbox_says_the_work_of_the_intervention_made(office, bureau):
    """Liste t1 n° 13 : le travail dans chaque liste, y compris la suite donnée à un bon."""
    intervention = factories.intervention(bureau)
    factories.received_order(status="demande", subject="Bon traité", intervention=intervention)
    page = office.get(reverse("intake:inbox") + "?etat=traites").content.decode()
    assert f'<span class="hint clamp-2">{escape(intervention.title)}</span>' in page


def test_inbox_search_keeps_the_chosen_state(office):
    factories.received_order(status="sans_suite", subject="Publicité fictive")
    page = office.get(reverse("intake:inbox") + "?etat=sans-suite&q=publicit").content.decode()
    assert "Publicité fictive" in page
    assert '<input type="hidden" name="etat" value="sans-suite">' in page


def test_unknown_state_falls_back_to_to_process(office):
    assert office.get(reverse("intake:inbox") + "?etat=<script>").status_code == 200


def test_file_received_twice_is_flagged_with_a_link(office, deposit):
    first, second = deposit(), deposit()
    page = office.get(reverse("intake:inbox")).content.decode()
    assert "Déjà reçu le" in page
    detail = office.get(reverse("intake:detail", args=[second.pk])).content.decode()
    assert "Ce fichier a déjà été reçu" in detail
    assert reverse("intake:detail", args=[first.pk]) in detail


def test_file_is_served_to_the_office_only_with_safe_headers(office, deposit):
    order = deposit()
    response = office.get(reverse("intake:file", args=[order.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert b"".join(response.streaming_content).startswith(b"%PDF")
    # Montré à droite des champs dès 1280 px par une page de Fildeau, jamais par un autre site
    # (D-594) : seul « frame-ancestors » change, et pour ce seul fichier.
    assert response["X-Frame-Options"] == "SAMEORIGIN"
    assert response["Content-Security-Policy"] == FILE_POLICY
    assert (
        CONTENT_SECURITY_POLICY.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        == FILE_POLICY
    )
    page = office.get(reverse("intake:detail", args=[order.pk]))
    assert page["X-Frame-Options"] == "DENY"
    assert page["Content-Security-Policy"] == CONTENT_SECURITY_POLICY


def test_the_bon_sits_beside_the_fields_of_the_new_intervention(office, deposit):
    """N-G8, N-G13 (liste t1 n° 7) : le cadre du bon accompagne le formulaire ; il n'est chargé
    qu'à 1280 px et plus (document_pane.js). Une ligne sans fichier n'en a pas."""
    order = deposit()
    page = office.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    # Au téléphone et à la tablette, « Voir le bon » au-dessus des champs (R02-1).
    assert '<div class="with-document"><details class="fold bon-view" hidden data-bon-view' in page
    assert '</details>\n<form method="post" class="request-form"' in page
    assert "data-document-pane" in page
    assert f'data-src="{reverse("intake:file", args=[order.pk])}"' in page
    assert 'data-kind="pdf"' in page and "intake/document_pane" in page
    line = _line()
    page = office.get(reverse("intake:create_request", args=[line.pk])).content.decode()
    assert "with-document" not in page and "data-document-pane" not in page


def test_line_without_file_has_no_file_and_only_dismiss(office):
    line = services.store_problem("heic", envelope=services.Envelope(message_key="h" * 64))
    assert office.get(reverse("intake:file", args=[line.pk])).status_code == 404
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert "Photo illisible : demandez un PDF ou un JPEG à la régie." in page
    assert "Classer sans suite" in page and "with-document" not in page
    assert "Texte de l'e-mail" not in page
    inbox = office.get(reverse("intake:inbox")).content.decode()
    assert "Photo illisible : demandez un PDF ou un JPEG à la régie</span>" in inbox
    assert reverse("intake:create_request", args=[line.pk]) not in page
    response = office.get(reverse("intake:create_request", args=[line.pk]))
    assert response.status_code == 302


# E-mail sans pièce jointe (spéc. 026, US2, D-445, D-449).

NO_ATTACHMENT_BODY = (
    "Bonjour,\nLocataire : Mme Rose Fictif, tél. 079 000 00 09\n"
    "Problème : porte du garage bloquée.\n\nCordialement,\nLa régie"
)


def _line(problem=Problem.NO_ATTACHMENT, key="m", body=NO_ATTACHMENT_BODY, **fields):
    line = services.store_problem(
        problem, envelope=services.Envelope(message_key=key * 64), body=body
    )
    if fields:
        ReceivedOrder.objects.filter(pk=line.pk).update(**fields)
        line.refresh_from_db()
    return line


def test_a_line_without_any_attachment_becomes_an_intervention(office):
    """Contrat R9 (pendant « aucune pièce jointe » de l'essai HEIC ci-dessus) : « Créer
    l'intervention », jamais « Rattacher » ; le fichier reste 404 ; le formulaire montre le
    texte de l'e-mail, sans « Ouvrir le bon » ni ligne « Bon de travail »."""
    line = _line()
    assert office.get(reverse("intake:file", args=[line.pk])).status_code == 404
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert reverse("intake:create_request", args=[line.pk]) in page
    assert reverse("intake:attach", args=[line.pk]) not in page
    assert "Créez l'intervention d'après le texte de l'e-mail" in page
    assert "Texte de l'e-mail" in page and "porte du garage bloquée." in page
    url = reverse("intake:create_request", args=[line.pk])
    response = office.get(url)
    assert response.status_code == 200
    form = response.content.decode()
    assert "Ouvrir le bon" not in form and "Bon de travail :" not in form
    assert 'name="work_order_file"' not in form
    assert re.search(r'<details class="fold" open>\s*<summary[^>]*>Texte de l\'e-mail<', form)
    assert "Prérempli d'après l'e-mail" in form
    assert 'value="Mme Rose Fictif"' in form and "porte du garage bloquée." in form
    response = office.post(url, PHONE_CALL, follow=True)
    intervention = Intervention.objects.get()
    assert f"Intervention {intervention.number} enregistrée.<" in response.content.decode()
    assert not Attachment.objects.filter(intervention=intervention).exists()
    line.refresh_from_db()
    assert line.status == OrderStatus.DEMANDE and line.intervention == intervention


def test_a_line_with_documents_says_how_many_joined(office):
    line = _line(key="j")
    url = reverse("intake:create_request", args=[line.pk])
    response = office.post(url, PHONE_CALL | {"documents": [files.image("plan.png")]}, follow=True)
    intervention = Intervention.objects.get()
    text = f"Intervention {intervention.number} enregistrée, avec 1 document en pièce jointe."
    assert text in response.content.decode()
    joined = Attachment.objects.filter(intervention=intervention)
    assert list(joined.values_list("kind", flat=True)) == [AttachmentKind.DOCUMENT]


@pytest.mark.parametrize(
    ("others", "with_bon", "text"),
    [
        (0, False, "Intervention 2026-0001 enregistrée."),
        (1, False, "Intervention 2026-0001 enregistrée, avec 1 document en pièce jointe."),
        (2, False, "Intervention 2026-0001 enregistrée, avec 2 documents en pièces jointes."),
        (0, True, "Intervention 2026-0001 enregistrée, avec le bon en pièce jointe."),
        (
            1,
            True,
            "Intervention 2026-0001 enregistrée, avec le bon et 1 autre document en pièces "
            "jointes.",
        ),
    ],
)
def test_the_success_message_follows_the_file_of_the_bon(others, with_bon, text):
    """R6 : sans fichier, aucune pièce n'est le bon."""
    assert created_message("2026-0001", others, with_bon) == text


def test_a_dropped_attachment_without_text_is_neither_created_nor_attached(office):
    """D-746 : une ligne sans texte dont la pièce a été écartée ne peut être que classée sans
    suite ; une ligne « aucune pièce jointe » ne se rattache pas : elle se crée. Création
    forgée : rien."""
    heic = _line(Problem.HEIC, "h", body="")
    for name in ("intake:create_request", "intake:attach"):
        response = office.get(reverse(name, args=[heic.pk]), follow=True)
        assert escape(services.ONLY_DISMISS_MESSAGE) in response.content.decode(), name
    response = office.post(reverse("intake:create_request", args=[heic.pk]), PHONE_CALL)
    assert response.status_code == 302 and not Intervention.objects.exists()
    line = _line(key="a")
    response = office.get(reverse("intake:attach", args=[line.pk]), follow=True)
    assert escape(services.NO_FILE_MESSAGE) in response.content.decode()
    response = office.post(reverse("intake:attach", args=[line.pk]), {"demande": "2026-0001"})
    line.refresh_from_db()
    assert response.status_code == 302 and line.status == OrderStatus.A_TRAITER


def test_a_line_shows_the_interventions_nearby(office, bureau, regie):
    """R13 : même immeuble d'abord, puis même régie, cinq au plus, avec lien ; rien sinon."""
    building = factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)
    same = [
        factories.intervention(
            bureau, location_=factories.location(building, designation=f"App. {n}")
        )
        for n in range(6)
    ]
    elsewhere = factories.intervention(bureau)
    line = _line(key="b", proposed_building=building)
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert "Déjà une intervention ?" in page
    assert len([one for one in same if one.number in page]) == 5
    # Le travail de chacune (liste t1 n° 13).
    assert f'</a> {escape(same[0].title)}<span class="hint"><span class="dot"> </span>' in page
    assert elsewhere.number not in page
    assert reverse("interventions:detail", args=[same[-1].number]) in page
    managed = factories.intervention(bureau, requester_=regie)
    line = _line(key="r", proposed_requester=regie)
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert managed.number in page and elsewhere.number not in page
    alone = _line(key="z", proposed_requester=None)
    page = office.get(reverse("intake:detail", args=[alone.pk])).content.decode()
    assert "Déjà une intervention ?" not in page


def test_the_text_of_the_email_is_shown_as_plain_text(office):
    """TM-016 : balises montrées comme du texte, lien inactif, sens d'écriture forcé retiré."""
    body = 'Fuite <b>au salon</b>, <a href="https://exemple.test/x">voir</a> ici\u202e.'
    line = _line(key="e", body=body)
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert "Fuite &lt;b&gt;au salon&lt;/b&gt;" in page
    assert 'href="https://exemple.test/x"' not in page
    assert "\u202e" not in page


def test_a_line_turned_into_an_intervention_cannot_be_detached(office, bureau):
    """Aucune pièce « Bon de travail » : « Détacher ce bon » absent, envoi forgé refusé."""
    line = _line(key="d")
    office.post(reverse("intake:create_request", args=[line.pk]), PHONE_CALL)
    line.refresh_from_db()
    assert line.status == OrderStatus.DEMANDE
    page = office.get(reverse("intake:detail", args=[line.pk])).content.decode()
    assert "Détacher ce bon" not in page
    response = office.post(reverse("intake:detach", args=[line.pk]))
    line.refresh_from_db()
    assert response.status_code == 302 and line.status == OrderStatus.DEMANDE


def test_technician_never_sees_the_text_of_an_email(login_client, technicien):
    """FR-015 : 403 sur la fiche, la création, le rattachement et le fichier ; rien du texte."""
    line = _line(key="w")
    client = login_client(technicien)
    for name in ("intake:detail", "intake:create_request", "intake:attach", "intake:file"):
        response = client.get(reverse(name, args=[line.pk]))
        assert response.status_code == 403, name
        assert b"porte du garage" not in response.content


def test_the_inbox_does_not_load_the_text(office):
    """R3 : la liste ne charge pas le texte de l'e-mail ; elle montre le problème lu (R01-15)."""
    _line(key="l")
    response = office.get(reverse("intake:inbox"))
    assert "message_text" in response.context["page"].object_list[0].get_deferred_fields()
    assert "Porte du garage bloquée" in response.content.decode()


def test_processed_bon_is_never_changed_again(office, deposit, bureau):
    order = deposit()
    services.dismiss(order, "Publicité", actor=bureau)
    for name in ("intake:create_request", "intake:attach", "intake:dismiss"):
        response = office.get(reverse(name, args=[order.pk]), follow=True)
        assert "Ce bon a déjà été traité (sans suite)" in response.content.decode(), name
    response = office.post(
        reverse("intake:dismiss", args=[order.pk]), {"reason": "Encore"}, follow=True
    )
    order.refresh_from_db()
    assert order.dismiss_reason == "Publicité"


# Rattacher, classer, remettre.


def test_attach_proposes_the_same_building_first(office, deposit, bureau):
    order = deposit()
    building = factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)
    ReceivedOrder.objects.filter(pk=order.pk).update(proposed_building=building)
    elsewhere = factories.intervention(bureau)
    same = factories.intervention(bureau, location_=factories.location(building))
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    assert page.index(same.number) < page.index(elsewhere.number)
    detail_url = reverse("intake:detail", args=[order.pk])
    assert f'<a class="button secondary" href="{detail_url}">Annuler</a>' in page  # R-70
    response = office.post(
        reverse("intake:attach", args=[order.pk]),
        {"demande": same.number, "work_order_ref": "BT-99"},
    )
    assert response["Location"] == reverse("interventions:detail", args=[same.number])
    same.refresh_from_db()
    assert same.work_order_ref == "BT-99"
    assert same.attachments.filter(kind=AttachmentKind.BON).count() == 1


def test_attach_shows_the_work_and_names_the_chosen_number(office, deposit, bureau):
    """N-B2 (décision 27) : la colonne « Travail », lue avec le choix ; la référence du bon et le
    bouton toujours visibles, le bouton dit le numéro choisi."""
    order = deposit()
    job = factories.intervention(bureau, subject="Robinet qui goutte")
    url = reverse("intake:attach", args=[order.pk])
    page = office.get(url).content.decode()
    assert '<th scope="col">Travail</th>' in page
    assert '<span class="clamp-2" id="travail-1-1">Robinet qui goutte</span>' in page
    assert 'aria-describedby="travail-1-1"' in page
    assert '<div class="actions request-actions attach-actions">' in page
    assert ">Rattacher le bon</button>" in page
    assert "intake/attach.js" in page
    # Envoi refusé (référence trop longue) : le choix reste, et le bouton dit son numéro.
    refused = office.post(url, {"demande": job.number, "work_order_ref": "x" * 101})
    assert f">Rattacher à {job.number}</button>" in refused.content.decode()
    # Un numéro hors de la liste n'est jamais nommé.
    unknown = office.post(url, {"demande": "2099-9999"}).content.decode()
    assert ">Rattacher le bon</button>" in unknown


def test_attach_refuses_an_unknown_request(office, deposit, bureau):
    order = deposit()
    factories.intervention(bureau)
    response = office.post(reverse("intake:attach", args=[order.pk]), {"demande": "2099-9999"})
    assert "Choisissez une intervention de la liste." in response.content.decode()
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER


def test_attach_without_any_request_points_to_create(office, deposit):
    order = deposit()
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    assert "Aucune intervention pour le moment" in page
    assert reverse("intake:create_request", args=[order.pk]) in page


def test_dismiss_needs_a_reason_then_restore(office, deposit):
    order = deposit()
    url = reverse("intake:dismiss", args=[order.pk])
    assert "Indiquez le motif." in office.post(url, {"reason": ""}).content.decode()
    response = office.post(url, {"reason": "Publicité"})
    assert response["Location"] == reverse("intake:inbox")
    order.refresh_from_db()
    assert order.status == OrderStatus.SANS_SUITE
    response = office.post(reverse("intake:restore", args=[order.pk]))
    order.refresh_from_db()
    assert order.status == OrderStatus.A_TRAITER
    assert office.get(reverse("intake:restore", args=[order.pk])).status_code == 405


# État de la relève (FR-025, FR-026).


def _state(**values):
    defaults = {"enabled": True, "address": "bons@entreprise-fictive.test"}
    return MailboxState.objects.create(id=1, **defaults | values)


def test_mailbox_not_activated_says_how(login_client, direction):
    """A-G19 (D-394) : les étapes en mots simples ; la commande reste dans le guide
    d'exploitation."""
    page = login_client(direction).get(reverse("intake:mailbox")).content.decode()
    assert "Pas activée" in page and "Pour l'activer" in page
    assert "la personne qui gère Fildeau" in page and "Déposer un bon" in page
    assert "fildeau intake-setup" not in page


def test_active_mailbox_shows_address_last_run_and_count(login_client, direction):
    now = timezone.now()
    _state(last_run_at=now, last_success_at=now)
    factories.received_order(sha256="a" * 64)
    page = login_client(direction).get(reverse("intake:mailbox")).content.decode()
    assert "Active" in page and "bons@entreprise-fictive.test" in page
    assert re.search(r"<dd>1 sur les 30 derniers jours</dd>", page)


def test_failing_mailbox_says_since_when_why_and_what_to_do(login_client, direction):
    since = timezone.now() - timedelta(hours=3)
    _state(last_run_at=timezone.now(), problem=MailboxProblem.AUTH, problem_since=since)
    page = login_client(direction).get(reverse("intake:mailbox")).content.decode()
    assert "En panne" in page and "identifiant ou mot de passe refusé" in page
    assert "fildeau intake-setup" in page


def test_stopped_relève_is_down_after_20_minutes(login_client, direction):
    _state(last_run_at=timezone.now() - timedelta(minutes=25))
    page = login_client(direction).get(reverse("intake:mailbox")).content.decode()
    assert "En panne" in page and "relève arrêtée" in page


@pytest.mark.parametrize(
    ("hours", "shown"), [(0.5, False), (2, True)], ids=["30-minutes", "2-heures"]
)
def test_inbox_banner_after_one_hour_down(office, hours, shown):
    since = timezone.now() - timedelta(hours=hours)
    _state(last_run_at=timezone.now(), problem=MailboxProblem.CONNECTION, problem_since=since)
    page = office.get(reverse("intake:inbox")).content.decode()
    assert ("La relève de la boîte des bons est en panne" in page) is shown


def test_no_banner_when_the_mailbox_is_off(office):
    _state(
        enabled=False, problem=MailboxProblem.AUTH, problem_since=timezone.now() - timedelta(days=2)
    )
    assert "est en panne" not in office.get(reverse("intake:inbox")).content.decode()


def test_settings_tabs_include_bons_regie_for_the_direction(login_client, direction):
    page = login_client(direction).get(reverse("intake:mailbox")).content.decode()
    tabs = re.search(r'<nav class="tabs section-tabs".*?</nav>', page, re.S).group(0)
    assert ">Entreprise<" in tabs and ">Bons régie<" in tabs
    assert f'href="{reverse("intake:mailbox")}" aria-current="page"' in tabs


def test_upload_offers_pdf_and_photos_several_at_once(office):
    page = office.get(reverse("intake:upload")).content.decode()
    field = re.search(r'<input type="file" name="bons"[^>]*>', page).group(0)
    assert "multiple" in field and "application/pdf" in field and "image/jpeg" in field
    assert 'enctype="multipart/form-data"' in page
    # Une zone où glisser les bons, à la souris (liste t1 n° 13).
    assert (
        '<span class="file-tile-drop" aria-hidden="true">'
        "Glissez les bons ici, ou cliquez pour les choisir.</span>"
    ) in page


def test_the_empty_inbox_names_the_mailbox_only_when_it_runs(office):
    """A-G22 (D-394) : la page ne promet pas des bons que la boîte n'apporte pas."""
    page = office.get(reverse("intake:inbox")).content.decode()
    assert "arrivent ici" not in page and "Vous pouvez déposer un PDF ou la photo d'un bon." in page
    _state()
    page = office.get(reverse("intake:inbox")).content.decode()
    assert "Les bons envoyés à la boîte des bons arrivent ici" in page


def test_a_long_problem_fits_the_description_once_sent():
    """Revue GStack (I1) : le navigateur envoie chaque saut de ligne en CR LF ; la description
    préremplie tient dans ses 5 000 caractères une fois envoyée."""
    text = "\n".join(f"Fuite au radiateur fictif {n:03d} du salon." for n in range(140))
    line = _line(key="w", body="", proposed_problem=text[:5000])
    description = initial_for(line)["description"]
    assert len(description.replace("\n", "\r\n")) <= 5000
    assert text.startswith(description)


def test_the_raw_text_of_an_email_never_fills_the_description(office):
    """R04-2 (D-743, remplace la fin de D-449) : l'e-mail dont rien n'est lu laisse la description
    vide ; son texte est à côté. Sous « Description », ce que le technicien voit est dit."""
    line = _line(key="q", body="Bonjour, merci de passer dès que possible. Budget CHF 450.-")
    assert "description" not in initial_for(line)
    page = office.get(reverse("intake:create_request", args=[line.pk])).content.decode()
    field = page[page.index('name="description"') :]
    assert "Budget" not in field and "Budget CHF 450.-" in page
    assert "Le technicien lit ce texte." in field


def test_a_jfif_photo_is_received_as_a_jpeg(office):
    """Windows nomme ainsi des photos du web (D-902) ; un autre contenu reste refusé."""
    url = reverse("intake:upload")
    assert ".jfif" in office.get(url).content.decode()
    wrong = upload(image_bytes("PNG", (60, 40)), "fuite.jfif", "image/jpeg")
    assert office.post(url, {"bons": wrong}).status_code == 200
    assert not ReceivedOrder.objects.exists()
    right = upload(image_bytes("JPEG", (60, 40)), "fuite.jfif", "image/jpeg")
    assert office.post(url, {"bons": right}).status_code == 302
    assert ReceivedOrder.objects.get().original_name == "fuite.jpg"
