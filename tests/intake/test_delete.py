"""« Supprimer » un bon ajouté par erreur (spec 009, D-867) : une confirmation, puis la ligne, les
photos et les fichiers effacés ; jamais un bon déjà traité, jamais ramené par la boîte. Personnes et
adresses inventées."""

import re
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.intake import mailbox, services
from apps.intake.models import DeletedEmail, OrderStatus, ReceivedOrder
from tests import factories, files

from . import fake_imap, samples
from .test_emails import DAMP, jpeg, receive

pytestmark = pytest.mark.django_db

INBOX = "/bons/"


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _url(order) -> str:
    return reverse("intake:delete", args=[order.pk])


def test_only_the_office_can_delete(login_client, technicien, bureau, client, deposit):
    order = deposit()
    outside = factories.subcontractor(factories.company(bureau))
    for user in (technicien, outside):
        visitor = login_client(user)
        assert visitor.get(_url(order)).status_code == 403
        assert visitor.post(_url(order)).status_code == 403
    for response in (client.get(_url(order)), client.post(_url(order))):
        assert response.status_code == 302 and "/connexion/" in response["Location"]
    assert ReceivedOrder.objects.filter(pk=order.pk).exists()


def test_the_trash_is_on_the_bons_to_process_only(office, bureau, deposit):
    order = deposit(name="à jeter.pdf")
    page = office.get(reverse("intake:inbox")).content.decode()
    assert re.search(
        rf'<a class="row-trash i-trash" href="{_url(order)}"><span class="visually-hidden">'
        rf"Supprimer le bon {re.escape(order.title)}</span>",
        page,
    )
    services.dismiss(order, actor=bureau, reason="Doublon")
    for state in ("a-traiter", "traites", "sans-suite"):
        page = office.get(reverse("intake:inbox"), {"etat": state}).content.decode()
        assert "row-trash" not in page, state


def test_the_page_asks_first_and_changes_nothing(office, deposit, media):
    order = deposit()
    before = files.stored_files(media)
    page = samples.as_read(office.get(_url(order)))
    assert "Supprimer ce bon ?" in page and order.title in page
    assert timezone.localtime(order.received_at).strftime("%d.%m.%Y à %H:%M") in page
    assert "Déposé à la main" in page and "C'est définitif" in page
    assert reverse("intake:dismiss", args=[order.pk]) in page
    assert ReceivedOrder.objects.get(pk=order.pk).is_open
    assert files.stored_files(media) == before
    assert not AuditEntry.objects.filter(action="bon.delete").exists()


def test_the_bon_its_photos_and_their_files_go(
    office, bureau, regie, media, django_capture_on_commit_callbacks
):
    photos = (jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), jpeg("c.jpg", (440, 300)))
    order = receive(*photos, body=DAMP)[0]
    other = receive(jpeg("d.jpg"), key="2", subject="Autre bon")[0]
    assert order.companions.count() == 2
    names = [row.file.name for row in (order, *order.companions.all())]
    assert all(default_storage.exists(name) for name in names)
    with django_capture_on_commit_callbacks() as waiting:
        response = office.post(_url(order), follow=True)
    # Les fichiers attendent la fin de la transaction : une suppression annulée ne perd rien.
    assert all(default_storage.exists(name) for name in names)
    for callback in waiting:
        callback()
    assert not any(default_storage.exists(name) for name in names)
    assert response.redirect_chain[-1][0] == INBOX
    assert "est supprimé" in samples.as_read(response)
    assert list(ReceivedOrder.objects.all()) == [other]
    assert default_storage.exists(other.file.name)

    entry = AuditEntry.objects.get(action="bon.delete")
    assert (entry.actor, entry.object_id) == (bureau, str(order.pk))
    text = " ".join(str(value) for value in AuditEntry.objects.values_list().get(pk=entry.pk))
    for private in ("Modèle", "Courriel", samples.REGIE_EMAIL, "Dégât d'eau", "a.jpg"):
        assert private not in text


def test_twice_in_a_row_says_it_is_gone(office, deposit):
    order = deposit()
    office.post(_url(order))
    for send in (office.post, office.get):
        response = send(_url(order), follow=True)
        assert response.redirect_chain[-1][0] == INBOX
        assert escape(services.GONE_MESSAGE) in samples.as_read(response)
    assert AuditEntry.objects.filter(action="bon.delete").count() == 1


