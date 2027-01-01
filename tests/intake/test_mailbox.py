"""Relève de la boîte des bons (spec 009, FR-003 à FR-007, FR-024, R3, R4, R10, R11).

Boîte IMAP simulée sur 127.0.0.1 (tests/intake/fake_imap.py) : jamais de vraie boîte ni de
vrai mot de passe. Critères du backlog : le même e-mail relevé deux fois ne crée qu'un bon ;
le texte est gardé avec son bon jusqu'au traitement et ne donne des propositions qu'à un bon seul
(spéc. 026, D-746) ; la relève ne touche jamais à la boîte.
"""

import contextlib
import email
import email.policy
import errno
import io
import re
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import format_datetime

import pytest
from django.core.management import call_command
from django.db import DataError, OperationalError, connection
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.intake import mailbox
from apps.intake.models import (
    MailboxProblem,
    MailboxState,
    Problem,
    ReadFrom,
    Reading,
    ReceivedOrder,
)
from apps.notifications.models import Notification
from tests import files

from . import fake_imap, samples

pytestmark = pytest.mark.django_db

SETTINGS = mailbox.Settings("imap.fictif.test", 993, fake_imap.USER, fake_imap.PASSWORD)
WRITES = ("SELECT", "STORE", "COPY", "MOVE", "EXPUNGE", "APPEND", "DELETE", "CREATE")


@pytest.fixture
def box():
    return fake_imap.Mailbox()


@pytest.fixture
def connect(box):
    with fake_imap.serve(box) as connect_:
        yield connect_


def run(connect, settings=SETTINGS, **kwargs):
    return mailbox.fetch(settings, connect=connect, **kwargs)


def _state():
    return MailboxState.objects.get(id=1)


def _texts():
    """Tout le texte gardé : lignes des bons et journal."""
    rows = list(ReceivedOrder.objects.values_list()) + list(AuditEntry.objects.values_list())
    return " ".join(str(value) for row in rows for value in row)


def _journal_and_notifications() -> str:
    rows = list(AuditEntry.objects.values_list()) + list(Notification.objects.values_list())
    return " ".join(str(value) for row in rows for value in row)


# Corps d'e-mail marqué (contrat de non-régression R9) : texte, nom, téléphone et problème.
MARKED_BODY = (
    f"{samples.BODY_MARK}\n"
    "Locataire : M. Marqueur Fictif, tél. 079 000 00 77\n"
    "Problème : panne-marqueur au salon."
)
MARKERS = (samples.BODY_MARK, "Marqueur", "079 000 00 77", "panne-marqueur")


def test_first_pass_reads_and_keeps_the_text_of_each_email_with_its_bon_only(
    connect, box, regie, media, bureau, django_capture_on_commit_callbacks
):
    """Contrat de non-régression (R9, D-746) : le texte d'un e-mail est gardé avec son bon, qu'il
    ait un PDF, une photo ou rien, dans ``message_text`` seulement ; jamais dans le journal ni
    une notification."""
    box.add(samples.message(samples.pdf_attachment(), body=MARKED_BODY))
    box.add(
        samples.message(
            ("bon.jpg", samples.photo(), "image/jpeg"),
            message_id="<photo@regie-fictive.test>",
            body=MARKED_BODY,
        )
    )
    box.add(samples.message(message_id="<vide@regie-fictive.test>", body=MARKED_BODY))
    with django_capture_on_commit_callbacks(execute=True):
        outcome, counts = run(connect)
    assert outcome == "ok"
    assert counts.text() == "emails=3 bons=2 lignes=1"
    pdf, photo, line = ReceivedOrder.objects.order_by("pk")
    assert (pdf.sender, pdf.sender_name) == (samples.REGIE_EMAIL, "Gérance Fictive")
    assert pdf.subject == f"Bon de travail {samples.REFERENCE}"
    assert pdf.sent_at == samples.SENT
    assert pdf.reading == Reading.FOUND and pdf.proposed_reference == samples.REFERENCE
    assert pdf.proposed_requester == regie
    assert photo.reading == Reading.NONE and photo.is_photo
    assert line.problem == Problem.NO_ATTACHMENT and not line.has_file
    for order in (pdf, photo, line):
        assert order.proposed_contact_name == "M. Marqueur Fictif"
        assert order.contact_read_from == ReadFrom.EMAIL
        assert order.proposed_contact_phone == "079 000 00 77"
    # Le PDF écrit son problème et son étage : il passe avant le corps (D-447).
    assert pdf.problem_read_from == ReadFrom.PDF and pdf.proposed_floor == "3e"
    assert (photo.proposed_problem, photo.problem_read_from) == (
        "panne-marqueur au salon.",
        ReadFrom.EMAIL,
    )
    for order in (pdf, photo, line):
        assert (order.message_text, order.message_cut) == (MARKED_BODY, False)
    kept = [
        name
        for row in ReceivedOrder.objects.values()
        for name, value in row.items()
        if samples.BODY_MARK in str(value)
    ]
    # Le texte de chaque e-mail, gardé une fois pour chacun des trois bons (D-746).
    assert kept == ["message_text"] * 3
    assert Notification.objects.exists()
    journal = _journal_and_notifications()
    assert [marker for marker in MARKERS if marker in journal] == []
    assert len(files.stored_files(media)) == 2
    state = _state()
    assert state.enabled and state.address == fake_imap.USER
    assert (state.uidvalidity, state.last_uid) == (fake_imap.UIDVALIDITY, 3)
    assert state.last_success_at and not state.problem and state.pending_uid is None


