"""Mise en page du rapport PDF d'une intervention (US6-2, FR-049, D-052, D-055, ADR-0003).

Rendu seul, sans Django ni base : il reçoit un ``Report`` déjà rempli (``report.build``) et
rend les octets du PDF (A4, ReportLab). La police DejaVu Sans est embarquée : accents et
caractères suisses justes, sur le poste comme dans l'image. Tout texte saisi passe par
``_text`` : échappé, il est imprimé tel quel, jamais lu comme une balise du mini-langage des
paragraphes de ReportLab (aucune image, aucun lien, aucune police ne vient d'une saisie).
"""

import html
import io
import re
import threading
import unicodedata
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from apps.core.templatetags.texts import unbroken

FONTS = Path(__file__).resolve().parent / "fonts"
FONT = "DejaVuSans"
BOLD = "DejaVuSans-Bold"
pdfmetrics.registerFont(TTFont(FONT, str(FONTS / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont(BOLD, str(FONTS / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)
# Ces polices servent à tous les fils (gunicorn à fils) ; en écrivant un PDF, ReportLab lit le
# fichier de la police avec une position commune (TTFontFile._pos). Deux rapports écrits en même
# temps mêlaient ces lectures (IndexError, rapport faux) : un seul s'écrit à la fois (D-375).
_BUILD_LOCK = threading.Lock()

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 2 * cm
WIDTH = PAGE_WIDTH - 2 * MARGIN
LOGO_BOX = (4.5 * cm, 1.8 * cm)
# Deux photos par ligne, avec leur légende ; une photo garde ses proportions dans sa case.
PHOTO_BOX = (8.1 * cm, 6.4 * cm)
# Signature d'un passage (F1) : l'image du serveur (500 × 200 points) tient dans 6 × 2,4 cm.
SIGNATURE_BOX = (6 * cm, 2.4 * cm)
REPORT_CHANGED = "Modifié après le dernier passage."
REPORT_TAIL = 3  # lignes du compte rendu qui restent avec les signatures (R10-4)

GREY = colors.HexColor("#555555")
LINE = colors.HexColor("#B8B8B8")
SHADE = colors.HexColor("#EFEFEF")
BODY = ParagraphStyle("body", fontName=FONT, fontSize=10, leading=13.5)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.5, leading=11, textColor=GREY)
CAPTION = ParagraphStyle("caption", parent=SMALL, alignment=TA_CENTER)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9, leading=12)
CELL_RIGHT = ParagraphStyle("cell_right", parent=CELL, alignment=TA_RIGHT)
LABEL = ParagraphStyle("label", parent=CELL, fontName=BOLD)
LABEL_RIGHT = ParagraphStyle("label_right", parent=LABEL, alignment=TA_RIGHT)
COMPANY = ParagraphStyle("company", parent=BODY, fontName=BOLD, fontSize=12, leading=15)
TITLE = ParagraphStyle(
    "title", parent=BODY, fontName=BOLD, fontSize=16, leading=20, spaceBefore=6, spaceAfter=8
)
HEADING = ParagraphStyle(
    "heading", parent=BODY, fontName=BOLD, fontSize=12, leading=15, spaceBefore=9, spaceAfter=4
)
NONE = ParagraphStyle("none", parent=SMALL, spaceBefore=6)
TOTAL = ParagraphStyle("total", parent=BODY, spaceBefore=4)
TOTAL_ALL = ParagraphStyle("total_all", parent=TOTAL, fontName=BOLD)

# Caractères de contrôle (sauf tabulation et saut de ligne) : ni imprimables ni utiles.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# Caractères que la police embarquée sait dessiner (F1, revue T7) : un autre (idéogramme,
# émoji…) s'imprime « ? » au lieu d'un carré vide, dans un nom signé comme ailleurs.
GLYPHS = frozenset(pdfmetrics.getFont(FONT).face.charToGlyph) | {ord("\n")}
GRID = [
    ("FONTNAME", (0, 0), (-1, -1), FONT),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
    ("TOPPADDING", (0, 0), (-1, -1), 3),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
]
HEADER_ROW = [("BACKGROUND", (0, 0), (-1, 0), SHADE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, GREY)]


@dataclass(frozen=True)
class HoursRow:
    """Heures d'un intervenant un jour donné : ses plages (ou « — ») et leur durée."""

    day: str
    worker: str
    spans: str
    duration: str
    added_after: str = ""  # « Ajouté après la signature … », vide sinon (F1, FR-016, D-809)


@dataclass(frozen=True)
class Total:
    worker: str
    duration: str


@dataclass(frozen=True)
class MaterialRow:
    quantity: str
    unit: str
    label: str
    added_after: str = ""  # « Ajouté après la signature … », vide sinon (F1, FR-016, D-809)


@dataclass(frozen=True)
class Photo:
    """Photo réduite (JPEG) et ses dimensions en points d'image ; ``image`` vide : illisible."""

    caption: str
    image: bytes | None
    width: int
    height: int


@dataclass(frozen=True)
class Visit:
    """Un passage (F1, FR-026) : date et heure, issue, puis la signature (PNG) et le nom, ou la
    mention. Ni remarque, ni motif d'« À poursuivre », ni prix : il n'a pas de place pour eux."""

    recorded: str  # « 14.12.2026 à 10:30 »
    outcome: str  # « Travaux terminés » ou « Travaux à poursuivre »
    signer: str = ""
    signature: bytes | None = None
    width: int = 0
    height: int = 0
    mention: str = ""  # « Client absent », « Refus de signer », ou signature illisible
    correction: str = ""  # « Corrigé par le bureau après la signature, le … »


@dataclass(frozen=True)
class Report:
    """Ce que montre le rapport, déjà choisi : ni prix, ni facturation, ni coordonnées."""

    number: str
    produced_on: str
    title: str = ""  # l'objet, sinon le début de la description (F1, FR-027)
    company: str = ""
    logo: bytes | None = None
    status: str = ""
    requester: str = ""
    building: str = ""
    place: str = ""
    work_order_ref: str = ""
    appointment: str = ""
    workers: tuple[str, ...] = ()
    description: str = ""
    hours: tuple[HoursRow, ...] = ()
    hour_totals: tuple[Total, ...] = ()
    hours_total: str = ""
    counted: str = ""
    counted_workers: tuple[str, ...] = ()
    material: tuple[MaterialRow, ...] = ()
    report: str = ""
    photos: tuple[Photo, ...] = ()
    visits: tuple[Visit, ...] = ()
    report_changed: bool = False  # compte rendu modifié après le dernier passage (FR-016)


def _text(value: str) -> str:
    """Texte saisi prêt pour un paragraphe : échappé, normalisé, sauts de ligne gardés."""
    value = unicodedata.normalize("NFC", value or "")
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    value = "".join(char if ord(char) in GLYPHS else "?" for char in CONTROL.sub("", value))
    return html.escape(unbroken(value), quote=False).replace("\n", "<br/>")


def _paragraph(value: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(_text(value), style)


def _fitted(data: bytes, width: int, height: int, box: tuple[float, float]) -> Image:
    """Image qui tient dans sa case, proportions gardées, jamais agrandie (un point par pixel)."""
    scale = min(box[0] / width, box[1] / height, 1.0)
    return Image(io.BytesIO(data), width=width * scale, height=height * scale)


def _logo(report: Report) -> Image:
    width, height = ImageReader(io.BytesIO(report.logo)).getSize()
    logo = _fitted(report.logo, width, height, LOGO_BOX)
    logo.hAlign = "LEFT"
    return logo


def _header(report: Report) -> list:
    logo = _logo(report) if report.logo else None
    company = _paragraph(report.company, COMPANY) if report.company else None
    if logo is not None and company is not None:
        table = Table([[logo, company]], colWidths=[logo.drawWidth + 0.5 * cm, None])
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), FONT),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        table.hAlign = "LEFT"
        return [table]
    return [part for part in (logo, company) if part is not None]


def _details(report: Report) -> Table:
    rows = [
        ("État", report.status),
        ("Demandeur", report.requester),
        ("Lieu", "\n".join(part for part in (report.building, report.place) if part)),
    ]
    if report.work_order_ref:
        rows.append(("Référence du bon", report.work_order_ref))
    rows += [
        ("Rendez-vous", report.appointment or "Pas encore fixé"),
        ("Intervenants", ", ".join(report.workers) or "Aucun"),
    ]
    table = Table(
        [[_paragraph(label, LABEL), _paragraph(value, CELL)] for label, value in rows],
        colWidths=[4.2 * cm, WIDTH - 4.2 * cm],
    )
    table.setStyle(TableStyle(GRID))
    return table


def _section(title: str, *content) -> list:
    """Titre gardé avec le début de sa section (jamais seul en bas de page)."""
    first, *rest = content
    return [KeepTogether([_paragraph(title, HEADING), first]), *rest]


def _table(header, rows, widths, *, right=()) -> Table:
    data = [
        [
            _paragraph(text, LABEL_RIGHT if index in right else LABEL)
            for index, text in enumerate(header)
        ]
    ]
    data += [
        [_paragraph(text, CELL_RIGHT if index in right else CELL) for index, text in enumerate(row)]
        for row in rows
    ]
    # Une ligne plus haute qu'une page se coupe entre deux pages au lieu de faire échouer le
    # rapport (revue de sécurité de L6, B1 : beaucoup de plages d'heures le même jour).
    table = Table(data, colWidths=widths, repeatRows=1, splitInRow=1)
    table.setStyle(TableStyle(GRID + HEADER_ROW))
    return table


def _added(text: str, added_after: str) -> str:
    return f"{text}\n{added_after}" if added_after else text


def _hours(report: Report) -> list:
    if report.counted:
        # La durée comptée seule, celle de la facture (cahier de recette, V4).
        shown = []
        if report.counted_workers:
            shown.append(_paragraph(f"Intervenants : {', '.join(report.counted_workers)}"))
        shown.append(_paragraph(f"Durée : {report.counted}, trajet compris", TOTAL_ALL))
        return _section("Heures", *shown)
    if not report.hours:
        return _section("Heures", _paragraph("Aucune heure saisie."))
    table = _table(
        ("Jour", "Intervenant", "Heures", "Durée"),
        [
            (row.day, row.worker, _added(row.spans, row.added_after), row.duration)
            for row in report.hours
        ],
        [4.2 * cm, 4.6 * cm, 5.8 * cm, 2.4 * cm],
        right=(3,),
    )
    totals = [
        _paragraph(f"Total {total.worker} : {total.duration}", TOTAL)
        for total in report.hour_totals
    ]
    totals.append(_paragraph(f"Total : {report.hours_total}", TOTAL_ALL))
    return _section("Heures", table, *totals)


def _material(report: Report) -> list:
    if not report.material:
        return _section("Matériel", _paragraph("Aucun matériel."))
    table = _table(
        ("Quantité", "Unité", "Libellé"),
        [(row.quantity, row.unit, _added(row.label, row.added_after)) for row in report.material],
        [2.4 * cm, 2.6 * cm, WIDTH - 5 * cm],
        right=(0,),
    )
    return _section("Matériel", table)


def _photo_cell(photo: Photo) -> list:
    caption = _paragraph(photo.caption, CAPTION)
    if photo.image is None:
        return [caption, _paragraph("Photo illisible : à ouvrir depuis la fiche.", CAPTION)]
    return [_fitted(photo.image, photo.width, photo.height, PHOTO_BOX), Spacer(1, 2), caption]


PHOTO_ROW = TableStyle(
    [
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]
)


def _photo_rows(report: Report) -> list:
    """Deux photos par ligne ; chaque ligne est un bloc : une photo n'est jamais coupée."""
    cells = [_photo_cell(photo) for photo in report.photos]
    if len(cells) % 2:
        cells.append("")
    rows = []
    for index in range(0, len(cells), 2):
        row = Table([cells[index : index + 2]], colWidths=[WIDTH / 2, WIDTH / 2])
        row.setStyle(PHOTO_ROW)
        rows.append(row)
    return rows


def _visit(visit: Visit) -> list:
    """Les lignes d'un passage, que ``_visits`` garde ensemble (jamais coupé entre deux pages)."""
    parts = [_paragraph(f"Passage du {visit.recorded} · {visit.outcome}", LABEL)]
    if visit.signature is not None:
        image = _fitted(visit.signature, visit.width, visit.height, SIGNATURE_BOX)
        image.hAlign = "LEFT"
        parts += [Spacer(1, 3), image, _paragraph(f"Signé par {visit.signer}", CELL)]
    else:
        parts.append(_paragraph(visit.mention, CELL))
    if visit.correction:
        parts.append(_paragraph(visit.correction, SMALL))
    return parts


def _work_report(report: Report) -> tuple[list, list]:
    """Compte rendu en deux parties : ce qui peut se couper, et sa fin, que les signatures
    suivent. Court, il reste entier ; long, il se coupe entre deux lignes, sans que cela se voie."""
    heading = _paragraph("Compte rendu", HEADING)
    body = _paragraph(report.report or "Pas de compte rendu.")
    end = [_paragraph(REPORT_CHANGED, SMALL)] if report.report_changed else []
    lines = round(body.wrap(WIDTH, PAGE_HEIGHT)[1] / BODY.leading)
    if lines <= REPORT_TAIL + 2:
        return [], [heading, body, *end]
    start, tail = body.split(WIDTH, (lines - REPORT_TAIL) * BODY.leading + 0.1)
    return [heading, start], [tail, *end]


def _closing(report: Report) -> list:
    """Compte rendu, photos, puis « Passages et signatures » (FR-026). La signature ne part jamais
    seule sur la feuille suivante (R10-4, D-818) : le titre et le premier passage restent avec ce
    qui les précède, la dernière rangée de photos, ou la fin du compte rendu sans photo.

    Chaque bloc est à plat : ReportLab dit toujours trop haut un bloc gardé ensemble placé dans un
    autre, et la section partait sur une nouvelle page même quand elle tenait sur la page en
    cours."""
    start, end = _work_report(report)
    story = [KeepTogether(start)] if start else []
    photos = _paragraph("Photos", HEADING)
    if report.photos:
        story.append(KeepTogether(end))
        *rows, last = _photo_rows(report)
        if rows:
            story += [KeepTogether([photos, rows[0]]), *rows[1:]]
        end = [last] if rows else [photos, last]
    else:
        # Une ligne, sans titre : un petit travail sans photo tient sur une feuille (R10-4).
        end.append(_paragraph("Aucune photo.", NONE))
    first, *others = [_visit(visit) for visit in report.visits] or [[]]
    if first:
        end += [_paragraph("Passages et signatures", HEADING), *first]
    return [*story, KeepTogether(end), *(KeepTogether([Spacer(1, 8), *parts]) for parts in others)]


def _story(report: Report) -> list:
    title = f"Rapport d'intervention {report.number}"
    if report.title:
        title = f"{title} · {report.title}"
    return [
        *_header(report),
        _paragraph(title, TITLE),
        _details(report),
        *_section("Description", _paragraph(report.description)),
        *_hours(report),
        *_material(report),
        *_closing(report),
    ]


class _NumberedCanvas(Canvas):
    """Pied de chaque page, avec « page x sur y » : les pages sont numérotées à la fin."""

    def __init__(self, *args, footer: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._footer = footer
        self._pages: list[dict] = []

    def showPage(self):  # nom imposé par ReportLab
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for number, state in enumerate(self._pages, start=1):
            self.__dict__.update(state)
            self.setFont(FONT, 8)
            self.setFillColor(GREY)
            self.drawString(MARGIN, 1.2 * cm, self._footer)
            self.drawRightString(PAGE_WIDTH - MARGIN, 1.2 * cm, f"page {number} sur {total}")
            super().showPage()
        super().save()


def render(report: Report) -> bytes:
    """Octets du rapport PDF ; les propriétés du document ne nomment aucune personne."""
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=1.3 * cm,
        bottomMargin=1.6 * cm,
        title=f"Rapport d'intervention {report.number}",
        author=report.company or "Fildeau",
        creator="Fildeau",
        lang="fr-CH",
        initialFontName=FONT,
    )
    footer = f"Rapport établi le {report.produced_on} · Intervention {report.number}"
    with _BUILD_LOCK:
        document.build(_story(report), canvasmaker=partial(_NumberedCanvas, footer=footer))
    return buffer.getvalue()
