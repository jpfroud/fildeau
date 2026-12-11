from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditEntry(models.Model):
    """Journal : qui, quand, quoi, avant et après. Jamais modifié ni supprimé par l'application.

    Ne contient jamais de mot de passe ni de secret.
    """

    at = models.DateTimeField("date", default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="auteur",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Vide pour une action système (commande, migration).",
    )
    action = models.CharField("action", max_length=64)
    object_type = models.CharField("type d'objet", max_length=50, blank=True)
    object_id = models.CharField("objet", max_length=64, blank=True)
    field = models.CharField("élément modifié", max_length=100, blank=True)
    old_value = models.TextField("avant", blank=True)
    new_value = models.TextField("après", blank=True)

    class Meta:
        verbose_name = "entrée de journal"
        verbose_name_plural = "journal"
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return f"{self.at:%Y-%m-%d %H:%M} {self.action}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Une entrée de journal n'est jamais modifiée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une entrée de journal n'est jamais supprimée.")
