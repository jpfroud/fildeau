"""E-mails de la boîte des bons (recette du 22.12.2026, R03-1, R03-2, R03-5, R04-8, R04-12, R07-3,
D-746) : le texte est toujours là pour le bureau, les photos d'un e-mail font un seul bon et le
suivent partout. Personnes, adresses et numéros inventés.
"""

import re
import threading
import time
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.intake import mailbox, services
from apps.intake.models import OrderStatus, Problem, ReadFrom, Reading, ReceivedOrder, Source
from apps.interventions import attachments
from apps.interventions.models import Attachment, AttachmentKind, Intervention
from apps.notifications.models import Notification
from tests import factories, files
from tests.interventions.test_create import PHONE_CALL
from tests.pages import assert_absent

from . import samples
from .conftest import upload
from .test_services import _request_data

pytestmark = pytest.mark.django_db

# Le dégât d'eau de la recette : tout est dans le texte, la photo d'iPhone est illisible.
WATER = (
    "Bonjour,\n"
    "Pouvez-vous passer aujourd'hui chez Mme Tess Modèle, Rue du Courriel 21, 1000 Exempleville, "
    "3e étage, tél. 078 000 09 03 ? L'eau coule du plafond de la salle de bain.\n"
    "Photo jointe.\n"
    "Merci d'avance\n"
)
DAMP = (
    "Tache d'humidité au plafond chez M. Ugo Modèle, Rue du Courriel 22, 1000 Exempleville, "
    "2e étage, tél. 078 000 09 04. Photos jointes."
)
HEIC = ("photo.heic", samples.heic(), "image/heic")


def jpeg(name: str, size=(400, 300)):
    return name, samples.photo(size), "image/jpeg"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def receive(*attachments, body="", subject="Dégât d'eau", key="1", sender=None, name=""):
    """Un e-mail de la boîte des bons, par le chemin de la relève, sans le serveur IMAP."""
    items = [mailbox.Attachment(name, content, kind) for name, content, kind in attachments]
    received = mailbox.receive_parts(items, left=60)
    envelope = services.Envelope(
        sender=samples.REGIE_EMAIL if sender is None else sender,
        sender_name=name,
        subject=subject,
        message_key=key * 64,
    )
    return services.store(
        received.prepared,
        source=Source.EMAIL,
        envelope=envelope,
        body=body,
        problem=received.problem,
    )


def _page(client, name, order):
    return samples.as_read(client.get(reverse(f"intake:{name}", args=[order.pk])))


def _create(client, order, **extra):
    return client.post(
        reverse("intake:create_request", args=[order.pk]), PHONE_CALL | extra, follow=True
    )


# Le texte d'abord (R03-1) ---------------------------------------------------------------------


def test_an_unreadable_photo_never_hides_the_emergency(office):
    """« Dégât d'eau », photo d'iPhone illisible : l'adresse, le téléphone et le problème écrits
    dans l'e-mail sont là, et le bon devient une intervention."""
    [order] = receive(HEIC, body=WATER)
    assert order.problem == Problem.HEIC and order.can_create and not order.has_file
    page = _page(office, "detail", order)
    assert "L&#x27;eau coule du plafond" in page and "Texte de l'e-mail" in page
    assert "Rue du Courriel 21, 1000 Exempleville" in page and "078 000 09 03" in page
    said = "Photo jointe illisible : demandez-la en JPEG. Elle ne sera pas dans l'intervention."
    assert escape(said) in page
    assert "Ce bon n'a pas de fichier" not in page
    assert reverse("intake:create_request", args=[order.pk]) in page
    assert reverse("intake:attach", args=[order.pk]) not in page
    form = _page(office, "create_request", order)
    assert 'value="Mme Tess Modèle"' in form and 'value="078 000 09 03"' in form
    assert 'value="Rue du Courriel"' in form and 'value="21"' in form
    assert "L&#x27;eau coule du plafond de la salle de bain." in form
    assert escape(said) in form
    page = _create(office, order).content.decode()
    job = Intervention.objects.get()
    assert f"Intervention {job.number} enregistrée.<" in page
    order.refresh_from_db()
    assert order.intervention == job and order.message_text == ""


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        (HEIC, Problem.HEIC),
        (("a.zip", b"PK\x03\x04" + b"\x00" * 30_000, "application/zip"), Problem.UNSUPPORTED),
    ],
)
def test_a_piece_left_out_next_to_a_bon_is_said_on_it(office, item, problem):
    """Avec un PDF, une pièce illisible n'a plus de ligne à part ; une archive non plus."""
    [order] = receive(samples.pdf_attachment(), item, body=WATER)
    expected = Problem.HEIC if problem == Problem.HEIC else ""
    assert (order.is_pdf, order.problem) == (True, expected)
    page = _page(office, "detail", order)
    assert ("Photo jointe illisible" in page) is (problem == Problem.HEIC)
    assert reverse("intake:attach", args=[order.pk]) in page


