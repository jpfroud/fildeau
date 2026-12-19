"""Entretiens périodiques (spécification 014, lot F14) : l'entretien d'un lieu et ses échéances
servies (data-model.md).

Un entretien ne se supprime jamais : il s'arrête (FR-010). Chaque échéance servie a sa demande,
créée dans la même transaction par le service de la V1 (research.md R3, R4) ; l'unicité
``(rule, due_date)`` en base garantit une seule demande par échéance, même si la tâche
quotidienne tourne deux fois en même temps.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.directory.models import Location, Requester
from apps.interventions.models import MAX_SUBJECT, Intervention

MAX_EVERY = 999
MAX_LEAD_DAYS = 365
DEFAULT_LEAD_DAYS = 30


class Unit(models.TextChoices):
    DAY = "day", "jours"
    WEEK = "week", "semaines"
    MONTH = "month", "mois"
    YEAR = "year", "ans"


class State(models.TextChoices):
    ACTIVE = "active", "Actif"
    SUSPENDED = "suspended", "Suspendu"
    STOPPED = "stopped", "Arrêté"


class MaintenanceRule(models.Model):
    """« Entretien » : ce qu'il faut faire, où, pour qui, et à quel rythme (FR-001)."""

    location = models.ForeignKey(
        Location, verbose_name="lieu", on_delete=models.PROTECT, related_name="+"
    )
    requester = models.ForeignKey(
        Requester, verbose_name="demandeur", on_delete=models.PROTECT, related_name="+"
    )
    subject = models.CharField("objet", max_length=MAX_SUBJECT)
    description = models.TextField("description")
    every = models.PositiveSmallIntegerField("tous les")
    unit = models.CharField("unité", max_length=10, choices=Unit.choices)
    # Départ de la série (research.md R1) : toutes les échéances se calculent depuis lui.
    first_due = models.DateField("première échéance de la série")
    ends_on = models.DateField("fin", null=True, blank=True)
    lead_days = models.PositiveSmallIntegerField("délai d'avance", default=DEFAULT_LEAD_DAYS)
    usual_workers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenants habituels",
        blank=True,
        related_name="+",
    )
    state = models.CharField("état", max_length=10, choices=State.choices, default=State.ACTIVE)
    # Jour à partir duquel les échéances comptent (research.md R2) : enregistrement, reprise,
    # changement du rythme ou de la prochaine échéance ; jamais de rattrapage avant lui.
    counts_from = models.DateField("décompte depuis")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créé par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("créé le", default=timezone.now)
    updated_at = models.DateTimeField("modifié le", auto_now=True)
    version = models.PositiveIntegerField(
        "version", default=1, help_text="Augmentée à chaque enregistrement (comme FR-047)."
    )

    class Meta:
        verbose_name = "entretien"
        verbose_name_plural = "entretiens"
        indexes = [models.Index(fields=["state", "location"], name="maintenance_state_loc_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(every__gte=1, every__lte=MAX_EVERY),
                name="maintenance_rule_every_range",
            ),
            models.CheckConstraint(
                condition=Q(unit__in=Unit.values), name="maintenance_rule_unit_valid"
            ),
            models.CheckConstraint(
                condition=Q(state__in=State.values), name="maintenance_rule_state_valid"
            ),
            models.CheckConstraint(
                condition=Q(lead_days__gte=0, lead_days__lte=MAX_LEAD_DAYS),
                name="maintenance_rule_lead_range",
            ),
            models.CheckConstraint(
                condition=Q(ends_on__isnull=True) | Q(ends_on__gte=F("first_due")),
                name="maintenance_rule_ends_after_first_due",
            ),
            models.CheckConstraint(condition=~Q(subject=""), name="maintenance_rule_subject_given"),
            models.CheckConstraint(
                condition=~Q(description=""), name="maintenance_rule_description_given"
            ),
        ]

    def __str__(self) -> str:
        return f"Entretien n° {self.pk} : {self.subject}"

    @property
    def is_stopped(self) -> bool:
        return self.state == State.STOPPED


class Occurrence(models.Model):
    """« Échéance servie » : la demande créée pour une échéance d'un entretien (research.md R3)."""

    rule = models.ForeignKey(
        MaintenanceRule,
        verbose_name="entretien",
        on_delete=models.PROTECT,
        related_name="occurrences",
    )
    due_date = models.DateField("échéance")
    intervention = models.OneToOneField(
        Intervention, verbose_name="demande", on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField("créée le", default=timezone.now)

    class Meta:
        verbose_name = "échéance servie"
        verbose_name_plural = "échéances servies"
        constraints = [
            models.UniqueConstraint(
                fields=["rule", "due_date"], name="maintenance_occurrence_once_per_due"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.rule_id} : {self.due_date:%d.%m.%Y}"
