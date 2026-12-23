"""Modèles de bexio (lot F13, data-model.md) : quatre tables, aucune colonne ailleurs.

Les identifiants de bexio sont des entiers ; ses numéros sont du texte. Chaque ligne qui désigne
un objet de bexio garde l'entreprise bexio (``company_id``) : relier une autre entreprise ne
réutilise jamais un lien ni un brouillon de la première.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class ConnectionState(models.TextChoices):
    CONNECTED = "connected", "Relié"
    RENEW = "renew", "Connexion à renouveler"


class Problem(models.TextChoices):
    """Sortes d'erreurs (research.md R6) : jamais un texte de bexio."""

    UNREACHABLE = "unreachable", "bexio ne répond pas"
    SLOW = "slow", "bexio répond trop lentement"
    MAINTENANCE = "maintenance", "bexio est en maintenance"
    RATE_LIMITED = "rate_limited", "Trop de demandes"
    FORBIDDEN = "forbidden", "Droit manquant dans bexio"
    REFUSED = "refused", "Demande refusée par bexio"
    UNREADABLE = "unreadable", "Réponse de bexio illisible"
    NOT_FOUND = "not_found", "Introuvable dans bexio"
    ERROR = "error", "Erreur de bexio"
    RENEW = "renew", "Connexion à renouveler"


class Connection(models.Model):
    """La connexion au compte bexio de l'entreprise : une ligne au plus (data-model.md).

    Seul ``apps/bexio/connection.py`` l'écrit (revue RV0) ; les jetons y sont scellés.
    """

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    state = models.CharField(max_length=20, choices=ConnectionState.choices)
    company_id = models.BigIntegerField()
    company_name = models.CharField(max_length=200, blank=True)
    bexio_user_id = models.BigIntegerField()
    connected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    connected_at = models.DateTimeField()
    access_token = models.TextField(blank=True)
    refresh_token = models.TextField(blank=True)
    access_expires_at = models.DateTimeField(null=True, blank=True)
    scopes = models.CharField(max_length=500, blank=True)
    paused_until = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_problem_at = models.DateTimeField(null=True, blank=True)
    last_problem = models.CharField(max_length=40, choices=Problem.choices, blank=True)
    labour_article_id = models.BigIntegerField(null=True, blank=True)
    labour_article_code = models.CharField(max_length=100, blank=True)
    labour_article_name = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(singleton=True), name="bexio_connection_singleton_true"
            ),
            models.CheckConstraint(
                condition=Q(state__in=ConnectionState.values), name="bexio_connection_state"
            ),
        ]

    def __str__(self):
        return f"Connexion bexio ({self.get_state_display()})"


class ContactLink(models.Model):
    """Un demandeur du répertoire relié à un contact bexio (US3, FR-010 à FR-014)."""

    requester = models.OneToOneField(
        "directory.Requester", on_delete=models.CASCADE, related_name="bexio_link"
    )
    company_id = models.BigIntegerField()
    contact_id = models.BigIntegerField()
    contact_nr = models.CharField(max_length=50, blank=True)
    contact_name = models.CharField(max_length=255, blank=True)
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    linked_at = models.DateTimeField()

    def __str__(self):
        return f"Contact bexio {self.contact_nr or self.contact_id}"


class DraftState(models.TextChoices):
    PENDING = "pending", "En préparation"
    DRAFT = "draft", "Brouillon"
    INVOICED = "invoiced", "Facturée"
    CANCELLED = "cancelled", "Annulée dans bexio"
    DELETED = "deleted", "Supprimée dans bexio"


OPEN_DRAFT_STATES = (DraftState.PENDING, DraftState.DRAFT, DraftState.INVOICED)