def test_same_email_fetched_twice_creates_one_bon(connect, box):
    box.add(samples.message(samples.pdf_attachment()))
    run(connect)
    state = _state()
    state.last_uid = 0  # relève reprise depuis le début : rien n'est recréé
    state.save()
    outcome, counts = run(connect)
    assert (outcome, counts.emails) == ("ok", 0)
    box.uidvalidity += 1  # boîte recréée : nouveaux UID, mêmes e-mails
    assert run(connect)[0] == "ok"
    assert ReceivedOrder.objects.count() == 1


def test_mailbox_is_never_changed(connect, box):
    box.add(samples.message(samples.pdf_attachment()))
    run(connect)
    commands = box.commands
    assert "EXAMINE INBOX" in commands
    assert not [command for command in commands if command.split()[0] in WRITES]
    fetches = [command for command in commands if command.startswith("UID FETCH")]
    assert fetches and all("BODY.PEEK[" in command for command in fetches)


def test_next_pass_asks_only_for_new_emails(connect, box):
    box.add(samples.message(message_id="<un@regie-fictive.test>"))
    run(connect)
    box.add(samples.message(message_id="<deux@regie-fictive.test>"))
    outcome, counts = run(connect)
    assert (outcome, counts.emails) == ("ok", 1)
    assert "UID SEARCH UID 2:*" in box.commands
    assert run(connect)[1].emails == 0  # « 3:* » rend encore l'UID 2 : ignoré


def test_wrong_password_is_reported_and_kept_nowhere(connect, box):
    box.password = "autre-mot-de-passe"
    outcome, counts = run(connect)
    assert outcome == MailboxProblem.AUTH and counts.emails == 0
    state = _state()
    assert state.problem == MailboxProblem.AUTH and state.problem_since
    first = state.problem_since
    run(connect)
    assert _state().problem_since == first  # la panne garde sa date de début
    assert fake_imap.PASSWORD not in _texts()


def test_accented_password_uses_authenticate_plain(connect, box):
    box.password = "mot-de-passe-été"
    settings = mailbox.Settings("imap.fictif.test", 993, fake_imap.USER, "mot-de-passe-été")
    assert run(connect, settings)[0] == "ok"
    assert "AUTHENTICATE PLAIN" in box.commands


def _two_emails(box):
    box.add(samples.message(samples.pdf_attachment(), message_id="<un@regie-fictive.test>"))
    box.add(samples.message(samples.pdf_attachment(), message_id="<deux@regie-fictive.test>"))


def _reported_then_next(outcome, counts, error):
    """Le premier e-mail est une ligne « à lire dans la boîte des bons », le second un bon ; la
    ligne de résultat dit le type de l'erreur, jamais son texte."""
    assert outcome == "ok" and counts.text() == f"({error}) emails=2 bons=1 lignes=1"
    line = ReceivedOrder.objects.get(problem=Problem.UNREADABLE_MESSAGE)
    assert not line.has_file
    state = _state()
    assert (state.last_uid, state.pending_uid, state.problem) == (2, None, "")