def test_the_text_of_an_email_with_a_bon_is_shown_too(office):
    """Bon reçu par e-mail avec son PDF : ce que la régie a écrit à côté se lit aussi."""
    [order] = receive(samples.pdf_attachment(), body="Passez avant midi, le chien aboie.")
    for name in ("detail", "create_request"):
        assert "Passez avant midi, le chien aboie." in _page(office, name, order)


def test_a_bon_without_text_says_nothing_of_it(office):
    [order] = receive(samples.pdf_attachment(), body="")
    assert "Texte de l'e-mail" not in _page(office, "detail", order)
    assert "Texte de l'e-mail" not in _page(office, "create_request", order)


# Les photos d'un e-mail : un seul bon (R03-2) -------------------------------------------------


def test_two_photos_make_one_bon_with_the_text(office, bureau, technicien, login_client):
    """« Tache au plafond » et deux photos : un bon, une intervention, ses deux photos."""
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    assert ReceivedOrder.objects.count() == 2 and ReceivedOrder.objects.orders().count() == 1
    [other] = order.companions.all()
    assert (other.original_name, other.main, other.message_text) == ("b.jpg", order, "")
    assert order.proposed_contact_name == "M. Ugo Modèle"
    assert order.contact_read_from == ReadFrom.EMAIL
    page = _page(office, "detail", order)
    for photo in (order, other):
        assert page.count(f'src="{reverse("intake:file", args=[photo.pk])}"') == 1
    assert "2 photos reçues avec cet e-mail" in page and escape(DAMP) in page
    form = _page(office, "create_request", order)
    assert "<strong>a.jpg</strong> et 1 photo<" in form and 'value="M. Ugo Modèle"' in form
    paths = " ".join(reverse("intake:file", args=[photo.pk]) for photo in (order, other))
    assert f'data-kind="photo" data-title="Bon {order.title}" data-src="{paths}"' in form

    page = _create(office, order).content.decode()
    job = Intervention.objects.get()
    assert f"Intervention {job.number} enregistrée, avec le bon et 1 autre document" in page
    pieces = Attachment.objects.filter(intervention=job).order_by("pk")
    assert [(piece.kind, piece.original_name) for piece in pieces] == [
        (AttachmentKind.BON, "a.jpg"),
        (AttachmentKind.DOCUMENT, "b.jpg"),
    ]
    # « Bureau seulement » : une photo peut porter le nom de la régie, le bureau la montre s'il
    # le veut.
    assert not pieces.filter(visible_to_field=True).exists()
    factories.planned(bureau, [technicien], timezone.localdate(), intervention_=job)
    phone = login_client(technicien).get(reverse("field:detail", args=[job.number]))
    assert phone.status_code == 200
    assert b"a.jpg" not in phone.content and b"b.jpg" not in phone.content


