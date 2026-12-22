"""Documents de la rubrique « Documents » (lot F8, spec 016 ; data-model.md, D-280 à D-289).

Un document est rattaché à l'entreprise (aucun rattachement), à un immeuble, à un lieu
(logement ou partie commune) ou à une intervention ; jamais à un chantier : les plans,
documents et photos d'un chantier restent ceux du lot F5 (D-289). « Bureau seulement » par
défaut ; « montré à l'équipe » au choix du bureau, jamais s'il contient des prix (formulaire,
service et contrainte de la base, D-280). Un document retiré garde sa ligne et son journal ;
son fichier est effacé (FR-008, FR-027). Un tableur (.xlsx ou CSV, lot L5, rang 18, D-489)
reste au bureau et n'est jamais un plan (service et contraintes de la base).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.directory.models import Building, Location
from apps.interventions.models import Intervention

from .files import CONTENT_TYPES, IMAGES, SPREADSHEETS, VIDEOS

MAX_LABEL = 120
MAX_NAME = 120


class Nature(models.TextChoices):
    """Ce qu'est un fichier dans la liste réunie (data-model.md) ; « bon » : bon d'une
    pièce jointe de la V1."""

    DOCUMENT = "document", "Document"
    PLAN = "plan", "Plan"
    PHOTO = "photo", "Photo"
    VIDEO = "video", "Vidéo"
    BON = "bon", "Bon"


class Target(models.TextChoices):
    COMPANY = "company", "Notre entreprise"  # C-G12, décision 23
    BUILDING = "building", "Immeuble"
    LOCATION = "location", "Lieu"
    INTERVENTION = "intervention", "Intervention"


def _size_valid() -> Q:
    """Taille selon le type (D-286) : 20 Mo pour un PDF ou une image, 50 Mo pour une vidéo."""
    allowed = Q()
    for content_type, kind in CONTENT_TYPES.items():
        allowed |= Q(content_type=content_type, size__lte=kind.max_size)
    return Q(size__gt=0) & allowed


class Document(models.Model):
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=MAX_NAME)
    # 100 caractères : le type d'un classeur .xlsx en a 65 (rang 18 ; 30 avant).
    content_type = models.CharField("type", max_length=100)
    size = models.PositiveIntegerField("taille (octets)")
    sha256 = models.CharField("empreinte SHA-256", max_length=64)
    label = models.CharField("libellé", max_length=MAX_LABEL, blank=True)
    is_plan = models.BooleanField("c'est un plan", default=False)
    building = models.ForeignKey(
        Building,
        verbose_name="immeuble",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="library_documents+",
    )
    location = models.ForeignKey(
        Location,
        verbose_name="lieu",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="library_documents+",
    )
    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="library_documents+",
    )
    team_visible = models.BooleanField("montré à l'équipe", default=False)
    has_prices = models.BooleanField("contient des prix", default=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajouté par",
        on_delete=models.PROTECT,
        related_name="library_documents+",
    )
    uploaded_at = models.DateTimeField("ajouté le", default=timezone.now, db_index=True)
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_library_documents+",
    )

    class Meta:
        verbose_name = "document"
        verbose_name_plural = "documents"
        ordering = ["-uploaded_at", "-pk"]
        constraints = [
            # Au plus un rattachement ; aucun : l'entreprise (D-289 : jamais un chantier).
            models.CheckConstraint(
                condition=Q(building__isnull=True, location__isnull=True)
                | Q(building__isnull=True, intervention__isnull=True)
                | Q(location__isnull=True, intervention__isnull=True),
                name="documents_document_one_target",
            ),
            # Un document à prix n'est jamais montré à l'équipe (D-280, TM-060).
            models.CheckConstraint(
                condition=~Q(has_prices=True, team_visible=True),
                name="documents_document_prices_never_shown",
                violation_error_message=(
                    "Un document qui contient des prix n'est jamais montré à l'équipe."
                ),
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=sorted(CONTENT_TYPES)),
                name="documents_document_content_type_valid",
            ),
            models.CheckConstraint(condition=_size_valid(), name="documents_document_size_valid"),
            models.CheckConstraint(
                condition=~Q(is_plan=True, content_type__in=sorted(VIDEOS)),
                name="documents_document_plan_not_video",
            ),
            # Tableurs (D-489, TM-103) : jamais montrés à l'équipe, jamais un plan.
            models.CheckConstraint(
                condition=~Q(team_visible=True, content_type__in=sorted(SPREADSHEETS)),
                name="documents_document_spreadsheet_office_only",
            ),
            models.CheckConstraint(
                condition=~Q(is_plan=True, content_type__in=sorted(SPREADSHEETS)),
                name="documents_document_plan_not_spreadsheet",
            ),
            # Libellé vide, ou sans espace au début ni à la fin et sans retour à la ligne.
            models.CheckConstraint(
                condition=Q(label="")
                | (Q(label__regex=r"^\S") & Q(label__regex=r"\S$") & ~Q(label__regex="[\r\n]")),
                name="documents_document_label_valid",
            ),
            models.CheckConstraint(
                condition=Q(removed_at__isnull=True, removed_by__isnull=True)
                | Q(removed_at__isnull=False, removed_by__isnull=False),
                name="documents_document_removal_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def title(self) -> str:
        return self.label or self.original_name

    @property
    def is_video(self) -> bool:
        return self.content_type in VIDEOS

    @property
    def is_image(self) -> bool:
        return self.content_type in IMAGES

    @property
    def is_spreadsheet(self) -> bool:
        return self.content_type in SPREADSHEETS

    @property
    def nature(self) -> str:
        if self.is_video:
            return Nature.VIDEO
        if self.is_plan:
            return Nature.PLAN
        if self.is_image:
            return Nature.PHOTO
        return Nature.DOCUMENT

    @property
    def target_kind(self) -> str:
        if self.intervention_id:
            return Target.INTERVENTION
        if self.location_id:
            return Target.LOCATION
        if self.building_id:
            return Target.BUILDING
        return Target.COMPANY

    @property
    def target(self):
        """L'objet de rattachement, ou None pour l'entreprise."""
        return self.intervention or self.location or self.building

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None