def test_an_email_the_mailbox_refuses_does_not_delay_the_next_one(connect, box):
    """D-553 : la boîte donne le suivant, donc elle marche ; le premier est signalé."""
    _two_emails(box)
    box.refuse_fetch = {1}
    _reported_then_next(*run(connect), error="Failure")


def test_a_mailbox_that_refuses_everything_stops_the_pass_and_loses_nothing(connect, box):
    _two_emails(box)
    box.refuse_fetch = {1, 2}
    assert run(connect)[0] == MailboxProblem.OTHER
    assert _state().last_uid == 0 and not ReceivedOrder.objects.exists()
    box.refuse_fetch = set()
    assert run(connect)[1].text() == "emails=2 bons=2 lignes=0"


def test_a_refused_email_with_nothing_behind_is_retried_then_becomes_a_line(connect, box):
    box.add(samples.message(message_id="<seul@regie-fictive.test>"))
    box.refuse_fetch = {1}
    for tries in (1, 2, 3):
        assert run(connect)[0] == MailboxProblem.OTHER
        state = _state()
        assert (state.pending_uid, state.pending_tries, state.last_uid) == (1, tries, 0)
    outcome, counts = run(connect)
    assert outcome == "ok" and counts.text() == "emails=1 bons=0 lignes=1"
    assert ReceivedOrder.objects.get().problem == Problem.UNREADABLE_MESSAGE
    assert _state().last_uid == 1


@pytest.mark.parametrize("error", [RuntimeError, DataError, RecursionError])
def test_an_email_whose_content_cannot_be_read_does_not_delay_the_next_one(
    connect, box, monkeypatch, error
):
    """D-553 : signalé tout de suite ; la ligne de résultat ne dit que le type de l'erreur."""
    _two_emails(box)
    read, seen = mailbox.receive_parts, []

    def receive_parts(items, *, left):
        seen.append(items)
        if len(seen) == 1:
            raise error("texte de l'e-mail")
        return read(items, left=left)

    monkeypatch.setattr(mailbox, "receive_parts", receive_parts)
    _reported_then_next(*run(connect), error=error.__name__)
    assert "texte de l'e-mail" not in _texts()


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (OSError(errno.ENOSPC, "disque plein"), MailboxProblem.CONNECTION),
        (OperationalError("base arrêtée"), MailboxProblem.OTHER),
        (mailbox.Busy(), MailboxProblem.OTHER),
    ],
    ids=["disque plein", "base arrêtée", "serveur occupé"],
)
def test_an_outage_stops_the_pass_and_loses_nothing(connect, box, monkeypatch, error, problem):
    """D-553 : l'e-mail n'y est pour rien ; tout est relu à la relève suivante."""
    _two_emails(box)
    with monkeypatch.context() as patched:

        def down(items, *, left):
            raise error

        patched.setattr(mailbox, "receive_parts", down)
        assert run(connect)[0] == problem
    assert _state().last_uid == 0 and not ReceivedOrder.objects.exists()
    assert run(connect)[1].text() == "emails=2 bons=2 lignes=0"


def test_connection_cut_is_read_again_at_the_next_pass(connect, box):
    box.add(samples.message(samples.pdf_attachment()))
    box.drop_fetch = {1}
    assert run(connect)[0] == MailboxProblem.CONNECTION
    assert _state().last_uid == 0
    box.drop_fetch = set()
    assert run(connect)[0] == "ok"
    assert ReceivedOrder.objects.count() == 1


def test_daily_limit_stops_the_pass(connect, box, monkeypatch):
    monkeypatch.setattr(mailbox, "PER_DAY", 1)
    box.add(samples.message(message_id="<un@regie-fictive.test>"))
    box.add(samples.message(message_id="<deux@regie-fictive.test>"))
    outcome, counts = run(connect)
    assert outcome == MailboxProblem.LIMIT and counts.emails == 1
    assert _state().problem == MailboxProblem.LIMIT and _state().last_uid == 1


