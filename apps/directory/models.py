"""Répertoire : demandeurs, immeubles, lieux, personnes et occupants successifs (FR-022, FR-023).

Un élément du répertoire lié à une intervention, un chantier, un document ou un occupant ne se
supprime jamais ; une fiche à laquelle rien ne se rattache, si (``removal.py``, D-784). Les clés
normalisées (D-023) sont recalculées à chaque enregistrement.
"""

import re

from django.db import models
from django.db.models import Case, F, Q, When

from . import normalize, ordering


def _with_keys(update_fields, sources, keys):
    """Ajoute les clés normalisées à un enregistrement partiel qui touche leurs sources."""
    if update_fields is None or not set(update_fields) & set(sources):
        return update_fields
    return {*update_fields, *keys}


class RequesterKind(models.TextChoices):
    REGIE = "regie", "Régie"
    PROPRIETAIRE = "proprietaire", "Propriétaire"
    PARTICULIER = "particulier", "Particulier"
    ADMINISTRATION = "administration", "Administration publique"


# Les régies et les administrations se rangent à leur nom entier, avant les autres (D-783).
OFFICES = Q(kind__in=[RequesterKind.REGIE, RequesterKind.ADMINISTRATION])


class RequesterQuerySet(models.QuerySet):
    def listed(self):
        """Les régies et les administrations d'abord ; puis les propriétaires et les particuliers,
        à leur nom de famille (R09-10, D-783)."""
        rank = Case(When(OFFICES, then=0), default=1)
        return self.order_by(rank, *ordering.names(whole=OFFICES))


class Requester(models.Model):
    """Demandeur ou destinataire de la facture."""

    kind = models.CharField("type", max_length=20, choices=RequesterKind.choices)
    name = models.CharField("nom", max_length=200)
    name_key = models.CharField(
        "nom normalisé", max_length=normalize.NAME_KEY_LENGTH, editable=False, db_index=True
    )
    phone = models.CharField("téléphone", max_length=50, blank=True)
    email = models.EmailField("e-mail", blank=True)
    address = models.TextField("adresse", blank=True)
    notes = models.TextField("notes", blank=True)

    objects = RequesterQuerySet.as_manager()

    class Meta:
        verbose_name = "demandeur"
        verbose_name_plural = "demandeurs"
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=RequesterKind.values),
                name="directory_requester_kind_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.name_key = normalize.name_key(self.name)
        kwargs["update_fields"] = _with_keys(kwargs.get("update_fields"), ["name"], ["name_key"])
        super().save(*args, **kwargs)


class BuildingQuerySet(models.QuerySet):
    def listed(self):
        """Par rue, puis par numéro : 1, 9, 10, 12, 12 bis (R09-11, D-783)."""
        return self.order_by(*ordering.addresses())


