"""Heures (lot F6, spec 015, data-model.md) : heures supplémentaires notées, semaines validées,
demandes de correction.

Aucune journée n'est stockée : elle se calcule (``rules``, ``days``). Seul le relevé d'une
semaine validée est gardé, puisqu'il doit rester figé (D-261). Rien ne s'efface (B-77) :
retraits doux, réouvertures et demandes retirées restent, et chaque geste va au journal.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Mod
from django.db.models.lookups import Exact
from django.utils import timezone

# Heures supplémentaires notées : de 5 min à 12 h, par 5 min (data-model.md).
OVERTIME_STEP = 5
OVERTIME_MAX = 12 * 60
MAX_NOTE = 200
MAX_MESSAGE = 500


class Overtime(models.Model):
    """Heures supplémentaires notées pour une personne un jour donné (US4)."""

    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="overtime_entries",
    )
    day = models.DateField("jour")
    minutes = models.PositiveSmallIntegerField("durée (minutes)")
    worksite = models.ForeignKey(
        "worksites.Worksite",
        verbose_name="chantier",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    note = models.CharField("remarque", max_length=MAX_NOTE, blank=True, default="")
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="notées par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("notées le", default=timezone.now)
    removed_at = models.DateTimeField("retirées le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirées par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "heures supplémentaires"
        verbose_name_plural = "heures supplémentaires"
        ordering = ["day", "created_at", "pk"]
        indexes = [
            models.Index(fields=["worker", "day"], name="timesheets_overtime_worker_day"),
            models.Index(fields=["worksite", "day"], name="timesheets_overtime_site_day"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(minutes__gte=OVERTIME_STEP, minutes__lte=OVERTIME_MAX)
                & Exact(Mod(F("minutes"), OVERTIME_STEP), 0),
                name="timesheets_overtime_minutes_valid",
            ),
            models.CheckConstraint(
                condition=Q(removed_at__isnull=True, removed_by__isnull=True)
                | Q(removed_at__isnull=False, removed_by__isnull=False),
                name="timesheets_overtime_removed_pair",
            ),
        ]

    def __str__(self) -> str:
        return f"heures supplémentaires {self.pk}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


class WeekValidation(models.Model):
    """Semaine validée par la Direction : son relevé figé (D-261, D-266).

    Une seule validation active par personne et par semaine. La réouverture garde la ligne ;
    une nouvelle validation en crée une autre.
    """

    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="week_validations",
    )
    monday = models.DateField("lundi")
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="validée par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    validated_at = models.DateTimeField("validée le", default=timezone.now)
    snapshot = models.JSONField("relevé")
    reopened_at = models.DateTimeField("rouverte le", null=True, blank=True)
    reopened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="rouverte par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "semaine validée"
        verbose_name_plural = "semaines validées"
        ordering = ["monday", "validated_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["worker", "monday"],
                condition=Q(reopened_at__isnull=True),
                name="timesheets_one_active_validation",
            ),
            models.CheckConstraint(
                condition=Q(reopened_at__isnull=True, reopened_by__isnull=True)
                | Q(reopened_at__isnull=False, reopened_by__isnull=False),
                name="timesheets_weekvalidation_reopened_pair",
            ),
            models.CheckConstraint(
                condition=Q(monday__iso_week_day=1), name="timesheets_weekvalidation_monday"
            ),
        ]

    def __str__(self) -> str:
        return f"semaine validée {self.pk}"

    @property
    def is_active(self) -> bool:
        return self.reopened_at is None


class RequestStatus(models.TextChoices):
    PENDING = "pending", "En attente"
    WITHDRAWN = "withdrawn", "Retirée"
    ANSWERED = "answered", "Traitée"


class CorrectionRequest(models.Model):
    """Demande de correction d'un jour, de la personne vers la Direction (US5)."""

    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="hours_requests",
    )
    day = models.DateField("jour")
    message = models.CharField("message", max_length=MAX_MESSAGE)
    status = models.CharField(
        "état", max_length=10, choices=RequestStatus.choices, default=RequestStatus.PENDING
    )
    created_at = models.DateTimeField("envoyée le", default=timezone.now)
    withdrawn_at = models.DateTimeField("retirée le", null=True, blank=True)
    answered_at = models.DateTimeField("traitée le", null=True, blank=True)
    answered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="traitée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    answer = models.CharField("réponse", max_length=MAX_MESSAGE, blank=True, default="")

    class Meta:
        verbose_name = "demande de correction"
        verbose_name_plural = "demandes de correction"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["worker", "day"],
                condition=Q(status=RequestStatus.PENDING),
                name="timesheets_one_pending_request_per_day",
            ),
            models.CheckConstraint(
                condition=Q(status__in=RequestStatus.values),
                name="timesheets_correctionrequest_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=RequestStatus.PENDING)
                    & Q(withdrawn_at__isnull=True)
                    & Q(answered_at__isnull=True, answered_by__isnull=True)
                )
                | (
                    Q(status=RequestStatus.WITHDRAWN)
                    & Q(withdrawn_at__isnull=False)
                    & Q(answered_at__isnull=True, answered_by__isnull=True)
                )
                | (
                    Q(status=RequestStatus.ANSWERED)
                    & Q(withdrawn_at__isnull=True)
                    & Q(answered_at__isnull=False, answered_by__isnull=False)
                ),
                name="timesheets_correctionrequest_state_fields",
            ),
        ]

    def __str__(self) -> str:
        return f"demande de correction {self.pk}"

    @property
    def is_pending(self) -> bool:
        return self.status == RequestStatus.PENDING