def test_pass_time_limit_leaves_the_rest_for_later(connect, box):
    for number in range(3):
        box.add(samples.message(message_id=f"<m{number}@regie-fictive.test>"))
    ticks = iter([0, 0, 0, 500, 500, 500, 500, 500, 500])
    outcome, counts = run(connect, clock=lambda: next(ticks))
    assert outcome == "ok" and counts.emails == 1
    assert _state().last_uid == 1


def test_attachment_rules(connect, box):
    pdf = samples.bon_pdf()
    box.add(
        samples.message(
            ("bon.pdf", pdf, "application/pdf"),
            ("copie.pdf", pdf, "application/pdf"),
            ("photo.heic", samples.heic(), "image/heic"),
            ("archive.zip", b"PK\x03\x04" + b"\x00" * 30_000, "application/zip"),
            samples.png_logo(),
            inline=("image/png", files.image_bytes("PNG", (60, 30))),
        )
    )
    outcome, counts = run(connect)
    # Un seul bon : la photo illisible est dite sur lui, sans ligne à part (D-746).
    assert outcome == "ok" and counts.text() == "emails=1 bons=1 lignes=0"
    order = ReceivedOrder.objects.get()
    assert (order.original_name, order.problem) == ("bon.pdf", Problem.HEIC)
    assert order.left_out.startswith("Photo jointe illisible : demandez-la en JPEG.")


def test_only_an_unsupported_attachment_makes_a_line(connect, box):
    box.add(samples.message(("archive.zip", b"PK\x03\x04" + b"\x00" * 30_000, "application/zip")))
    run(connect)
    assert ReceivedOrder.objects.get().problem == Problem.UNSUPPORTED


def test_a_dropped_attachment_hides_nothing_of_the_text(connect, box):
    """R03-1 (D-746, remplace D-449) : une photo HEIC ou un type non lu n'est pas repris, mais le
    texte de l'e-mail est gardé, lu, et suffit pour « Créer l'intervention »."""
    box.add(samples.message(("photo.heic", samples.heic(), "image/heic"), body=MARKED_BODY))
    box.add(
        samples.message(
            ("archive.zip", b"PK\x03\x04" + b"\x00" * 30_000, "application/zip"),
            message_id="<zip@regie-fictive.test>",
            body=MARKED_BODY,
        )
    )
    run(connect)
    assert ReceivedOrder.objects.count() == 2
    for line in ReceivedOrder.objects.all():
        assert line.problem in (Problem.HEIC, Problem.UNSUPPORTED)
        assert (line.message_text, line.can_create) == (MARKED_BODY, True)
        assert line.proposed_contact_name == "M. Marqueur Fictif"
        assert line.left_out.endswith("Elle ne sera pas dans l'intervention.")


def test_more_than_ten_bons_in_one_email(connect, box):
    bons = [
        (f"bon-{index}.pdf", samples.bon_pdf(f"BT-{index:04d}"), "application/pdf")
        for index in range(11)
    ]
    box.add(samples.message(*bons, body=MARKED_BODY))
    outcome, counts = run(connect)
    assert outcome == "ok" and counts.text() == "emails=1 bons=10 lignes=1"
    assert ReceivedOrder.objects.filter(problem=Problem.TOO_MANY).count() == 1
    # Plusieurs bons : le texte est montré sur chacun et ne remplit rien (D-447, D-746).
    assert not ReceivedOrder.objects.exclude(proposed_contact_name="").exists()
    assert not ReceivedOrder.objects.exclude(message_text=MARKED_BODY).exists()


