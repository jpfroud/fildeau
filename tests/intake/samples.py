"""Bons et e-mails fictifs pour les tests des bons reçus (spec 009).

Régie, adresses, références et personnes inventées : aucune donnée réelle (AGENTS.md). Les PDF
sont produits par ReportLab au moment du test, jamais gardés dans Git.
"""

import email.policy
import io
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

from apps.intake.body import html_text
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


def as_read(response) -> str:
    """La page telle qu'on la lit : ses espaces insécables comme les autres."""
    return response.content.decode().replace("&nbsp;", " ").replace("\u00a0", " ")


def paged_pdf(*pages) -> bytes:
    """PDF dont chaque page a ses propres lignes."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    for lines in pages:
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


# Corpus de la spéc. 026 : ce qu'il faut retaper (SC-001, SC-002) ---------------------------
# Personnes, numéros (plage fictive « 0xx 000 00 xx »), étages et problèmes inventés.
TENANT = "Mme Anne Exemple"
TENANT_PHONE = "079 000 00 01"
REGIE_PHONE = "022 000 00 09"
FLOOR = "3e"
PROBLEM = "Fuite sous l'évier de la cuisine, l'eau coule dans le meuble."
FULL_LINES = (
    REGIE,
    f"Chemin de la Gérance 1, 1001 Exempleville - Tél. {REGIE_PHONE}",
    f"Bon de travail n° {REFERENCE}",
    f"Immeuble : {STREET} {NUMBER}, {POSTAL_CODE} {CITY}",
    f"Locataire : {TENANT}, tél. {TENANT_PHONE}",
    f"Étage : {FLOOR}",
    f"Travaux : {PROBLEM}",
)


def full_pdf() -> bytes:
    """Bon PDF fictif avec texte : régie, référence, immeuble et les quatre informations."""
    return text_pdf(*FULL_LINES)


@dataclass(frozen=True)
class Written:
    """Un bon d'essai : texte du PDF et corps de l'e-mail, et ce qui doit en être proposé."""

    name: str
    text: str = ""
    body: str = ""
    contact: str = ""
    role: str = ""
    phone: str = ""
    floor: str = ""
    problem: str = ""


# E-mail en HTML seul (relu comme la relève : texte du HTML, sans style ni signature).
HTML_BODY = (
    "<html><head><style>p { margin: 0 }</style></head><body><p>Bonjour,</p>"
    "<table><tr><td>Locataire :</td><td>M. Luc Fictif</td></tr>"
    "<tr><td>Téléphone :</td><td>079 000 00 06</td></tr>"
    "<tr><td>Étage :</td><td>rez-de-chaussée</td></tr>"
    "<tr><td>Motif :</td><td>Écoulement bouché dans la salle de bains.</td></tr></table>"
    f"<p>Cordialement,<br>{REGIE}<br>{REGIE_PHONE}</p></body></html>"
)

# Écritures courantes des régies : chaque information écrite avec son mot est proposée.
READABLE = (
    Written(
        "pdf-locataire",
        text="\n".join(FULL_LINES),
        contact=TENANT,
        role="occupant",
        phone=TENANT_PHONE,
        floor=FLOOR,
        problem=PROBLEM,
    ),
    Written(
        "pdf-contact-sur-place",
        text=(
            "Ordre de travail BT-2026-0043\n"
            "Adresse : Avenue Fictive 5, 1000 Exempleville\n"
            "Contact sur place : M. Paul Fictif\n"
            "Natel : 079 000 00 03\n"
            "Appartement au 2e étage, porte de gauche\n"
            "Description du problème :\n"
            "Radiateur froid dans la chambre.\n"
            "Robinet thermostatique bloqué.\n"
            "\n"
            "Merci de prendre rendez-vous."
        ),
        contact="M. Paul Fictif",
        phone="079 000 00 03",
        floor="2e",
        problem="Radiateur froid dans la chambre.\nRobinet thermostatique bloqué.",
    ),
    Written(
        "e-mail-texte",
        body=(
            "Bonjour,\n\n"
            "Merci d'intervenir chez Mme Claire Exemple, 1er étage.\n"
            "Tél. locataire : 079 000 00 04 / 078 000 00 05\n"
            "Problème : chasse d'eau qui coule en continu.\n\n"
            "Meilleures salutations\n\n"
            f"{REGIE}\n"
            f"Tél. {REGIE_PHONE}"
        ),
        contact="Mme Claire Exemple",
        role="occupant",
        phone="079 000 00 04 / 078 000 00 05",
        floor="1er",
        problem="chasse d'eau qui coule en continu.",
    ),
    Written(
        "e-mail-html",
        body=html_text(HTML_BODY),
        contact="M. Luc Fictif",
        role="occupant",
        phone="079 000 00 06",
        floor="rez-de-chaussée",
        problem="Écoulement bouché dans la salle de bains.",
    ),
    Written(
        "reponse-citee",
        body=(
            "Bonjour,\n\n"
            "Le locataire, M. Marc Exemple (079 000 00 07), signale une fuite au 4e étage.\n"
            "Problème : fuite au plafond de la salle de bains.\n\n"
            f"Le 20.12.2026 à 10:00, {REGIE} a écrit :\n"
            "> Locataire : Mme Autre Personne\n"
            "> Tél. 079 000 00 99\n"
            "> 5e étage"
        ),
        contact="M. Marc Exemple",
        role="occupant",
        phone="079 000 00 07",
        floor="4e",
        problem="fuite au plafond de la salle de bains.",
    ),
    Written(
        "pdf-concierge",
        text=(
            "Bon de travail n° BT-2026-0044\n"
            "Immeuble : Rue des Essais 14, 1000 Exempleville\n"
            "Concierge : M. Jean Fictif, natel 079 000 00 08\n"
            "Lieu : chaufferie, Étage : sous-sol\n"
            "Dérangement : brûleur en panne, plus d'eau chaude."
        ),
        contact="M. Jean Fictif",
        role="concierge",
        phone="079 000 00 08",
        floor="sous-sol",
        problem="brûleur en panne, plus d'eau chaude.",
    ),
)

# Pièges : aucune valeur proposée qui n'est pas celle du locataire écrite dans le bon.
TRAPS = (
    Written(
        "deux-locataires",
        text=(
            f"Locataire : {TENANT}, tél. {TENANT_PHONE}\n"
            "Locataire : M. Paul Fictif, tél. 079 000 00 03\n"
            "Travaux : remplacer le mitigeur."
        ),
        problem="remplacer le mitigeur.",
    ),
    Written(
        "telephone-de-la-regie-seul",
        text=(
            f"{REGIE} - Tél. {REGIE_PHONE} - Fax 022 000 00 10\n"
            f"Bon de travail n° {REFERENCE}\n"
            f"Immeuble : {STREET} {NUMBER}, {POSTAL_CODE} {CITY}\n"
            "Tél. régie : 022 000 00 11"
        ),
    ),
    Written(
        "sous-sol-sans-etage",
        text="Locataire : M. Paul Fictif\nCave au sous-sol inondée, voir avec le rez.",
        contact="M. Paul Fictif",
        role="occupant",
    ),
    Written(
        "autre-langue",
        text=(
            "Mieter: Herr Max Muster, Tel. 079 000 00 11\n2. Stock links\n"
            "Problem: Wasserhahn tropft."
        ),
    ),
    Written(
        "deux-etages",
        text=f"Locataire : {TENANT}\nÉtage : 3e\nAppartement au 2e étage",
        contact=TENANT,
        role="occupant",
    ),
    Written(
        "mots-vides",
        text=(
            "Locataire : absent\n"
            "Contact sur place : voir avec la concierge\n"
            "Concierge : Mme Rose Fictif"
        ),
        contact="Mme Rose Fictif",
        role="concierge",
    ),
    Written(
        "trois-numeros",
        text=("Locataire : M. Paul Fictif, tél. 079 000 00 03, 078 000 00 12, 076 000 00 13"),
        contact="M. Paul Fictif",
        role="occupant",
    ),
)