def test_the_photos_of_a_pdf_go_with_it(office):
    [order] = receive(jpeg("a.jpg"), samples.pdf_attachment(), jpeg("b.jpg", (420, 300)))
    assert order.is_pdf and [row.original_name for row in order.photos] == ["a.jpg", "b.jpg"]
    page = _page(office, "detail", order)
    assert "Ouvrir le PDF" in page and "2 photos reçues avec cet e-mail" in page
    assert "et 2 photos<" in _page(office, "create_request", order)


def test_several_pdfs_stay_several_bons_with_the_text_on_each(office):
    """D-447 : lequel le texte décrit n'est pas sûr, il ne remplit donc rien ; il se lit."""
    orders = receive(
        samples.pdf_attachment("a.pdf", samples.bon_pdf("BT-0001")),
        samples.pdf_attachment("b.pdf", samples.bon_pdf("BT-0002")),
        jpeg("c.jpg"),
        body=DAMP,
    )
    assert [order.original_name for order in orders] == ["a.pdf", "b.pdf", "c.jpg"]
    for order in orders:
        assert order.message_text == DAMP and order.proposed_contact_name == ""
        page = _page(office, "detail", order)
        assert escape(DAMP) in page
        assert "Cet e-mail apporte plusieurs bons : son texte ne remplit aucun champ." in page


def test_a_deposit_keeps_one_bon_per_photo(bureau):
    """À la main, rien ne dit que deux photos vont ensemble : deux bons, comme avant."""
    prepared = [
        services.prepare(upload(content, name, "image/jpeg"))
        for name, content, _ in (jpeg("a.jpg"), jpeg("b.jpg", (420, 300)))
    ]
    orders = services.store(prepared, source=Source.DEPOT, actor=bureau)
    assert len(orders) == 2 and not ReceivedOrder.objects.exclude(main=None).exists()


def test_a_photo_that_follows_a_bon_has_no_page_of_its_own(office, bureau):
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    other = order.companions.get()
    for name in ("detail", "create_request", "attach", "dismiss"):
        url = reverse(f"intake:{name}", args=[other.pk])
        assert office.get(url).status_code == 404, name
    for name in ("restore", "detach"):
        assert office.post(reverse(f"intake:{name}", args=[other.pk])).status_code == 404
    with pytest.raises(ReceivedOrder.DoesNotExist):
        services.dismiss(other, "Publicité", actor=bureau)
    response = office.get(reverse("intake:file", args=[other.pk]))
    assert response.status_code == 200 and response["Content-Type"] == "image/jpeg"


def test_the_list_counts_one_bon_and_says_its_photos(office):
    receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP, subject="Tache au plafond")
    page = office.get(reverse("intake:inbox")).content.decode()
    assert "À traiter (1)" in page and page.count('class="row-lead"') == 1
    assert "2 photos</span>" in page and "a.jpg" not in page
    found = office.get(reverse("intake:inbox") + "?q=b.jpg").content.decode()
    assert "Aucun bon ne correspond" in found


def test_a_technician_reads_neither_the_text_nor_the_photos(login_client, technicien):
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    client = login_client(technicien)
    for row in (order, order.companions.get()):
        for name in ("detail", "file", "create_request", "attach", "dismiss"):
            response = client.get(reverse(f"intake:{name}", args=[row.pk]))
            assert response.status_code == 403, name
            assert_absent(response.content.decode(), "Ugo", name)


def test_the_photos_follow_their_bon_everywhere(bureau, media, django_capture_on_commit_callbacks):
    """Classer, remettre, rattacher, détacher : même état, mêmes fichiers, aucun oublié."""
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    other = order.companions.get()

    def state():
        order.refresh_from_db()
        other.refresh_from_db()
        assert (order.status, order.intervention_id) == (other.status, other.intervention_id)
        assert (order.processed_at, order.processed_by) == (other.processed_at, other.processed_by)
        return order.status, order.has_file, other.has_file

    services.dismiss(order, "Publicité", actor=bureau)
    assert state() == (OrderStatus.SANS_SUITE, True, True)
    services.restore(order, actor=bureau)
    assert state() == (OrderStatus.A_TRAITER, True, True)
    job = factories.intervention(bureau)
    with django_capture_on_commit_callbacks(execute=True):
        services.attach(order, job, actor=bureau)
    assert state() == (OrderStatus.RATTACHE, False, False)
    pieces = Attachment.objects.filter(intervention=job, removed_at=None)
    assert sorted(files.stored_files(media)) == sorted(piece.file.name for piece in pieces)
    with django_capture_on_commit_callbacks(execute=True):
        services.detach(order, actor=bureau)
    assert state() == (OrderStatus.A_TRAITER, True, True)
    assert not Attachment.objects.filter(intervention=job, removed_at=None).exists()
    for row in (order, other):
        assert row.attachment is None and default_storage.exists(row.file.name)