def test_the_text_fills_only_an_email_that_gives_one_bon(connect, box):
    """Deux PDF : le texte est montré sur chacun, sans rien remplir (D-447) ; un PDF et une photo
    HEIC, ou une carte de visite : un seul bon, le texte complète ce que le PDF n'écrit pas."""
    pdf = "application/pdf"
    box.add(
        samples.message(
            ("a.pdf", samples.bon_pdf("BT-0001"), pdf),
            ("b.pdf", samples.bon_pdf("BT-0002"), pdf),
            body=MARKED_BODY,
        )
    )
    box.add(
        samples.message(
            samples.pdf_attachment(),
            ("photo.heic", samples.heic(), "image/heic"),
            message_id="<heic@regie-fictive.test>",
            body=MARKED_BODY,
        )
    )
    box.add(
        samples.message(
            samples.pdf_attachment("seul.pdf", samples.bon_pdf("BT-0003")),
            ("carte.vcf", b"BEGIN:VCARD" + b" " * 20_000, "text/vcard"),
            message_id="<carte@regie-fictive.test>",
            body=MARKED_BODY,
        )
    )
    assert run(connect)[1].text() == "emails=3 bons=4 lignes=0"
    read = ReceivedOrder.objects.exclude(proposed_contact_name="").order_by("pk")
    assert list(read.values_list("original_name", "problem")) == [
        ("bon.pdf", Problem.HEIC),
        ("seul.pdf", ""),  # une carte de visite n'est pas une pièce à demander à nouveau
    ]
    assert not ReceivedOrder.objects.exclude(message_text=MARKED_BODY).exists()


def test_forwarded_email_gives_its_attachments(connect, box):
    inner = email.message_from_bytes(samples.message(samples.pdf_attachment()))
    outer = EmailMessage()
    outer["From"] = "secretariat@regie-fictive.test"
    outer["Subject"] = "TR: Bon de travail"
    outer["Message-ID"] = "<transfert@regie-fictive.test>"
    outer.set_content("Voir le message transféré.")
    outer.add_attachment(inner)
    box.add(outer.as_bytes(policy=email.policy.SMTP))
    assert run(connect)[1].orders == 1


def test_too_large_email_is_never_downloaded(connect, box):
    box.add(samples.message(samples.pdf_attachment()))
    box.announced[1] = 40 * 1024 * 1024
    outcome, counts = run(connect)
    assert outcome == "ok" and counts.lines == 1
    assert ReceivedOrder.objects.get().problem == Problem.MESSAGE_TOO_LARGE
    assert not [command for command in box.commands if "BODY.PEEK[]" in command]


def test_email_without_message_id_is_keyed_by_its_uid(connect, box):
    box.add(samples.message(message_id=None))
    box.add(samples.message(message_id=None))
    run(connect)
    keys = set(ReceivedOrder.objects.values_list("message_key", flat=True))
    assert len(keys) == 2


def test_check_connects_without_reading_or_noting(connect, box):
    box.add(samples.message())
    assert mailbox.check(SETTINGS, connect=connect) == "ok"
    assert not [command for command in box.commands if command.startswith("UID")]
    assert not MailboxState.objects.exists()
    box.password = "autre"
    assert mailbox.check(SETTINGS, connect=connect) == MailboxProblem.AUTH


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (ssl.SSLCertVerificationError("certificat fictif"), MailboxProblem.CERTIFICATE),
        (ConnectionRefusedError(), MailboxProblem.CONNECTION),
        (TimeoutError(), MailboxProblem.CONNECTION),
    ],
)
def test_connection_failures(error, problem):
    def connect(*args, **kwargs):
        raise error

    assert run(connect)[0] == problem
    assert mailbox.check(SETTINGS, connect=connect) == problem


def test_another_relève_running_changes_nothing(connect, box, monkeypatch):
    @contextlib.contextmanager
    def taken():
        yield False

    monkeypatch.setattr(mailbox, "advisory_lock", taken)
    box.add(samples.message())
    assert run(connect)[0] == "busy"
    assert not MailboxState.objects.exists() and not ReceivedOrder.objects.exists()


def test_advisory_lock_is_exclusive():
    other = connection.copy()
    try:
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [mailbox.LOCK_ID])
            assert cursor.fetchone()[0]
        with mailbox.advisory_lock() as got:
            assert not got
        with other.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [mailbox.LOCK_ID])
        with mailbox.advisory_lock() as got:
            assert got
    finally:
        other.close()


def test_disable_marks_the_relève_off():
    MailboxState.objects.create(id=1, enabled=True, address=fake_imap.USER)
    mailbox.disable()
    assert not _state().enabled


# En-têtes (R11) : décodés, nettoyés, jamais d'erreur sur un en-tête mal formé.


def _parsed(raw: bytes):
    return email.message_from_bytes(raw, policy=email.policy.compat32)


