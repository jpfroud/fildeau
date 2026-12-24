from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.functional import cached_property

from .logo import RENDERING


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
        # Journal d'un objet (fiche d'une intervention) lu par l'index, même quand le journal
        # grossit (T1, D-155).
        indexes = [
            models.Index(fields=["object_type", "object_id", "at"], name="core_audit_object_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.at:%Y-%m-%d %H:%M} {self.action}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Une entrée de journal n'est jamais modifiée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une entrée de journal n'est jamais supprimée.")


class FormSubmission(models.Model):
    """Jeton d'envoi d'un formulaire, écrit dans la transaction de sa saisie (D-040, D-562).

    Lu et écrit par ``submissions.recorded_once``. Les formulaires d'une intervention ont le leur
    (``interventions.FieldSubmission``).
    """

    token = models.UUIDField("jeton", primary_key=True)
    path = models.CharField("adresse du formulaire", max_length=200)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="envoyé par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("reçu le", default=timezone.now)

    class Meta:
        verbose_name = "envoi d'un formulaire"
        verbose_name_plural = "envois des formulaires"

    def __str__(self) -> str:
        return str(self.token)


class SiteSettings(models.Model):
    """Réglages de l'entreprise (FR-052) : une seule ligne, identifiant 1.

    Créée au premier enregistrement de /reglages/, jamais à la lecture.
    """

    company_name = models.CharField("nom de l'entreprise", max_length=100)
    logo = models.FileField("logo", max_length=200, blank=True)
    # db_default : la version encore en service, qui ignore la colonne, crée la ligne sans elle.
    absences_tracked = models.BooleanField(
        "absences tenues dans Fildeau",
        default=False,
        db_default=False,
        help_text="La Direction confirme que les absences de l'équipe sont saisies (FR-016).",
    )
    # Recette P50-1 (D-788) : avant ce jour, aucune heure attendue ni semaine à valider. Vide
    # tant que la Direction ne l'a pas choisi dans « Horaires » : les heures partent alors de la
    # plus ancienne journée notée (``apps/timesheets/days.tracking_start``, rien ne disparaît).
    hours_since = models.DateField("heures suivies depuis le", null=True, blank=True)

    class Meta:
        verbose_name = "réglages"
        verbose_name_plural = "réglages"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="core_sitesettings_single_row"),
        ]

    def __str__(self) -> str:
        return self.company_name

    @property
    def logo_version(self) -> str:
        """Change avec chaque logo (nom généré) et avec le calcul qui le rend lisible : l'adresse
        du logo peut être gardée en cache."""
        if not self.logo:
            return ""
        return f"{self.logo.name.rsplit('/', 1)[-1].split('.', 1)[0][:12]}-{RENDERING}"

    @cached_property
    def logo_on_disk(self) -> bool:
        """Un logo est enregistré et son fichier existe (T1, D-153) : sinon le nom de
        l'entreprise s'affiche, jamais une image cassée."""
        if not self.logo:
            return False
        try:
            return self.logo.storage.exists(self.logo.name)
        except OSError, SuspiciousFileOperation:
            return False


class WorkingDay(models.Model):
    """Horaires de l'entreprise pour un jour de la semaine (FR-016, D-076).

    Les sept lignes sont créées au premier enregistrement des horaires ; avant, les horaires
    ne sont pas renseignés. Un jour sans aucune plage est fermé. Rien n'est prérempli.
    """

    weekday = models.PositiveSmallIntegerField(
        "jour de la semaine", primary_key=True, help_text="0 pour lundi, 6 pour dimanche."
    )
    morning_start = models.TimeField("début du matin", null=True, blank=True)
    morning_end = models.TimeField("fin du matin", null=True, blank=True)
    afternoon_start = models.TimeField("début de l'après-midi", null=True, blank=True)
    afternoon_end = models.TimeField("fin de l'après-midi", null=True, blank=True)

    class Meta:
        verbose_name = "horaires d'un jour"
        verbose_name_plural = "horaires de l'entreprise"
        ordering = ["weekday"]
        constraints = [
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6), name="core_workingday_weekday_valid"
            ),
            models.CheckConstraint(
                condition=Q(morning_start__isnull=True, morning_end__isnull=True)
                | Q(morning_start__isnull=False, morning_end__isnull=False)
                & Q(morning_start__lt=F("morning_end")),
                name="core_workingday_morning_valid",
            ),
            models.CheckConstraint(
                condition=Q(afternoon_start__isnull=True, afternoon_end__isnull=True)
                | Q(afternoon_start__isnull=False, afternoon_end__isnull=False)
                & Q(afternoon_start__lt=F("afternoon_end")),
                name="core_workingday_afternoon_valid",
            ),
            models.CheckConstraint(
                condition=Q(morning_end__isnull=True)
                | Q(afternoon_start__isnull=True)
                | Q(afternoon_start__gte=F("morning_end")),
                name="core_workingday_order_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"jour {self.weekday}"
