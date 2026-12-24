"""Passages signés (F1, D-191 à D-193) : récapitulatif, traits et image de la signature, marques.

Parcours d'un passage (``fieldwork.record_visit`` écrit ; ce module calcule et lit) :

    écran « Rapport d'intervention »
      build_summary ─► récapitulatif montré au client + empreinte de la partie attestée (R20)
      traits du doigt (JSON borné) ─► parse_strokes (lecture stricte, R4) ─► render (PNG)
    envoi, sous le verrou de l'intervention
      build_summary de nouveau : même empreinte ? ─► passage, image, lignes couvertes (R1)
                                  sinon ─► rien d'enregistré, nouveau récapitulatif
    lecture (fiche du bureau, PDF)
      Summary.from_json (seul lecteur du texte enregistré, R8) ; marques calculées (R13, R14)

Le récapitulatif ne contient jamais de prix, de facturation, de motif, de journal ni de
coordonnées de personnes (FR-006). Il est enregistré en texte JSON canonique exact (R17) : clés
triées, séparateurs sans espaces, quantités écrites en texte ; son SHA-256 va au journal.
"""

import hashlib
import io
import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import pairwise

from django.core.exceptions import ValidationError
from django.db.models import Value
from django.utils import timezone
from PIL import Image, ImageDraw

from . import day_hours
from .appointments import long_date
from .models import (
    MAX_SIGNATURE_BYTES,
    Attachment,
    AttachmentKind,
    MaterialLine,
    TimeEntry,
    Visit,
    VisitOutcome,
    duration_label,
)
from .planning import name_order
from .text import unit_text, used_label

VERSION = 1
OUTCOME_LINES = {
    VisitOutcome.TERMINEE: "Travaux terminés",
    VisitOutcome.A_POURSUIVRE: "Travaux à poursuivre",
    VisitOutcome.CONTINUE: "Travaux à continuer, comme prévu",
}

# Traits du doigt (D-192) : cadre de 1000 × 400, bornes de taille et de nombre (R4).
WIDTH, HEIGHT = 1000, 400
IMAGE_SIZE = (500, 200)
LINE_WIDTH = 6
MAX_STROKES_CHARS = 100_000
MAX_STROKES = 100
MAX_POINTS = 5_000
MIN_POINTS = 10
MIN_LENGTH = 100  # un dixième de la largeur du cadre
SIGNATURE_MISSING = "Faites signer le client dans le cadre, ou choisissez une autre preuve."
SIGNATURE_TOO_SHORT = "Signature trop courte : effacez-la, puis faites signer à nouveau."
SIGNATURE_UNREADABLE = (
    "La signature n'a pas pu être lue : effacez-la, puis faites signer à nouveau."
)


