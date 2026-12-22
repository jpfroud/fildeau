"""Corps d'un e-mail reçu (spéc. 026 ; revue technique R1, R4, R5, R11, R14, R15).

Messages fictifs, relus comme la relève (``compat32``, D-172)."""

import email
import email.policy
import time
from email.message import EmailMessage

import pytest

from apps.intake import body
from apps.intake.mailbox import clean as header_clean
from apps.interventions.forms import RequestForm


def relu(message: EmailMessage):
    return email.message_from_bytes(message.as_bytes(), policy=email.policy.compat32)


def message(text: str = "Bonjour", subtype: str = "plain") -> EmailMessage:
    m = EmailMessage()
    m["From"] = "regie@example.test"
    m["Subject"] = "Bon fictif"
    m.set_content(text, subtype=subtype)
    return m


# Parties du corps (R1, R15) ----------------------------------------------------------------


def test_plain_text_before_html_in_an_alternative():
    m = message("Texte brut fictif")
    m.add_alternative("<p>HTML fictif</p>", subtype="html")
    text = body.body_of(relu(m))
    assert "Texte brut fictif" in text
    assert "HTML fictif" not in text


def test_html_only_is_brought_to_its_text():
    m = message(
        "<p>Fuite au salon</p><script>alert(1)</script><style>p { color: red }</style>", "html"
    )
    text = body.body_of(relu(m))
    assert "Fuite au salon" in text
    assert "alert" not in text and "color" not in text


def test_attached_text_vcard_and_calendar_are_never_body():
    m = message("Bonjour, fuite au 2e étage.")
    m.add_attachment(b"Note jointe fictive", maintype="text", subtype="plain", filename="note.txt")
    vcard = "BEGIN:VCARD\nFN:Expéditeur Fictif\nTEL:022 000 00 00\nEND:VCARD"
    m.add_attachment(vcard, subtype="vcard", disposition="inline")
    calendar = "BEGIN:VCALENDAR\nSUMMARY:Rendez-vous fictif\nEND:VCALENDAR"
    m.add_attachment(calendar, subtype="calendar", disposition="inline")
    text = body.body_of(relu(m))
    assert "fuite au 2e étage" in text
    for absent in ("Note jointe", "TEL:", "Expéditeur Fictif", "VCALENDAR", "Rendez-vous fictif"):
        assert absent not in text


def test_forwarded_html_message_behind_a_plain_note_is_body():
    inner = message("<p>Fuite chez Mme Exemple, 3e étage</p>", "html")
    m = message("Voir le message ci-dessous.")
    m.add_attachment(inner)
    text = body.body_of(relu(m))
    assert "Voir le message ci-dessous." in text
    assert "Fuite chez Mme Exemple, 3e étage" in text


def test_declared_charset_is_used():
    m = EmailMessage()
    m.set_content("Étage : 3e, fuite à l'évier", charset="iso-8859-1", cte="quoted-printable")
    assert "Étage : 3e, fuite à l'évier" in body.body_of(relu(m))


def test_one_rule_says_what_a_file_is():
    named = relu(message())
    named.add_header("Content-Disposition", "inline", filename="bon.txt")
    assert body.is_file_part(named)
    joined = relu(message())
    joined.add_header("Content-Disposition", "attachment")
    assert body.is_file_part(joined)
    pdf = EmailMessage()
    pdf.set_content(b"%PDF-1.4 fictif", maintype="application", subtype="pdf", disposition="inline")
    del pdf["Content-Disposition"]
    assert body.is_file_part(relu(pdf))
    assert not body.is_file_part(relu(message()))


def test_a_broken_message_gives_no_text():
    class Broken:
        def get_payload(self, *args, **kwargs):
            raise RuntimeError("piège")

    assert body.body_of(Broken()) == ""


# Caractères invisibles et texte gardé (R2, R5, R11) ----------------------------------------


def test_one_rule_for_invisible_characters():
    assert body.visible("a\u202eb\u200bc\x07d\ne\tf\ue000g") == "abc d\ne\tfg"
    assert header_clean("Bon\u202e fictif\n  du\x00jour", 40) == "Bon fictif du jour"


def test_kept_text_is_cleaned_line_by_line():
    assert body.clean("Ligne 1  \r\n\r\n\r\n\tLigne 2\x00\n\n") == ("Ligne 1\n\n Ligne 2", False)


def test_kept_text_is_cut_at_a_line_end():
    text, cut = body.clean(("x" * 99 + "\n") * 60)
    assert cut and len(text) <= body.KEPT and text.endswith("x")


def test_kept_text_without_line_end_is_cut_hard():
    assert body.clean("y" * 6000) == ("y" * body.KEPT, True)


def test_kept_length_is_the_request_description_length():
    assert RequestForm.base_fields["description"].max_length == body.KEPT


# Partie du message (R3) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Fuite au 2e.\n> ancien message\nLe 20.12.2026, Régie Fictive a écrit :\nPrécédent",
            "Fuite au 2e.",
        ),
        ("Fuite au salon.\n-- \nRégie Fictive\n022 000 00 00", "Fuite au salon."),
        (
            "Fuite au salon.\n\nMeilleures salutations\nRégie Fictive\nTél. 022 000 00 00",
            "Fuite au salon.",
        ),
        ("On Mon, Dec 21, 2026 Agency wrote:\nOld", ""),
    ],
)
def test_message_part_drops_quotes_and_signature(text, expected):
    assert body.message_part(text) == expected


def test_politeness_followed_by_a_long_text_is_kept():
    text = "Cordialement\n" + "\n".join(f"Ligne {n}" for n in range(9))
    assert body.message_part(text) == text


def test_forwarded_message_is_not_cut():
    text = "---------- Message transféré ---------\nDe : Régie Fictive\nFuite chez Mme Exemple"
    assert body.message_part(text) == text


def test_a_short_forwarded_message_is_not_taken_for_a_signature():
    """Revue GStack (I2) : une formule de politesse suivie d'un court message transféré ne le
    coupe pas (le téléphone et le problème du locataire y sont)."""
    text = (
        "Bonjour,\nMerci d'intervenir.\nCordialement\nGérance Fictive\n\n"
        "---------- Forwarded message ---------\nDe : Mme Exemple\nObjet : fuite\n"
        "Fuite sous l'évier, tél. 079 000 00 01"
    )
    assert body.message_part(text) == text


# HTML (R4, R14) --------------------------------------------------------------------------------


def test_html_blocks_become_lines_and_cells_are_separated():
    text = body.html_text("<p>A</p><p>B</p><table><tr><td>C</td><td>D</td></tr></table>&amp;")
    assert "A\n" in text and "C\tD" in text and text.rstrip().endswith("&")


def test_html_is_read_up_to_its_bound():
    assert len(body.html_text("<p>" + "a" * 600_000)) <= body.MAX_HTML


@pytest.mark.parametrize(
    "markup",
    [
        "<!--" + "a" * 499_996,
        "<" * 500_000,
        "&#" * 250_000,
        "<div>" * 100_000,
    ],
    ids=["commentaire-ouvert", "chevrons", "references", "imbrication"],
)
def test_pathological_html_is_read_in_bounded_time(markup):
    start = time.perf_counter()
    text = body.html_text(markup)
    assert isinstance(text, str)
    assert time.perf_counter() - start < 5