class Building(models.Model):
    """Immeuble, unique par adresse normalisée (FR-023)."""

    street = models.CharField("rue", max_length=200)
    number = models.CharField("numéro", max_length=20, blank=True)
    postal_code = models.CharField("NPA", max_length=5)
    city = models.CharField("localité", max_length=100)
    normalized_key = models.CharField(
        "adresse normalisée",
        max_length=normalize.BUILDING_KEY_LENGTH,
        unique=True,
        editable=False,
    )
    managing_agency = models.ForeignKey(
        Requester,
        verbose_name="régie",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="managed_buildings",
    )
    # Le concierge appartient à l'immeuble (demande A10, D-616) : écrit une fois, chaque
    # intervention de l'immeuble le montre ; il garde la fiche de cette personne (FR-053).
    concierge = models.ForeignKey(
        "Person",
        verbose_name="concierge",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="concierge_of",
    )

    objects = BuildingQuerySet.as_manager()

    class Meta:
        verbose_name = "immeuble"
        verbose_name_plural = "immeubles"
        constraints = [
            models.CheckConstraint(
                condition=Q(postal_code__regex=r"^[0-9]{4,5}$"),
                name="directory_building_postal_code_digits",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.street_line}, {self.postal_code} {self.city}"

    def save(self, *args, **kwargs):
        self.normalized_key = normalize.building_key(
            self.street, self.number, self.postal_code, self.city
        )
        kwargs["update_fields"] = _with_keys(
            kwargs.get("update_fields"),
            ["street", "number", "postal_code", "city"],
            ["normalized_key"],
        )
        super().save(*args, **kwargs)

    @property
    def street_line(self) -> str:
        return f"{self.street} {self.number}".strip()


class LocationKind(models.TextChoices):
    LOGEMENT = "logement", "Logement"
    PARTIE_COMMUNE = "partie_commune", "Partie commune"


# Emplacements proposés pour une partie commune ; tout autre emplacement reste possible (B-05).
COMMON_PLACES = (
    "Buanderie",
    "Cave",
    "Cage d'escalier",
    "Chaufferie",
    "Garage",
    "Local à vélos",
    "Local à poubelles",
    "Toiture",
    "Extérieurs",
)

# L'adresse seule, sans étage ni logement : une maison, un bon qui ne dit que la rue, une ligne
# reprise d'Excel (D-475, D-737). En base, une partie commune de ce nom, une seule par immeuble ;
# à l'écran, jamais : ``Location.place`` n'écrit rien et l'adresse suffit.
UNSPECIFIED = "Lieu non précisé"


class LocationQuerySet(models.QuerySet):
    """L'adresse seule (``UNSPECIFIED``), et tous les autres lieux, ceux qu'une liste montre."""

    @staticmethod
    def _address_only() -> Q:
        key = normalize.designation_key(UNSPECIFIED)
        return Q(kind=LocationKind.PARTIE_COMMUNE, designation_key=key)

    def unspecified(self):
        return self.filter(self._address_only())

    def named(self):
        return self.exclude(self._address_only())


class Location(models.Model):
    """Logement (étage, désignation) ou partie commune (emplacement) d'un immeuble."""

    building = models.ForeignKey(
        Building, verbose_name="immeuble", on_delete=models.PROTECT, related_name="locations"
    )
    kind = models.CharField(
        "nature", max_length=20, choices=LocationKind.choices, default=LocationKind.LOGEMENT
    )
    floor = models.CharField("étage", max_length=50, blank=True)
    designation = models.CharField("désignation", max_length=100, blank=True)
    floor_key = models.CharField(
        "étage normalisé", max_length=normalize.FLOOR_KEY_LENGTH, blank=True, editable=False
    )
    designation_key = models.CharField(
        "désignation normalisée",
        max_length=normalize.DESIGNATION_KEY_LENGTH,
        blank=True,
        editable=False,
    )

    objects = LocationQuerySet.as_manager()

    class Meta:
        verbose_name = "lieu"
        verbose_name_plural = "lieux"
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=LocationKind.values),
                name="directory_location_kind_valid",
            ),
            models.UniqueConstraint(
                fields=["building", "kind", "floor_key", "designation_key"],
                name="directory_location_unique",
            ),
            models.CheckConstraint(
                condition=~Q(kind=LocationKind.LOGEMENT)
                | ~Q(floor_key="")
                | ~Q(designation_key=""),
                name="directory_location_logement_identified",
            ),
            models.CheckConstraint(
                condition=~Q(kind=LocationKind.PARTIE_COMMUNE) | ~Q(designation_key=""),
                name="directory_location_common_part_placed",
            ),
        ]

    def __str__(self) -> str:
        place = self.place
        return f"{self.building} — {place}" if place else str(self.building)

    def save(self, *args, **kwargs):
        self.floor_key = normalize.floor_key(self.floor)
        self.designation_key = normalize.designation_key(self.designation)
        kwargs["update_fields"] = _with_keys(
            kwargs.get("update_fields"),
            ["floor", "designation"],
            ["floor_key", "designation_key"],
        )
        super().save(*args, **kwargs)

    @property
    def is_logement(self) -> bool:
        return self.kind == LocationKind.LOGEMENT

    @property
    def is_unspecified(self) -> bool:
        """L'adresse seule : ni étage, ni logement, ni emplacement."""
        written = normalize.designation_key(self.designation)
        return not self.is_logement and written == normalize.designation_key(UNSPECIFIED)

    @property
    def floor_label(self) -> str:
        """L'étage tel qu'on le dit (décision 31) : « étage 2 » pour « 2 », « 2e » ou « 2ème
        étage » ; un étage écrit en lettres reste tel quel (« rez », « sous-sol »)."""
        floor = self.floor.strip()
        key = normalize.floor_key(floor)
        return f"étage {key}" if re.fullmatch(r"-?\d+", key) else floor

    @property
    def place(self) -> str:
        """Le lieu dans l'immeuble, écrit pareil sur toutes les pages (décision 31) : « App. 21,
        étage 2 », « Logement Studio B, étage 2 », « App. 3, rez », « Partie commune : Cave ».
        « Logement » ne précède que ce qui ne commence pas par « App ». Vide pour une adresse
        seule (D-737) : qui l'écrit ne met alors ni virgule ni point médian."""
        if self.is_unspecified:
            return ""
        designation = self.designation.strip()
        details = ", ".join(part for part in (designation, self.floor_label) if part)
        if not self.is_logement:
            return f"Partie commune : {details}"
        if designation.lower().startswith("app"):
            return details
        return f"Logement {details}"

    @property
    def street_and_place(self) -> str:
        """La rue, puis le lieu, sur une ligne à choisir (constat R09-14) : « Chemin du Modèle 8,
        étage 3 », « Chemin du Modèle 8, Logement 31, étage 3 »."""
        place = self.place if self.designation.strip() else self.floor_label
        return ", ".join(part for part in (self.building.street_line, place) if part)