def canonical(data) -> str:
    """Texte JSON canonique : clés triées, séparateurs sans espaces, caractères tels quels."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256(data: str | bytes) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


# Récapitulatif ------------------------------------------------------------------------------


@dataclass(frozen=True)
class HoursRow:
    day: date
    worker: str
    start: str  # « 08:00 », vide pour une durée seule
    end: str
    minutes: int

    @property
    def label(self) -> str:
        """« lundi 14.12.2026, 08:00–10:30 (2 h 30) » ou « lundi 14.12.2026, 1 h 30 »."""
        hours = duration_label(self.minutes)
        if self.start:
            hours = f"{self.start}–{self.end} ({hours})"
        return f"{long_date(self.day)}, {hours}"

    def as_json(self) -> dict:
        return {
            "day": self.day.isoformat(),
            "worker": self.worker,
            "start": self.start,
            "end": self.end,
            "minutes": self.minutes,
        }


@dataclass(frozen=True)
class TotalRow:
    worker: str
    minutes: int

    @property
    def duration(self) -> str:
        return duration_label(self.minutes)


@dataclass(frozen=True)
class MaterialRow:
    quantity: str  # « 1,5 » : écrite en texte, jamais un nombre à virgule flottante (R17)
    unit: str
    label: str

    def __str__(self) -> str:
        return f"{self.quantity} {unit_text(self.quantity, self.unit)} · {self.label}"

    @property
    def used_label(self) -> str:
        """Ligne du rapport au téléphone (s1-09) : « Joint × 2 », comme le matériel noté."""
        return used_label(self.label, self.quantity, self.unit)


@dataclass(frozen=True)
class Covered:
    """Ce que le récapitulatif a compté, par identifiants (R1)."""

    hours: tuple[int, ...] = ()
    material: tuple[int, ...] = ()
    photos: tuple[int, ...] = ()


@dataclass(frozen=True)
class Summary:
    """Récapitulatif d'un passage : la partie attestée par le client et son contexte (D-193).

    Seul producteur et seul lecteur du texte enregistré (R8). L'issue et la date ne sont
    connues qu'à l'enregistrement (``recorded``).
    """

    number: str
    title: str
    address: str
    place: str
    workers: tuple[str, ...]
    hours: tuple[HoursRow, ...] = ()
    material: tuple[MaterialRow, ...] = ()
    photos: int = 0
    report: str = ""
    outcome: str = ""
    recorded_at: str = ""  # date et heure de Zurich, ISO 8601
    totals: tuple[TotalRow, ...] = field(init=False)

    def __post_init__(self):
        minutes: dict[str, int] = {}
        for row in self.hours:
            minutes[row.worker] = minutes.get(row.worker, 0) + row.minutes
        totals = tuple(TotalRow(worker, minutes[worker]) for worker in minutes)
        object.__setattr__(self, "totals", totals)

    @property
    def total_minutes(self) -> int:
        return sum(row.minutes for row in self.hours)

    @property
    def days(self) -> list:
        """Une ligne par jour et par personne, son total et ses morceaux en petit (recette
        R14-4, D-764) : pour l'écran seulement, l'attesté ne change pas."""
        return day_hours.group(
            (row.day, row.worker, row.start, row.end, row.minutes, row, None) for row in self.hours
        )

    @property
    def total(self) -> str:
        return duration_label(self.total_minutes) if self.total_minutes else "Aucune"

    @property
    def outcome_line(self) -> str:
        """« Travaux terminés » ou « Travaux à poursuivre » (FR-006) ; vide avant l'issue."""
        return OUTCOME_LINES.get(self.outcome, "")

    @property
    def recorded(self) -> datetime | None:
        return datetime.fromisoformat(self.recorded_at) if self.recorded_at else None

    def attested(self) -> dict:
        """Ce que le client atteste : heures, totaux, matériel, nombre de photos, compte rendu."""
        return {
            "hours": [row.as_json() for row in self.hours],
            "totals": [{"worker": row.worker, "minutes": row.minutes} for row in self.totals],
            "total_minutes": self.total_minutes,
            "material": [
                {"quantity": row.quantity, "unit": row.unit, "label": row.label}
                for row in self.material
            ],
            "photos": self.photos,
            "report": self.report,
        }

    def fingerprint(self) -> str:
        """Empreinte de la partie attestée seulement (R20) : l'objet ou une affectation changés
        pendant la signature ne la font pas refaire."""
        return sha256(canonical(self.attested()))

    def recorded_with(self, outcome: str, at: datetime) -> Summary:
        moment = timezone.localtime(at).isoformat(timespec="seconds")
        return Summary(
            number=self.number,
            title=self.title,
            address=self.address,
            place=self.place,
            workers=self.workers,
            hours=self.hours,
            material=self.material,
            photos=self.photos,
            report=self.report,
            outcome=outcome,
            recorded_at=moment,
        )

    def to_json(self) -> str:
        return canonical(
            {
                "version": VERSION,
                "number": self.number,
                "title": self.title,
                "address": self.address,
                "place": self.place,
                "workers": list(self.workers),
                "attested": self.attested(),
                "outcome": self.outcome,
                "recorded_at": self.recorded_at,
            }
        )

    @classmethod
    def from_json(cls, text: str) -> Summary:
        """Relit un récapitulatif enregistré ; une version inconnue est refusée (ValueError)."""
        data = json.loads(text)
        if data.get("version") != VERSION:
            raise ValueError(f"Récapitulatif de version inconnue : {data.get('version')!r}")
        attested = data["attested"]
        return cls(
            number=data["number"],
            title=data["title"],
            address=data["address"],
            place=data["place"],
            workers=tuple(data["workers"]),
            hours=tuple(
                HoursRow(
                    day=date.fromisoformat(row["day"]),
                    worker=row["worker"],
                    start=row["start"],
                    end=row["end"],
                    minutes=row["minutes"],
                )
                for row in attested["hours"]
            ),
            material=tuple(
                MaterialRow(row["quantity"], row["unit"], row["label"])
                for row in attested["material"]
            ),
            photos=attested["photos"],
            report=attested["report"],
            outcome=data["outcome"],
            recorded_at=data["recorded_at"],
        )