def test_a_deletion_that_comes_second_changes_nothing(bureau, deposit):
    """Deux onglets : la page a lu le bon avant que l'autre l'efface ou le classe."""
    gone, processed = deposit(), deposit(name="autre.pdf")
    services.delete(gone, actor=bureau)
    with pytest.raises(ValidationError) as error:
        services.delete(gone, actor=bureau)
    assert error.value.code == services.GONE
    services.dismiss(ReceivedOrder.objects.get(pk=processed.pk), actor=bureau, reason="Doublon")
    with pytest.raises(ValidationError):
        services.delete(processed, actor=bureau)
    assert ReceivedOrder.objects.filter(pk=processed.pk).exists()


def test_a_processed_bon_is_never_deleted(office, bureau, deposit, media):
    order = deposit()
    services.dismiss(order, actor=bureau, reason="Doublon")
    before = files.stored_files(media)
    for send in (office.get, office.post):
        response = send(_url(order), follow=True)
        assert response.redirect_chain[-1][0] == INBOX
        assert "déjà" in samples.as_read(response)
    assert ReceivedOrder.objects.get(pk=order.pk).status == OrderStatus.SANS_SUITE
    assert files.stored_files(media) == before


def test_the_other_pages_of_a_deleted_bon_go_back_to_the_list(bureau, office, deposit, monkeypatch):
    """Bon supprimé par un collègue pendant que son formulaire « Classer sans suite » est ouvert."""
    order = deposit()
    real = services.dismiss

    def late(current, *args, **kwargs):
        services.delete(current, actor=bureau)
        return real(current, *args, **kwargs)

    monkeypatch.setattr(services, "dismiss", late)
    url = reverse("intake:dismiss", args=[order.pk])
    response = office.post(url, {"reason": "Doublon"}, follow=True)
    assert response.redirect_chain[-1][0] == INBOX
    assert escape(services.GONE_MESSAGE) in samples.as_read(response)


def test_back_to_the_same_list(office, deposit):
    order = deposit(name="retour.pdf")
    query = "?q=retour&page=2"
    page = office.get(_url(order) + query).content.decode()
    assert page.count(f'href="{INBOX}?q=retour&amp;page=2"') == 2  # « ‹ » et « Annuler »
    assert re.search(
        r'class="danger[^>]*>Supprimer.*?class="button secondary"[^>]*>Annuler', page, re.S
    )
    assert office.post(_url(order) + query)["Location"] == INBOX + query
    # Rien d'autre de l'adresse n'est repris.
    order = deposit(name="retour.pdf")
    for value in ("//exemple.test", "9" * 5000, "0", "-2"):
        assert f'href="{INBOX}"' in office.get(_url(order), {"page": value}).content.decode()
    url = _url(order) + "?page=//exemple.test&suite=https://exemple.test/"
    assert office.post(url)["Location"] == INBOX


@pytest.fixture
def box():
    return fake_imap.Mailbox()


@pytest.fixture
def connect(box):
    with fake_imap.serve(box) as connect_:
        yield connect_


def _pass(connect):
    settings = mailbox.Settings("imap.fictif.test", 993, fake_imap.USER, fake_imap.PASSWORD)
    return mailbox.fetch(settings, connect=connect)


def test_the_mailbox_never_brings_a_deleted_bon_back(connect, box, bureau):
    box.add(samples.message(samples.pdf_attachment()))
    _pass(connect)
    order = ReceivedOrder.objects.get()
    services.delete(order, actor=bureau)
    assert _pass(connect)[0] == "ok"
    assert not ReceivedOrder.objects.exists()
    box.uidvalidity += 1  # boîte recréée : les 30 derniers jours sont relus
    outcome, counts = _pass(connect)
    assert (outcome, counts.emails) == ("ok", 0)
    assert not ReceivedOrder.objects.exists()
    # Un autre e-mail arrive toujours.
    box.add(samples.message(message_id="<autre@regie-fictive.test>"))
    _pass(connect)
    assert ReceivedOrder.objects.count() == 1


def test_an_unreadable_email_deleted_does_not_come_back(bureau):
    fetcher = mailbox.Fetcher(None, connect=None)
    fetcher.unreadable(7, 1)
    services.delete(ReceivedOrder.objects.get(), actor=bureau)
    fetcher.unreadable(7, 1)
    assert not ReceivedOrder.objects.exists()


def test_the_trace_of_a_deleted_email_goes_after_90_days(bureau, deposit):
    services.delete(receive(jpeg("a.jpg"))[0], actor=bureau)
    services.delete(deposit(), actor=bureau)  # déposé à la main : aucun e-mail à reconnaître
    trace = DeletedEmail.objects.get()
    services.purge()
    assert DeletedEmail.objects.exists()
    DeletedEmail.objects.filter(pk=trace.pk).update(
        deleted_at=timezone.now() - services.RETENTION - timedelta(days=1)
    )
    services.purge()
    assert not DeletedEmail.objects.exists()
