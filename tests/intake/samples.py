"""Bons et e-mails fictifs pour les tests des bons reçus (spec 009).

Régie, adresses, références et personnes inventées : aucune donnée réelle (AGENTS.md). Les PDF
sont produits par ReportLab au moment du test, jamais gardés dans Git.
"""

import email.policy
import io
import zlib
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

from tests import files

from .fake_imap import USER

REGIE = "Régie Fictive SA"
REGIE_EMAIL = "bons@regie-fictive.test"
REGIE_ADDRESS = "Chemin de la Gérance 1\n1001 Exempleville"
REFERENCE = "BT-2026-0042"
STREET, NUMBER, POSTAL_CODE, CITY = "Rue des Essais", "12", "1000", "Exempleville"
# Texte du corps des e-mails : il ne doit se retrouver nulle part dans la base.
BODY_MARK = "CORPS-DU-MESSAGE-JAMAIS-GARDE"
SENT = datetime(2026, 12, 18, 8, 30, tzinfo=UTC)


def text_pdf(*lines: str, pages: int = 1, encrypt=None) -> bytes:
    """PDF dont chaque page porte ces lignes ; sans ligne, une page sans texte (PDF scanné)."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1, encrypt=encrypt)
    for _ in range(pages):
        for index, line in enumerate(lines):
            pdf.drawString(72, 790 - 16 * index, line)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def bon_pdf(reference: str = REFERENCE, number: str = NUMBER) -> bytes:
    """Bon de travail fictif : en-tête de la régie (son adresse), puis l'immeuble concerné."""
    return text_pdf(
        REGIE,
        "Chemin de la Gérance 1, 1001 Exempleville",
        f"Bon de travail n° {reference}",
        f"Immeuble : {STREET} {number}, {POSTAL_CODE} {CITY}",
        "Travaux : fuite sous l'évier de la cuisine, appartement 3e étage.",
    )


def locked_pdf(user_password: str) -> bytes:
    return text_pdf(
        f"Bon de travail n° {REFERENCE}",
        encrypt=StandardEncryption(user_password, ownerPassword="proprietaire-fictif"),
    )


def bomb_pdf(size: int = 25_000_000) -> bytes:
    """PDF de quelques dizaines de ko dont le contenu se décompresse en ``size`` octets."""
    stream = zlib.compress(b"0 " * (size // 2), 9)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def photo(size=(400, 300), fmt="JPEG") -> bytes:
    """Photo fictive assez grande pour ne pas passer pour un logo de signature (15 ko)."""
    import random

    from PIL import Image

    noise = random.Random(9).randbytes(size[0] * size[1] * 3)
    buffer = io.BytesIO()
    Image.frombytes("RGB", size, noise).save(buffer, format=fmt, quality=90)
    return buffer.getvalue()


def heic() -> bytes:
    return b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 20_000


def message(
    *attachments: tuple[str, bytes, str],
    subject: str = f"Bon de travail {REFERENCE}",
    sender: str = f"Gérance Fictive <{REGIE_EMAIL}>",
    message_id: str | None = "<bon-0042@regie-fictive.test>",
    body: str = BODY_MARK,
    inline: tuple[str, bytes] | None = None,
) -> bytes:
    """E-mail fictif (CRLF) : corps texte, pièces jointes (nom, contenu, type MIME)."""
    mail = EmailMessage()
    mail["From"] = sender
    mail["To"] = USER
    mail["Subject"] = subject
    mail["Date"] = format_datetime(SENT)
    if message_id:
        mail["Message-ID"] = message_id
    mail.set_content(body)
    if inline:
        mail.add_alternative(f"<p>{body}</p><img src='cid:logo'>", subtype="html")
        maintype, subtype = inline[0].split("/")
        mail.get_payload()[1].add_related(inline[1], maintype, subtype, cid="<logo>")
    for name, content, declared in attachments:
        maintype, subtype = declared.split("/")
        mail.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    return mail.as_bytes(policy=email.policy.SMTP)


def pdf_attachment(name: str = "bon.pdf", content: bytes | None = None) -> tuple:
    return name, content if content is not None else bon_pdf(), "application/pdf"


def png_logo() -> tuple:
    return "logo.png", files.image_bytes("PNG", (40, 20)), "image/png"