def build_summary(intervention) -> tuple[Summary, Covered]:
    """Récapitulatif du passage à venir et ce qu'il couvre (FR-005, R1, R15).

    Tout ce qu'aucun passage ne couvre encore : lignes d'heures et de matériel actives, photos
    actives visibles par le terrain ; le compte rendu entier. Une requête par table : appelé
    sous le verrou de l'intervention à l'enregistrement.
    """
    entries = sorted(
        TimeEntry.objects.filter(
            intervention=intervention, removed_at__isnull=True, visit__isnull=True
        ).select_related("worker"),
        key=lambda entry: (
            entry.day,
            name_order(entry.worker),
            entry.start_time is None,
            entry.start_time or datetime.min.time(),
            entry.pk,
        ),
    )
    lines = list(
        MaterialLine.objects.filter(
            intervention=intervention, removed_at__isnull=True, visit__isnull=True
        ).order_by("created_at", "pk")
    )
    photos = list(
        intervention.attachments.filter(
            kind=AttachmentKind.PHOTO,
            visible_to_field=True,
            removed_at__isnull=True,
            visit__isnull=True,
        ).values_list("pk", flat=True)
    )
    workers = sorted(
        (assignment.worker for assignment in intervention.assignments.select_related("worker")),
        key=name_order,
    )
    summary = Summary(
        number=intervention.number,
        # L'objet seul (FR-006, revue de sécurité F1) : la description, texte du bureau, peut
        # porter facturation ou coordonnées ; sans objet, l'écran montre le numéro.
        title=intervention.subject,
        address=str(intervention.location.building),
        place=intervention.location.place,
        workers=tuple(worker.display_name for worker in workers),
        hours=tuple(
            HoursRow(
                day=entry.day,
                worker=entry.worker.display_name,
                start=f"{entry.start_time:%H:%M}" if entry.start_time else "",
                end=f"{entry.end_time:%H:%M}" if entry.end_time else "",
                minutes=entry.minutes,
            )
            for entry in entries
        ),
        material=tuple(MaterialRow(line.quantity_display, line.unit, line.label) for line in lines),
        photos=len(photos),
        report=intervention.report,
    )
    covered = Covered(
        hours=tuple(entry.pk for entry in entries),
        material=tuple(line.pk for line in lines),
        photos=tuple(photos),
    )
    return summary, covered


def already_reported(intervention) -> dict[str, str]:
    """Photos et matériel que des passages déjà signés gardent (recette R19-1, D-762) : « Déjà
    dans le rapport du 24.12 : 1 photo. » ; rien sans passage. Le rapport d'une intervention
    rouverte ne montre que ce qu'aucun passage ne couvre (FR-005) : la phrase dit où est le
    reste, comme « depuis le dernier passage » pour les heures. Une lecture."""
    photos = (
        intervention.attachments.filter(
            kind=AttachmentKind.PHOTO,
            visible_to_field=True,
            removed_at__isnull=True,
            visit__isnull=False,
        )
        .annotate(what=Value("photos"))
        .values_list("what", "visit__recorded_at")
    )
    lines = (
        MaterialLine.objects.filter(
            intervention=intervention, removed_at__isnull=True, visit__isnull=False
        )
        .annotate(what=Value("material"))
        .values_list("what", "visit__recorded_at")
    )
    moments = {"photos": [], "material": []}
    for what, recorded_at in photos.union(lines, all=True):
        moments[what].append(recorded_at)
    return {
        "photos": _already(moments["photos"], "photo", "photos"),
        "material": _already(moments["material"], "ligne de matériel", "lignes de matériel"),
    }