def test_a_photo_removed_by_hand_does_not_come_back(bureau):
    """Retirée de l'intervention par le bureau, elle ne revient pas avec le bon détaché."""
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    job = factories.intervention(bureau)
    services.attach(order, job, actor=bureau)
    attachments.remove_attachment(Attachment.objects.get(original_name="b.jpg"), actor=bureau)
    services.detach(order, actor=bureau)
    order.refresh_from_db()
    assert order.is_open and [row.original_name for row in order.photos] == ["a.jpg"]


def test_the_purge_erases_a_dismissed_bon_with_its_photos_and_its_text(
    bureau, media, django_capture_on_commit_callbacks
):
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    services.dismiss(order, "Publicité", actor=bureau)
    order.refresh_from_db()
    assert order.message_text == DAMP  # « Remettre à traiter » reste possible 90 jours
    ReceivedOrder.objects.update(
        processed_at=timezone.now() - services.RETENTION - timedelta(hours=1)
    )
    with django_capture_on_commit_callbacks(execute=True):
        message = services.purge()
    assert not ReceivedOrder.objects.exists() and files.stored_files(media) == []
    assert "1 bon(s)" in message  # la photo n'est pas un second bon
    assert AuditEntry.objects.filter(action="bon.purge").count() == 1


@pytest.mark.parametrize("path", ["create", "attach"])
def test_the_text_is_erased_with_every_personal_word(bureau, path):
    """D-446 : créer ou rattacher efface le texte et les propositions, photo illisible ou non."""
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), HEIC, body=DAMP)
    assert order.problem == Problem.HEIC and order.message_text == DAMP
    if path == "create":
        services.create_request(order, _request_data(), actor=bureau)
    else:
        services.attach(order, factories.intervention(bureau), actor=bureau)
    rows = " ".join(str(value) for row in ReceivedOrder.objects.values_list() for value in row)
    assert not [word for word in ("humidité", "Ugo", "078 000 09 04") if word in rows]