class PersonQuerySet(models.QuerySet):
    def listed(self):
        """Par nom de famille, puis par prénom (R09-10, D-783)."""
        return self.order_by(*ordering.names())


class Person(models.Model):
    """Occupant ou contact sur place. Coordonnées corrigeables ou effaçables (FR-053)."""

    name = models.CharField("nom", max_length=200)
    name_key = models.CharField(
        "nom normalisé", max_length=normalize.NAME_KEY_LENGTH, editable=False, db_index=True
    )
    phone = models.CharField("téléphone", max_length=50, blank=True)
    email = models.EmailField("e-mail", blank=True)
    notes = models.TextField("notes", blank=True)

    objects = PersonQuerySet.as_manager()

    class Meta:
        verbose_name = "personne"
        verbose_name_plural = "personnes"

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.name_key = normalize.name_key(self.name)
        kwargs["update_fields"] = _with_keys(kwargs.get("update_fields"), ["name"], ["name_key"])
        super().save(*args, **kwargs)


class OccupancyQuerySet(models.QuerySet):
    """Qui habite là, un jour donné : les dates seules le disent (constat R09-2, D-777).

        22.12.2026                 01.03.2027
        ── M. Nouveau ─────────────┤                 sorti le 01.03 : le 28.02 encore, le 01.03 non
                                   ├── Mme Future ──▶  entrée le 01.03 : le 28.02 pas encore

    Aucune autre lecture : une occupation sans date de sortie peut commencer dans trois mois
    (``tests/directory/test_occupant_of_the_day.py`` le vérifie dans tout le code)."""

    def on(self, day):
        """Entré ce jour-là au plus tard, pas encore sorti."""
        return self.during(day, day)

    def during(self, first, last):
        """Y habitait au moins un de ces jours, le premier et le dernier compris (D-794)."""
        still_there = Q(end_date__isnull=True) | Q(end_date__gt=first)
        return self.filter(still_there, start_date__lte=last)

    def entered(self, day):
        """Occupants du jour et anciens occupants."""
        return self.filter(start_date__lte=day)

    def upcoming(self, day):
        """Occupants annoncés, entrés plus tard."""
        return self.filter(start_date__gt=day)


class Occupancy(models.Model):
    """Occupation d'un logement ; au plus une sans date de sortie par logement (D-024). Le jour de
    la sortie est celui où le suivant entre."""

    location = models.ForeignKey(
        Location, verbose_name="logement", on_delete=models.PROTECT, related_name="occupancies"
    )
    person = models.ForeignKey(
        Person, verbose_name="occupant", on_delete=models.PROTECT, related_name="occupancies"
    )
    start_date = models.DateField("entrée")
    end_date = models.DateField("sortie", null=True, blank=True)

    objects = OccupancyQuerySet.as_manager()

    class Meta:
        verbose_name = "occupation"
        verbose_name_plural = "occupations"
        constraints = [
            models.UniqueConstraint(
                fields=["location"],
                condition=Q(end_date__isnull=True),
                name="directory_occupancy_one_current",
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="directory_occupancy_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.person} — {self.location}"