class DraftProblem(models.TextChoices):
    """Ce que la relecture signale (data-model.md, « Problèmes »)."""

    CANCELLED = "cancelled", "Facture annulée dans bexio"
    DELETED = "deleted", "Brouillon supprimé dans bexio"
    REVERTED = "reverted", "Facture remise en brouillon dans bexio"
    REFERENCE_DIFFERS = "reference_differs", "Référence différente du numéro bexio"
    REFERENCE_DUPLICATE = "reference_duplicate", "Numéro bexio déjà utilisé ailleurs"
    STATUS_DIFFERS = "status_differs", "Statut différent dans Fildeau"
    CONTACT_MISSING = "contact_missing", "Contact introuvable dans bexio"
    DUPLICATE = "duplicate", "Plusieurs factures de même référence"
    # Heures, matériel ou destinataire changés entre le brouillon et la facture (R21-3, D-840) :
    # le bureau le marque vu.
    MODIFIED = "modified", "Modifiée après le brouillon"


class Draft(models.Model):
    """Une facture préparée dans bexio pour une intervention ou un chantier (US2, US5)."""

    intervention = models.ForeignKey(
        "interventions.Intervention",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bexio_drafts",
    )
    worksite = models.ForeignKey(
        "worksites.Worksite",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="bexio_drafts",
    )
    attempt = models.PositiveIntegerField(default=1)
    api_reference = models.CharField(max_length=50, unique=True)
    company_id = models.BigIntegerField()
    state = models.CharField(max_length=20, choices=DraftState.choices)
    claimed_until = models.DateTimeField(null=True, blank=True)
    bexio_id = models.BigIntegerField(null=True, blank=True)
    document_nr = models.CharField(max_length=50, blank=True)
    contact_id = models.BigIntegerField(null=True, blank=True)
    prepared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    prepared_at = models.DateTimeField()
    sent = models.JSONField(default=dict, blank=True)
    bexio_status = models.PositiveIntegerField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    invoiced_at = models.DateTimeField(null=True, blank=True)
    problem = models.CharField(max_length=40, choices=DraftProblem.choices, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(intervention__isnull=False, worksite__isnull=True)
                    | Q(intervention__isnull=True, worksite__isnull=False)
                ),
                name="bexio_draft_one_object",
            ),
            models.CheckConstraint(
                condition=Q(state__in=DraftState.values), name="bexio_draft_state"
            ),
            models.CheckConstraint(condition=Q(attempt__gte=1), name="bexio_draft_attempt"),
            models.UniqueConstraint(
                fields=["intervention"],
                condition=Q(intervention__isnull=False, state__in=OPEN_DRAFT_STATES),
                name="bexio_draft_one_open_per_intervention",
            ),
            models.UniqueConstraint(
                fields=["worksite"],
                condition=Q(worksite__isnull=False, state__in=OPEN_DRAFT_STATES),
                name="bexio_draft_one_open_per_worksite",
            ),
        ]

    def __str__(self):
        return f"Brouillon bexio {self.document_nr or self.api_reference}"

    @property
    def in_progress(self) -> bool:
        """Un geste prépare ce brouillon en ce moment ; sinon, « en préparation » veut dire que
        bexio n'a pas répondu : à réessayer (R21-4)."""
        return (
            self.state == DraftState.PENDING
            and self.claimed_until is not None
            and self.claimed_until > timezone.now()
        )


class DepositOutcome(models.TextChoices):
    PAID = "paid", "Payée"
    PARTIAL = "partial", "Payée en partie"
    OPEN = "open", "En attente de paiement"
    CANCELLED = "cancelled", "Annulée"
    NOT_FOUND = "not_found", "Aucune facture de ce numéro"
    SEVERAL = "several", "Plusieurs factures de ce numéro"


class DepositCheck(models.Model):
    """Un acompte du chantier rapproché de bexio, en lecture seule (US7, D-383)."""

    deposit = models.OneToOneField(
        "worksites.Deposit", on_delete=models.CASCADE, related_name="bexio_check"
    )
    company_id = models.BigIntegerField()
    outcome = models.CharField(max_length=20, choices=DepositOutcome.choices)
    bexio_id = models.BigIntegerField(null=True, blank=True)
    amount_read = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    paid_on = models.DateField(null=True, blank=True)
    read_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(outcome__in=DepositOutcome.values), name="bexio_deposit_outcome"
            ),
        ]

    def __str__(self):
        return f"Rapprochement bexio ({self.get_outcome_display()})"