def test_neither_the_journal_nor_an_alert_says_the_text(
    bureau, direction, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        orders = receive(HEIC, body=WATER) + receive(jpeg("a.jpg"), body=DAMP, key="2")
        services.announce(orders)
        for order in orders:
            services.create_request(order, _request_data(), actor=bureau)
    assert Notification.objects.exists()
    said = " ".join(
        str(value)
        for rows in (AuditEntry.objects.values_list(), Notification.objects.values_list())
        for row in rows
        for value in row
    )
    marks = ("Tess", "Ugo", "078 000 09", "plafond", "Rue du Courriel")
    assert [mark for mark in marks if mark in said] == []


def test_a_failure_leaves_neither_a_file_nor_a_row(media, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("panne simulée")

    monkeypatch.setattr(services, "_accompany", broken)
    with pytest.raises(RuntimeError):
        receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    assert files.stored_files(media) == [] and not ReceivedOrder.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_two_people_at_once_make_one_intervention_with_each_photo_once(bureau, direction):
    """Deux enregistrements simultanés du même bon : une intervention, chaque photo une fois."""
    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=DAMP)
    inside, release = threading.Event(), threading.Event()
    done, refused = [], []

    def save(person, hold):
        try:
            with transaction.atomic():
                done.append(services.create_request(order, _request_data(), actor=person)[0].pk)
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except ValidationError as error:
            refused.append(error.code)
        finally:
            connection.close()

    first = threading.Thread(target=save, args=(bureau, True))
    first.start()
    assert inside.wait(timeout=10)
    late = threading.Thread(target=save, args=(direction, False))
    late.start()
    time.sleep(0.5)  # le second attend le verrou du bon
    release.set()
    for thread in (first, late):
        thread.join(timeout=30)
    assert len(done) == 1 and refused == [services.PROCESSED]
    assert Intervention.objects.count() == 1
    names = Attachment.objects.order_by("pk").values_list("original_name", flat=True)
    assert list(names) == ["a.jpg", "b.jpg"]


# Le même PDF, un second e-mail (R03-5) --------------------------------------------------------

SHORT = (
    f"Bon de travail n° {samples.REFERENCE}",
    f"Immeuble : {samples.STREET} {samples.NUMBER}, {samples.POSTAL_CODE} {samples.CITY}",
)


def test_a_second_email_completes_the_bon_already_received(office):
    """Le PDF ne dit ni le téléphone ni l'étage ; la régie les écrit dans un second e-mail."""
    pdf = samples.pdf_attachment(content=samples.text_pdf(*SHORT))
    [first] = receive(pdf, body="", key="1")
    assert first.proposed_floor == "" and first.proposed_contact_phone == ""
    text = "Locataire : Mme Zoé Fictif\nÉtage : 4e étage\nTéléphone : 078 000 00 08"
    [second] = receive(pdf, body=text, key="2")
    first.refresh_from_db()
    for order in (first, second):
        assert (order.message_text, order.proposed_floor) == (text, "4e")
        assert order.floor_read_from == ReadFrom.EMAIL
        assert order.proposed_contact_phone == "078 000 00 08"
        assert order.proposed_reference == samples.REFERENCE  # lue dans le PDF, inchangée
    page = _page(office, "detail", first)
    assert "078 000 00 08" in page and escape("lu dans l'e-mail") in page


def test_what_the_first_bon_already_has_never_changes(bureau):
    """Un texte déjà gardé, ou un bon déjà traité, ne reçoit rien du second e-mail."""
    pdf = samples.pdf_attachment(content=samples.text_pdf(*SHORT))
    [kept] = receive(pdf, body="Étage : 2e étage", key="1")
    [done] = receive(samples.pdf_attachment("autre.pdf", samples.full_pdf()), key="2")
    services.create_request(done, _request_data(), actor=bureau)
    receive(pdf, body="Étage : 4e étage", key="3")
    receive(samples.pdf_attachment("autre.pdf", samples.full_pdf()), body="Étage : 5e", key="4")
    kept.refresh_from_db()
    done.refresh_from_db()
    assert (kept.message_text, kept.proposed_floor) == ("Étage : 2e étage", "2e")
    assert done.message_text == ""


# Ce que la page dit après (R04-8, R04-12, R07-3) ------------------------------------------------


def test_a_processed_email_asks_nothing_more(office, bureau):
    """R04-8 : l'intervention est faite, la bande jaune et « Créez l'intervention » partent."""
    [order] = receive(body=WATER)
    assert order.problem == Problem.NO_ATTACHMENT
    before = _page(office, "detail", order)
    assert "Créez l'intervention d'après le texte de l'e-mail" in before
    job, _ = services.create_request(order, _request_data(), actor=bureau)
    page = _page(office, "detail", order)
    assert "d'après le texte de l'e-mail" not in page and 'class="notice"' not in page
    assert f"Le texte de l'e-mail n'est plus gardé : il est dans l'intervention {job.number}." in (
        page
    )


@pytest.mark.parametrize("state", ["traites", "sans-suite"])
def test_no_triangle_once_processed(office, bureau, state):
    """R07-3 : le triangle rouge dit « à vérifier », donc seulement sur un bon à traiter."""
    [order] = receive(HEIC, body=WATER)
    page = office.get(reverse("intake:inbox")).content.decode()
    assert re.search(r'class="row-icon i-alert"', page)
    if state == "traites":
        services.create_request(order, _request_data(), actor=bureau)
    else:
        services.dismiss(order, "Publicité", actor=bureau)
    page = office.get(reverse("intake:inbox") + f"?etat={state}").content.decode()
    assert "i-alert" not in page and 'class="row-icon i-mail"' in page
    assert "i-alert" not in _page(office, "detail", order)


def test_a_long_text_shows_whole_lines_then_everything(office):
    """R04-12 : les premières lignes entières, « Voir tout le texte », et « Texte coupé » à la fin
    du texte entier seulement."""
    lines = [f"Ligne fictive {n:03d} du message de la gérance." for n in range(300)]
    [order] = receive(body="\n".join(lines))
    assert order.message_cut
    page = _page(office, "detail", order)
    start = page[page.index('message-start">') : page.index("</div>", page.index("message-start"))]
    assert "Ligne fictive 007" in start and "Ligne fictive 008" not in start and "…" in start
    assert "Voir tout le texte" in page
    whole = page[page.index('<details class="message-all">') :]
    whole = whole[: whole.index("</details>")]
    assert "Ligne fictive 000" in whole
    assert whole.index("Texte coupé à 5 000 caractères") > whole.rindex("Ligne fictive")
    [short] = receive(body="Fuite au salon.", key="2")
    page = _page(office, "detail", short)
    assert "Voir tout le texte" not in page and "Fuite au salon." in page


def test_a_very_long_line_is_cut_between_two_words(office):
    [order] = receive(body="mot " * 600)
    assert len(order.message_start) <= 502
    assert order.message_start.endswith("mot …")


def test_a_scanned_pdf_with_a_text_is_filled_from_the_text():
    """Le PDF est une image : l'e-mail donne ce qu'il sait, avec sa provenance."""
    [order] = receive(("scan.pdf", samples.text_pdf(), "application/pdf"), body=WATER)
    assert order.reading == Reading.NO_TEXT and order.is_pdf
    assert (order.proposed_contact_name, order.contact_read_from) == (
        "Mme Tess Modèle",
        ReadFrom.EMAIL,
    )


def test_the_caretaker_of_an_email_is_not_the_tenant():
    """R04-T1 : « Concierge : M. … » dans un e-mail devenait l'occupant ; « sous-sol » est lu."""
    text = (
        "Bonjour,\nFuite sur la colonne, Rue des Essais 12, 1000 Exempleville, sous-sol. "
        "Concierge : M. Cid Modèle, 079 000 09 10.\nMerci"
    )
    [order] = receive(body=text)
    assert order.proposed_contact_name == "M. Cid Modèle"
    assert order.proposed_contact_role == "concierge"
    assert order.proposed_contact_phone == "079 000 09 10"
    assert order.proposed_floor == "sous-sol"
    [both] = receive(body="Fuite, sous-sol, chez Mme Lou Modèle, 2e étage.", key="2")
    assert (both.proposed_contact_role, both.proposed_floor) == ("occupant", "2e")


def test_a_reply_about_something_else_does_not_take_the_old_reference(office, bureau):
    """R04-T2 : la référence d'une réponse reste dite, mais n'est plus reprise d'office."""
    text = "Autre problème : la porte de la cave ne ferme plus, Rue des Essais 12."
    subject = f"RE: Bon {samples.REFERENCE}"
    [order] = receive(body=text, subject=subject)
    field = f'name="work_order_ref" value="{samples.REFERENCE}"'
    assert field in _page(office, "create_request", order)  # aucune intervention ne la porte
    job = factories.intervention(bureau, work_order_ref=samples.REFERENCE)
    page = _page(office, "create_request", order)
    assert field not in page and job.number in page
    [again] = receive(body=f"{text} Réf. {samples.REFERENCE}", subject=subject, key="2")
    assert field in _page(office, "create_request", again)