@pytest.mark.parametrize(
    ("raw", "subject"),
    [
        (b"Subject: =?utf-8?q?Bon_=C3=A9t=C3=A9?=\r\n\r\n", "Bon été"),
        (b"Subject: Bon \xc3\xa9t\xc3\xa9\r\n\r\n", "Bon été"),
        (b"Subject: Bon \xe9t\xe9\r\n\r\n", "Bon été"),
        (b"Subject: =?inconnu?q?Bon?=\r\n\r\n", "=?inconnu?q?Bon?="),
        (b"Subject: =?utf-8?b?Q?=\r\n\r\n", "=?utf-8?b?Q?="),
        (b"Subject: =?utf-8?q?=FF?=\r\n\r\n", "=?utf-8?q?=FF?="),
        (b"Subject: Bon\x1b[31m rouge\x07\r\n\r\n", "Bon [31m rouge"),
        (b"Subject: =?utf-8?q?A=0D=0ABcc=3A_x?=\r\n\r\n", "A Bcc: x"),
        ("Subject: Bon\u202e fdp.exe\r\n\r\n".encode(), "Bon fdp.exe"),
        (b"Subject: Bon de\r\n travail\r\n\r\n", "Bon de travail"),
    ],
    ids=[
        "rfc2047",
        "utf8-brut",
        "latin1-brut",
        "jeu-inconnu",
        "base64-casse",
        "octets-invalides",
        "controle",
        "crlf",
        "sens-force",
        "replie",
    ],
)
def test_subject_is_decoded_and_cleaned(raw, subject):
    assert mailbox.header_text(_parsed(raw), "Subject", 300) == subject


def test_sender_is_lowercased_and_checked():
    raw = b"From: =?utf-8?q?G=C3=A9rance?= <BONS@Regie-Fictive.TEST>\r\n\r\n"
    assert mailbox.sender_of(_parsed(raw)) == ("bons@regie-fictive.test", "Gérance")
    assert mailbox.sender_of(_parsed(b"From: pas une adresse\r\n\r\n"))[0] == ""
    assert mailbox.sender_of(_parsed(b"\r\n")) == ("", "")


def test_encoded_sender_name_never_changes_the_address():
    comma = b"From: =?utf-8?q?R=C3=A9gie_Fictive=2C_Gen=C3=A8ve?= <bons@regie-fictive.test>\r\n\r\n"
    assert mailbox.sender_of(_parsed(comma)) == ("bons@regie-fictive.test", "Régie Fictive, Genève")
    spoof = b"From: =?utf-8?q?x_=3Cdirection=40entreprise.test=3E?= <inconnu@ailleurs.test>\r\n\r\n"
    assert mailbox.sender_of(_parsed(spoof))[0] == "inconnu@ailleurs.test"
    raw = "From: Gérance Fictive <bons@regie-fictive.test>\r\n\r\n".encode()
    assert mailbox.sender_of(_parsed(raw)) == ("bons@regie-fictive.test", "Gérance Fictive")


def test_bad_date_is_unknown():
    assert mailbox.sent_at_of(_parsed(b"Date: demain matin\r\n\r\n")) is None
    naive = mailbox.sent_at_of(_parsed(b"Date: Fri, 18 Dec 2026 09:30:00 -0000\r\n\r\n"))
    assert naive is not None and naive.tzinfo is not None


@pytest.mark.parametrize(
    ("shift", "kept"),
    [(timedelta(hours=20), True), (timedelta(days=2), False), (-timedelta(days=3650), True)],
    ids=["horloge en avance", "trop loin", "dix ans"],
)
def test_a_sent_date_ahead_by_more_than_a_day_is_unknown(shift, kept):
    """D-553 : l'horloge de l'expéditeur peut être fausse."""
    sent = (timezone.now() + shift).replace(microsecond=0)
    found = mailbox.sent_at_of(_parsed(f"Date: {format_datetime(sent)}\r\n\r\n".encode()))
    assert found == (sent if kept else None)


@pytest.mark.parametrize("year", ["0101", "1970", "1998", "9999"])
@pytest.mark.parametrize("zone", ["+0000", "-2359", "+2359"])
def test_a_sent_date_from_another_age_is_unknown(year, zone):
    raw = f"Date: 31 Dec {year} 12:00:00 {zone}\r\n\r\n"
    assert mailbox.sent_at_of(_parsed(raw.encode())) is None


