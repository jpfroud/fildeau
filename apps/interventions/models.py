"""Demandes d'intervention (FR-021, FR-030, FR-047) et compteur annuel des numéros."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.uploads import EXTENSIONS, MEGABYTE
from apps.directory.models import Location, Person, Requester

MAX_ATTACHMENT_SIZE = 20 * MEGABYTE


class Priority(models.TextChoices):
    NORMAL = "normal", "Normale"
    URGENT = "urgent", "Urgente"


class Status(models.TextChoices):
    """Tous les états sont déclarés dès L1 ; les transitions arrivent avec leurs livraisons."""

    A_PLANIFIER = "a_planifier", "À planifier"
    PLANIFIEE = "planifiee", "Planifiée"
    EN_COURS = "en_cours", "En cours"
    TERMINEE = "terminee", "Terminée"
    A_POURSUIVRE = "a_poursuivre", "À poursuivre"
    FACTUREE = "facturee", "Facturée"
    NON_FACTURABLE = "non_facturable", "Non facturable"
    ANNULEE = "annulee", "Annulée"


class ContactRole(models.TextChoices):
    OCCUPANT = "occupant", "Occupant"
    CONCIERGE = "concierge", "Concierge"
    AUTRE = "autre", "Autre"


class InterventionCounter(models.Model):
    """Dernier numéro attribué dans l'année ; ligne verrouillée pendant l'attribution."""

    year = models.PositiveIntegerField("année", primary_key=True)
    last_number = models.PositiveIntegerField("dernier numéro", default=0)

    class Meta:
        verbose_name = "compteur des numéros"
        verbose_name_plural = "compteurs des numéros"

    def __str__(self) -> str:
        return f"{self.year} : {self.last_number}"


class Intervention(models.Model):
    number = models.CharField("numéro", max_length=20, unique=True, editable=False)
    requester = models.ForeignKey(
        Requester,
        verbose_name="demandeur",
        on_delete=models.PROTECT,
        related_name="requested_interventions+",
    )
    location = models.ForeignKey(
        Location, verbose_name="lieu", on_delete=models.PROTECT, related_name="interventions+"
    )
    onsite_contact = models.ForeignKey(
        Person,
        verbose_name="contact sur place",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="contact_interventions+",
    )
    onsite_contact_role = models.CharField(
        "rôle du contact", max_length=20, choices=ContactRole.choices, blank=True
    )
    invoice_recipient = models.ForeignKey(
        Requester,
        verbose_name="destinataire de la facture",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoiced_interventions+",
        help_text="Vide : la facture va au demandeur.",
    )
    work_order_ref = models.CharField("référence du bon", max_length=100, blank=True)
    description = models.TextField("description")
    priority = models.CharField(
        "priorité", max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        "statut", max_length=20, choices=Status.choices, default=Status.A_PLANIFIER
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créée par",
        on_delete=models.PROTECT,
        related_name="created_interventions+",
    )
    created_at = models.DateTimeField("créée le", default=timezone.now, db_index=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)
    version = models.PositiveIntegerField(
        "version", default=1, help_text="Augmentée à chaque modification (FR-047)."
    )

    class Meta:
        verbose_name = "intervention"
        verbose_name_plural = "interventions"
        constraints = [
            models.CheckConstraint(
                condition=Q(number__regex=r"^[0-9]{4}-[0-9]{4,}$"),
                name="interventions_intervention_number_format",
            ),
            models.CheckConstraint(
                condition=Q(priority__in=Priority.values),
                name="interventions_intervention_priority_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=Status.values),
                name="interventions_intervention_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(onsite_contact_role__in=["", *ContactRole.values]),
                name="interventions_intervention_contact_role_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.number

    @property
    def is_urgent(self) -> bool:
        return self.priority == Priority.URGENT

    @property
    def bill_to(self) -> Requester:
        """Destinataire de la facture : le demandeur par défaut (US2-3)."""
        return self.invoice_recipient or self.requester


class AttachmentKind(models.TextChoices):
    BON = "bon", "Bon de travail"
    PHOTO = "photo", "Photo"  # à partir de L3 (photos du terrain)
    DOCUMENT = "document", "Document"


class Attachment(models.Model):
    """Pièce jointe d'une intervention : PDF ou image de 20 Mo au plus (FR-026, D-026).

    Jamais supprimée : un retrait efface le fichier du disque et garde la ligne (FR-028).
    Servie seulement par la vue qui vérifie les droits (FR-027), jamais sous /media/.
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="attachments",
    )
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    content_type = models.CharField("type", max_length=30)
    size = models.PositiveIntegerField("taille (octets)")
    sha256 = models.CharField("empreinte SHA-256", max_length=64)
    kind = models.CharField("nature", max_length=10, choices=AttachmentKind.choices)
    visible_to_field = models.BooleanField(
        "visible par le technicien",
        help_text="Décochée par défaut pour le bon, cochée pour les autres documents (D-020).",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajoutée par",
        on_delete=models.PROTECT,
        related_name="uploaded_attachments+",
    )
    uploaded_at = models.DateTimeField("ajoutée le", default=timezone.now)
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_attachments+",
    )

    class Meta:
        verbose_name = "pièce jointe"
        verbose_name_plural = "pièces jointes"
        ordering = ["uploaded_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=AttachmentKind.values),
                name="interventions_attachment_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=sorted(EXTENSIONS)),
                name="interventions_attachment_content_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(size__gt=0) & Q(size__lte=MAX_ATTACHMENT_SIZE),
                name="interventions_attachment_size_valid",
            ),
            models.CheckConstraint(
                condition=Q(removed_at__isnull=True, removed_by__isnull=True)
                | Q(removed_at__isnull=False, removed_by__isnull=False),
                name="interventions_attachment_removal_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.original_name

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None

    @property
    def is_image(self) -> bool:
        return self.content_type.startswith("image/")
