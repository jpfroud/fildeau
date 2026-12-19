"""Données de la rubrique « Géolocalisation » (lot F12, data-model.md).

Les lieux du jour ne sont pas enregistrés : ils sont calculés depuis le planning à chaque
ouverture (research.md R6). Seules restent ici les conversions d'adresses (cache), les véhicules,
leurs alertes d'échéance, la dernière position du jour de chaque véhicule et le réglage de la
rubrique. Véhicules, alertes et réglage sont gardés ; positions et adresses s'effacent la nuit
(FR-034).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.directory import normalize

NAME_LENGTH = 60
PLATE_LENGTH = 12
TRACKER_LENGTH = 64
# Les 26 codes des cantons suisses (plaque « GE 123456 », FR-014).
CANTONS = (
    "AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
    "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH",
)  # fmt: skip
PLATE_PATTERN = rf"^({'|'.join(CANTONS)}) [0-9]{{1,6}}$"
# Identifiant d'un traceur : lettres, chiffres, « - », « _ », « . » et « : ».
TRACKER_PATTERN = r"^[A-Za-z0-9._:-]*$"
# Coordonnées au millionième de degré (environ 10 cm).
COORDINATE = {"max_digits": 9, "decimal_places": 6}


class VehicleQuerySet(models.QuerySet):
    def in_fleet(self):
        """Véhicules du parc : ni retirés, ni effacés (un véhicule n'est jamais effacé)."""
        return self.filter(retired_at__isnull=True)


class Vehicle(models.Model):
    """Véhicule de l'entreprise (FR-013 à FR-019). Retiré du parc, jamais effacé."""

    name = models.CharField("nom", max_length=NAME_LENGTH)
    plate = models.CharField("plaque", max_length=PLATE_LENGTH)
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="conducteur habituel",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    service_due = models.DateField("prochain service", null=True, blank=True)
    inspection_due = models.DateField("prochaine expertise", null=True, blank=True)
    # Lu et modifié par la Direction seulement (FR-013) ; jamais montré au Bureau.
    tracker_id = models.CharField(
        "identifiant du traceur", max_length=TRACKER_LENGTH, blank=True, default=""
    )
    retired_at = models.DateTimeField("retiré du parc le", null=True, blank=True)
    created_at = models.DateTimeField("ajouté le", default=timezone.now)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    objects = VehicleQuerySet.as_manager()

    class Meta:
        verbose_name = "véhicule"
        constraints = [
            models.UniqueConstraint(
                fields=["plate"],
                condition=Q(retired_at__isnull=True),
                name="fleet_vehicle_plate_in_fleet",
            ),
            models.UniqueConstraint(
                fields=["tracker_id"],
                condition=Q(retired_at__isnull=True) & ~Q(tracker_id=""),
                name="fleet_vehicle_tracker_in_fleet",
            ),
            models.CheckConstraint(
                condition=Q(plate__regex=PLATE_PATTERN), name="fleet_vehicle_plate_format"
            ),
            models.CheckConstraint(
                condition=Q(tracker_id__regex=TRACKER_PATTERN),
                name="fleet_vehicle_tracker_format",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.plate})"


class Deadline(models.TextChoices):
    SERVICE = "service", "service"
    INSPECTION = "inspection", "expertise"


class Stage(models.TextChoices):
    SOON = "soon", "Échéance proche"
    OVERDUE = "overdue", "Échéance dépassée"


class DeadlineNotice(models.Model):
    """Alerte d'échéance envoyée à la Direction : une par seuil et par date (FR-020, SC-007) ;
    une date reportée en appelle une autre (FR-021)."""

    vehicle = models.ForeignKey(
        Vehicle, verbose_name="véhicule", on_delete=models.PROTECT, related_name="notices"
    )
    deadline = models.CharField("échéance", max_length=10, choices=Deadline.choices)
    due = models.DateField("date de l'échéance")
    stage = models.CharField("seuil", max_length=10, choices=Stage.choices)
    created_at = models.DateTimeField("envoyée le", default=timezone.now)

    class Meta:
        verbose_name = "alerte d'échéance"
        constraints = [
            models.UniqueConstraint(
                fields=["vehicle", "deadline", "due", "stage"], name="fleet_notice_once"
            ),
            models.CheckConstraint(
                condition=Q(deadline__in=Deadline.values), name="fleet_notice_deadline_valid"
            ),
            models.CheckConstraint(
                condition=Q(stage__in=Stage.values), name="fleet_notice_stage_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_stage_display()} : {self.get_deadline_display()} le {self.due:%d.%m.%Y}"


class Country(models.TextChoices):
    SWITZERLAND = "CH", "Suisse"
    FRANCE = "FR", "France"


class Outcome(models.TextChoices):
    PLACED = "placed", "placée"
    NOT_FOUND = "not_found", "introuvable"
    FAILED = "failed", "en échec"


class GeocodedAddress(models.Model):
    """Adresse convertie en coordonnées (cache, research.md R5) : la clé est l'adresse normalisée
    d'un immeuble, jamais un nom ni un identifiant de Fildeau."""

    # Contrainte d'unicité simple, sans condition : l'écriture groupée s'y appuie (revue D3).
    key = models.CharField(
        "adresse normalisée", max_length=normalize.BUILDING_KEY_LENGTH, unique=True
    )
    country = models.CharField("pays", max_length=2, choices=Country.choices)
    outcome = models.CharField("résultat", max_length=10, choices=Outcome.choices)
    latitude = models.DecimalField("latitude", null=True, blank=True, **COORDINATE)
    longitude = models.DecimalField("longitude", null=True, blank=True, **COORDINATE)
    retry_after = models.DateTimeField("prochain essai", null=True, blank=True)
    converted_at = models.DateTimeField("dernier essai", default=timezone.now)
    last_used = models.DateField("dernier usage", default=timezone.localdate)

    class Meta:
        verbose_name = "adresse convertie"
        verbose_name_plural = "adresses converties"
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(outcome="placed", latitude__isnull=False, longitude__isnull=False)
                    | (~Q(outcome="placed") & Q(latitude__isnull=True, longitude__isnull=True))
                ),
                name="fleet_address_coordinates_when_placed",
            ),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True)
                | Q(latitude__gte=-90, latitude__lte=90, longitude__gte=-180, longitude__lte=180),
                name="fleet_address_on_earth",
            ),
            models.CheckConstraint(
                condition=Q(country__in=Country.values), name="fleet_address_country_valid"
            ),
            models.CheckConstraint(
                condition=Q(outcome__in=Outcome.values), name="fleet_address_outcome_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"Adresse convertie ({self.get_outcome_display()})"


class Position(models.Model):
    """Dernière position du jour d'un véhicule (D-318) : ni vitesse, ni cap, ni trajet ; effacée
    au bout de 30 jours (FR-027)."""

    vehicle = models.ForeignKey(
        Vehicle, verbose_name="véhicule", on_delete=models.PROTECT, related_name="positions"
    )
    day = models.DateField("jour")
    measured_at = models.DateTimeField("mesurée le")
    latitude = models.DecimalField("latitude", **COORDINATE)
    longitude = models.DecimalField("longitude", **COORDINATE)
    received_at = models.DateTimeField("reçue le", default=timezone.now)

    class Meta:
        verbose_name = "position"
        constraints = [
            models.UniqueConstraint(fields=["vehicle", "day"], name="fleet_position_one_per_day"),
            models.CheckConstraint(
                condition=Q(
                    latitude__gte=-90, latitude__lte=90, longitude__gte=-180, longitude__lte=180
                ),
                name="fleet_position_on_earth",
            ),
        ]

    def __str__(self) -> str:
        return f"Position du {self.day:%d.%m.%Y}"


class FleetSettings(models.Model):
    """Réglage de la rubrique : une seule ligne (identifiant 1), créée au premier geste de la
    Direction ou au premier contrôle des échéances, jamais à la lecture. La réception des
    positions exige la date de l'information écrite des employés et la confirmation du règlement
    (D-311)."""

    reception_on = models.BooleanField("réception des positions activée", default=False)
    informed_on = models.DateField("information écrite des employés le", null=True, blank=True)
    rules_confirmed = models.BooleanField("règlement confirmé", default=False)
    changed_at = models.DateTimeField("dernière activation ou coupure", null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    deadlines_checked_at = models.DateTimeField(
        "dernier contrôle des échéances", null=True, blank=True
    )

    class Meta:
        verbose_name = "réglage de la géolocalisation"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="fleet_settings_single_row"),
            models.CheckConstraint(
                condition=Q(reception_on=False)
                | Q(informed_on__isnull=False, rules_confirmed=True),
                name="fleet_settings_reception_needs_information",
            ),
        ]

    def __str__(self) -> str:
        return "Réglage de la géolocalisation"

    @classmethod
    def load(cls) -> FleetSettings:
        """La ligne du réglage, ou ses valeurs par défaut sans l'enregistrer."""
        return cls.objects.filter(pk=1).first() or cls(pk=1)