def test_an_email_with_an_implausible_date_gives_its_bon(connect, box, login_client, bureau):
    """Le bon arrive et sa fiche s'ouvre : « Date inconnue »."""
    raw = samples.message(samples.pdf_attachment())
    date = re.search(rb"\r\nDate: [^\r]+", raw).group()
    box.add(raw.replace(date, b"\r\nDate: Fri, 31 Dec 9999 23:59:00 -0100"))
    assert run(connect)[1].text() == "emails=1 bons=1 lignes=0"
    order = ReceivedOrder.objects.get()
    assert order.sent_at is None
    page = login_client(bureau).get(reverse("intake:detail", args=[order.pk]))
    assert page.status_code == 200 and "Date inconnue" in page.content.decode()


def test_long_header_is_cut():
    raw = b"Subject: " + b"a" * 5000 + b"\r\n\r\n"
    assert len(mailbox.header_text(_parsed(raw), "Subject", 300)) == 300


def test_deeply_nested_email_is_walked_with_a_bound():
    part = EmailMessage()
    part.set_content("fin")
    for _ in range(400):
        outer = EmailMessage()
        outer.make_mixed()
        outer.attach(part)
        part = outer
    assert mailbox.attachments_of(part) == []


# Commande du serveur (contracts/routes.md) : sortie sans texte, codes de sortie distincts.


def _env(monkeypatch, password=fake_imap.PASSWORD):
    given = ("imap.fictif.test", "", fake_imap.USER, password)
    values = dict(zip(mailbox.ENVIRONMENT, given, strict=True))
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def _command(*args):
    out = io.StringIO()
    code = 0
    try:
        call_command("intake_fetch", *args, stdout=out)
    except SystemExit as exit_:
        code = exit_.code
    return code, out.getvalue()


@pytest.fixture
def ssl_box(connect, monkeypatch):
    monkeypatch.setattr(mailbox.imaplib, "IMAP4_SSL", connect)


def test_command_without_configuration_is_off(monkeypatch):
    for name in mailbox.ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    assert _command() == (mailbox.OFF, "RESULT intake off : relève non configurée\n")


def test_command_prints_only_numbers(ssl_box, box, monkeypatch):
    _env(monkeypatch)
    box.add(samples.message(samples.pdf_attachment()))
    assert _command() == (0, "RESULT intake ok emails=1 bons=1 lignes=0\n")


def test_command_failure_exit_codes_hide_secrets(ssl_box, box, monkeypatch):
    _env(monkeypatch, password="mauvais-mot-de-passe")
    code, output = _command()
    assert code == mailbox.AUTH
    assert output == "RESULT intake auth emails=0 bons=0 lignes=0\n"
    assert _command("--check") == (mailbox.AUTH, "RESULT intake check auth\n")


def test_command_check_and_disable(ssl_box, monkeypatch):
    _env(monkeypatch)
    assert _command("--check") == (0, "RESULT intake check ok\n")
    assert not MailboxState.objects.exists()
    assert _command("--disable") == (0, "RESULT intake off\n")
    assert not _state().enabled


def test_command_hides_unexpected_errors(monkeypatch):
    _env(monkeypatch)

    def broken(settings):
        raise RuntimeError(f"erreur qui cite {settings.password}")

    monkeypatch.setattr(mailbox, "fetch", broken)
    assert _command() == (mailbox.OTHER, "RESULT intake other (RuntimeError)\n")


def test_variable_names_match_the_server_script():
    """Les noms vivent dans deux programmes (R6) : une divergence couperait la relève."""
    from tests.ops.fakes import load

    assert load("fildeau_ops", "fildeau.py").INTAKE_ENVIRONMENT == mailbox.ENVIRONMENT


def test_a_photo_pasted_in_the_text_is_kept(connect, box):
    """D-898 : collée dans le texte, la photo d'une fuite disparaissait sans un mot ; un petit logo
    de signature reste écarté (``test_attachment_rules``)."""
    box.add(samples.message(inline=("image/jpeg", samples.photo((800, 600)))))
    run(connect)
    assert ReceivedOrder.objects.get().has_file