def _already(moments, one: str, many: str) -> str:
    moments = list(moments)
    if not moments:
        return ""
    days = [f"du {day:%d.%m}" for day in sorted({timezone.localdate(at) for at in moments})]
    where = f"le rapport {days[0]}"
    if len(days) > 1:
        where = f"les rapports {', '.join(days[:-1])} et {days[-1]}"
    return f"Déjà dans {where} : {len(moments)} {one if len(moments) == 1 else many}."


# Traits et image de la signature ------------------------------------------------------------


def parse_strokes(raw: str) -> tuple[tuple[tuple[int, int], ...], ...]:
    """Traits normalisés reçus du téléphone, lus strictement (R4) ; ValidationError sinon.

    Une liste de 1 à 100 traits, chacun une liste de points ``[x, y]`` entiers dans le cadre
    (booléens refusés), 5000 points au plus ; trop court : moins de 10 points ou une longueur
    totale de moins d'un dixième de la largeur.
    """
    if not raw:
        raise ValidationError(SIGNATURE_MISSING)
    if len(raw) > MAX_STROKES_CHARS:
        raise ValidationError(SIGNATURE_UNREADABLE)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValidationError(SIGNATURE_UNREADABLE) from error
    if type(data) is not list or not data or len(data) > MAX_STROKES:
        raise ValidationError(SIGNATURE_UNREADABLE)
    strokes, count = [], 0
    for stroke in data:
        if type(stroke) is not list or not stroke:
            raise ValidationError(SIGNATURE_UNREADABLE)
        count += len(stroke)
        if count > MAX_POINTS:
            raise ValidationError(SIGNATURE_UNREADABLE)
        points = []
        for point in stroke:
            if type(point) is not list or len(point) != 2:
                raise ValidationError(SIGNATURE_UNREADABLE)
            x, y = point
            if type(x) is not int or type(y) is not int:
                raise ValidationError(SIGNATURE_UNREADABLE)
            if not (0 <= x <= WIDTH and 0 <= y <= HEIGHT):
                raise ValidationError(SIGNATURE_UNREADABLE)
            points.append((x, y))
        strokes.append(tuple(points))
    length = sum(math.dist(a, b) for stroke in strokes for a, b in pairwise(stroke))
    if count < MIN_POINTS or length < MIN_LENGTH:
        raise ValidationError(SIGNATURE_TOO_SHORT)
    return tuple(strokes)


