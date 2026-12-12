"""Demandes d'intervention (FR-021, FR-030, FR-047) et compteur annuel des numéros."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.directory.models import Location, Person, Requester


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