def render(strokes) -> bytes:
    """Image de la signature dessinée par le serveur (D-192) : traits noirs sur fond blanc,
    1000 × 400 réduite à 500 × 200, PNG en niveaux de gris de quelques Ko (100 Ko au plus)."""
    image = Image.new("L", (WIDTH, HEIGHT), 255)
    draw = ImageDraw.Draw(image)
    radius = LINE_WIDTH // 2
    for stroke in strokes:
        if len(stroke) > 1:
            draw.line(stroke, fill=0, width=LINE_WIDTH, joint="curve")
        for x, y in (stroke[0], stroke[-1]):  # bouts arrondis, et un point seul visible
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=0)
    image = image.resize(IMAGE_SIZE, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    data = out.getvalue()
    if len(data) > MAX_SIGNATURE_BYTES:
        raise ValidationError(SIGNATURE_UNREADABLE)
    return data


# Marques calculées à la lecture -------------------------------------------------------------


@dataclass(frozen=True)
class Correction:
    """« Corrigé par le bureau après la signature » : le premier retrait d'une ligne couverte."""

    at: datetime
    by: object  # compte qui a retiré la ligne


def corrections(intervention) -> dict[int, Correction]:
    """Passages dont une ligne d'heures ou de matériel couverte a été retirée (R13), avec la
    date et l'auteur du premier retrait. Deux requêtes, quel que soit le nombre de passages."""
    found: dict[int, Correction] = {}
    for model in (TimeEntry, MaterialLine):
        removed = (
            model.objects.filter(
                intervention=intervention, visit__isnull=False, removed_at__isnull=False
            )
            .select_related("removed_by")
            .order_by("removed_at", "pk")
        )
        for line in removed:
            current = found.get(line.visit_id)
            if current is None or line.removed_at < current.at:
                found[line.visit_id] = Correction(line.removed_at, line.removed_by)
    return found


def after(last_visit) -> str:
    """Depuis quand une ligne est un ajout, comme le disent ses marques : « après la signature »
    si le dernier passage est signé (recette R60-1, D-809), sinon « après le dernier passage »
    (R14) ; vide sans passage."""
    if last_visit is None:
        return ""
    return "après la signature" if last_visit.is_signed else "après le dernier passage"


def photo_added_after(photo, last_visit) -> bool:
    """La même marque pour une photo du rapport (D-809). Sa date compte aussi : une photo que le
    bureau cachait au moment du passage, puis a montrée, n'est pas un ajout."""
    return (
        last_visit is not None
        and photo.kind == AttachmentKind.PHOTO
        and photo.visible_to_field
        and photo.visit_id is None
        and photo.removed_at is None
        and photo.uploaded_at >= last_visit.recorded_at
    )


@dataclass(frozen=True)
class Added:
    """Matériel et photos ajoutés depuis le dernier passage (D-809), pour qui fait la facture : le
    rapport signé ne les contient pas. Les heures n'y sont pas : la durée à facturer les compte."""

    after: str  # « après la signature »
    material: tuple[str, ...]  # « Siphon × 2 »
    photos: int

    @property
    def mark(self) -> str:
        return f"Ajouté {self.after}"

    @property
    def what(self) -> str:
        """« Siphon × 2, 1 photo »."""
        photos = f"{self.photos} photo{'s' if self.photos > 1 else ''}" if self.photos else ""
        return ", ".join((*self.material, *([photos] if photos else [])))

    @property
    def sentence(self) -> str:
        return f"{self.mark} : {self.what}."


def added_since(interventions) -> dict[int, Added]:
    """Ajouts depuis le dernier passage, par intervention qui en a ; trois requêtes au plus pour
    toute une page."""
    last = {}
    found = Visit.objects.filter(intervention__in=[item.pk for item in interventions])
    for visit in found.only("intervention_id", "recorded_at", "proof").order_by(
        "recorded_at", "pk"
    ):
        last[visit.intervention_id] = visit
    if not last:
        return {}
    open_lines = {"intervention__in": list(last), "visit__isnull": True, "removed_at__isnull": True}
    material, photos = {}, {}
    for line in MaterialLine.objects.filter(**open_lines).order_by("created_at", "pk"):
        material.setdefault(line.intervention_id, []).append(line.used_label)
    for photo in Attachment.objects.filter(kind=AttachmentKind.PHOTO, **open_lines):
        if photo_added_after(photo, last[photo.intervention_id]):
            photos[photo.intervention_id] = photos.get(photo.intervention_id, 0) + 1
    return {
        pk: Added(after(visit), tuple(material.get(pk, ())), photos.get(pk, 0))
        for pk, visit in last.items()
        if pk in material or pk in photos
    }


def added_after_last_visit(line, has_visits: bool) -> bool:
    """« Ajouté après le dernier passage » (R14) : ligne active qu'aucun passage ne couvre
    encore, dans une intervention qui en a au moins un."""
    return has_visits and line.visit_id is None and line.removed_at is None


def report_changed_after(last_visit, report: str) -> bool:
    """« Modifié après le dernier passage » (FR-016, revue de sécurité F1) : le compte rendu
    n'est plus le texte du récapitulatif signé du dernier passage. Sans passage, ou avec un
    récapitulatif d'une version inconnue : non."""
    if last_visit is None:
        return False
    try:
        return Summary.from_json(last_visit.summary).report != report
    except ValueError:
        return False
