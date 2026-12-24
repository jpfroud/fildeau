"""Dépôt et stocks (spécification 017, lot F9) : familles, articles, mouvements et réglage
(data-model.md).

Le stock d'un article ne change qu'avec un mouvement, sous le verrou de sa ligne (research.md
R2) : il est toujours égal à la somme de ses mouvements, stock de départ compris (FR-014). Rien
ne se supprime : un article s'archive (FR-007), un mouvement reste (FR-019). Aucun prix, aucun
fournisseur, aucune commande (D-106).
"""

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

MAX_FAMILY = 60
MAX_NAME = 120
MAX_UNIT = 20
MAX_LOCATION = 100
MAX_NOTE = 200
# Bornes de la ligne de matériel de la V1 : quantités et stocks (research.md R8, D-299). Le type
# des colonnes (9 chiffres, dont 2 après la virgule) les tient en base ; les services refusent
# avant d'écrire (« Cette quantité est trop grande. »).
LIMIT = Decimal("9999999.99")
DIGITS = 9
PLACES = 2
UNITS = ("pce", "m", "kg", "l", "boîte", "rouleau", "sac")


def _quantity(label: str, **options) -> models.DecimalField:
    return models.DecimalField(label, max_digits=DIGITS, decimal_places=PLACES, **options)


class Family(models.Model):
    """« Famille » : regroupe les articles (FR-001) ; se retire seulement vide."""

    name = models.CharField("nom", max_length=MAX_FAMILY)
    created_at = models.DateTimeField("créée le", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créée par",
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "famille"
        verbose_name_plural = "familles"
        constraints = [
            models.UniqueConstraint(Lower("name"), name="stock_family_name_unique"),
            models.CheckConstraint(condition=~Q(name=""), name="stock_family_name_given"),
        ]

    def __str__(self) -> str:
        return self.name


class Article(models.Model):
    """« Article » : ce que le dépôt garde, avec son stock et son seuil (FR-002) ; jamais de prix.

    ``version`` augmente à chaque modification, archivage ou réactivation, jamais à un
    mouvement : une prise ne fait pas refuser l'écran de modification (revue R3).
    """

    family = models.ForeignKey(
        Family, verbose_name="famille", on_delete=models.PROTECT, related_name="articles"
    )
    name = models.CharField("nom", max_length=MAX_NAME)
    unit = models.CharField("unité", max_length=MAX_UNIT)
    quantity = _quantity("stock", default=Decimal("0"))
    threshold = _quantity("seuil d'alerte", null=True, blank=True)
    location = models.CharField("emplacement", max_length=MAX_LOCATION, blank=True, default="")
    version = models.PositiveIntegerField("version", default=1)
    archived_at = models.DateTimeField("archivé le", null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="archivé par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("créé le", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créé par",
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "article"
        verbose_name_plural = "articles"
        indexes = [
            models.Index(fields=["archived_at", "family", "name"], name="stock_article_list_idx")
        ]
        constraints = [
            models.UniqueConstraint("family", Lower("name"), name="stock_article_name_unique"),
            models.CheckConstraint(condition=~Q(name=""), name="stock_article_name_given"),
            models.CheckConstraint(condition=~Q(unit=""), name="stock_article_unit_given"),
            models.CheckConstraint(
                condition=Q(threshold__isnull=True) | Q(threshold__gte=0),
                name="stock_article_threshold_positive",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="stock_article_version_positive"
            ),
            models.CheckConstraint(
                condition=Q(archived_at__isnull=True, archived_by__isnull=True)
                | Q(archived_at__isnull=False, archived_by__isnull=False),
                name="stock_article_archived_together",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    @property
    def is_negative(self) -> bool:
        """« Stock négatif » (data-model.md, états montrés)."""
        return self.quantity < 0

    @property
    def is_low(self) -> bool:
        """« À racheter » : seuil rempli, stock au seuil ou en dessous, sans être négatif."""
        return (
            not self.is_negative
            and self.threshold is not None
            and (self.quantity <= self.threshold)
        )

    @property
    def to_buy(self) -> Decimal:
        """Le moins à acheter, en nombre entier, pour quitter la liste « À racheter » (D-691) :
        repasser au-dessus du seuil ; sans seuil, un stock négatif revient à zéro."""
        if self.threshold is None:
            return max(-self.quantity, Decimal(0)).to_integral_value(ROUND_CEILING)
        return (self.threshold - self.quantity).to_integral_value(ROUND_FLOOR) + 1


class Kind(models.TextChoices):
    START = "start", "Stock de départ"
    TAKE = "take", "Prise"
    CANCEL = "cancel", "Prise annulée"
    ENTRY = "entry", "Entrée"
    COUNT = "count", "Inventaire"
    # L'article change d'unité : son stock est recompté dans la nouvelle (R51-5, D-693).
    UNIT = "unit", "Unité changée"


# Le stock y devient ce qui a été compté.
RECOUNTS = (Kind.COUNT, Kind.UNIT)


class Movement(models.Model):
    """« Mouvement » : tout ce qui change le stock d'un article (FR-011, FR-018, FR-019).

    ``quantity`` est signée (prise < 0 ; annulation et entrée > 0 ; stock de départ ≥ 0 ;
    inventaire : l'écart ; unité changée : l'écart des deux nombres, pour que le stock reste la
    somme des mouvements) et ``balance`` est le stock après le mouvement, dans ``unit``. La note
    d'une unité changée garde le stock d'avant (« 4 m »). Seules les prises ont un jeton, une
    intervention et sa ligne de matériel, ou un chantier ; seules les annulations visent une
    prise, une fois au plus.
    """

    article = models.ForeignKey(
        Article,
        verbose_name="article",
        on_delete=models.PROTECT,
        related_name="movements",
        db_index=False,  # couvert par stock_movement_article_idx
    )
    kind = models.CharField("type", max_length=10, choices=Kind.choices)
    quantity = _quantity("quantité")
    unit = models.CharField("unité", max_length=MAX_UNIT)
    balance = _quantity("stock après")
    note = models.CharField("note", max_length=MAX_NOTE, blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,  # couvert par stock_movement_actor_idx
    )
    created_at = models.DateTimeField("le", default=timezone.now)
    intervention = models.ForeignKey(
        "interventions.Intervention",
        verbose_name="intervention",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    material_line = models.ForeignKey(
        "interventions.MaterialLine",
        verbose_name="ligne de matériel",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,  # couvert par stock_movement_line_unique
    )
    worksite = models.ForeignKey(
        "worksites.Worksite",
        verbose_name="chantier",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,  # couvert par stock_movement_worksite_idx
    )
    token = models.UUIDField("jeton d'envoi", null=True, blank=True)
    cancels = models.ForeignKey(
        "self",
        verbose_name="prise annulée",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        db_index=False,  # couvert par stock_movement_cancels_unique
    )

    # « Prise annulée » qui a rendu cette prise au stock, posée par les listes (``queries``) ;
    # jamais enregistrée : la donnée est ``cancels``, sur l'annulation.
    cancellation = None

    class Meta:
        verbose_name = "mouvement"
        verbose_name_plural = "mouvements"
        indexes = [
            models.Index(F("article"), F("created_at").desc(), name="stock_movement_article_idx"),
            models.Index(F("created_at").desc(), name="stock_movement_recent_idx"),
            models.Index(
                F("actor"), F("kind"), F("created_at").desc(), name="stock_movement_actor_idx"
            ),
            models.Index(
                F("worksite"),
                F("created_at").desc(),
                condition=Q(worksite__isnull=False),
                name="stock_movement_worksite_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=Kind.values), name="stock_movement_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(kind=Kind.TAKE, quantity__lt=0)
                | Q(kind__in=(Kind.CANCEL, Kind.ENTRY), quantity__gt=0)
                | Q(kind=Kind.START, quantity__gte=0)
                | Q(kind__in=RECOUNTS),
                name="stock_movement_quantity_sign",
            ),
            # Stock de départ : le stock après est la quantité ; inventaire et unité changée :
            # la quantité comptée, jamais négative.
            models.CheckConstraint(
                condition=~Q(kind=Kind.START) | Q(balance=F("quantity")),
                name="stock_movement_start_balance",
            ),
            models.CheckConstraint(
                condition=~Q(kind__in=RECOUNTS) | Q(balance__gte=0),
                name="stock_movement_count_balance",
            ),
            models.CheckConstraint(condition=~Q(unit=""), name="stock_movement_unit_given"),
            models.CheckConstraint(
                condition=Q(note="") | Q(kind__in=(Kind.ENTRY, *RECOUNTS)),
                name="stock_movement_note_kinds",
            ),
            models.CheckConstraint(
                condition=Q(kind=Kind.TAKE)
                | Q(
                    token__isnull=True,
                    intervention__isnull=True,
                    material_line__isnull=True,
                    worksite__isnull=True,
                ),
                name="stock_movement_take_fields",
            ),
            models.CheckConstraint(
                condition=~Q(kind=Kind.TAKE) | Q(token__isnull=False),
                name="stock_movement_take_token",
            ),
            models.CheckConstraint(
                condition=Q(intervention__isnull=True, material_line__isnull=True)
                | Q(intervention__isnull=False, material_line__isnull=False),
                name="stock_movement_line_with_intervention",
            ),
            models.CheckConstraint(
                condition=Q(worksite__isnull=True) | Q(intervention__isnull=True),
                name="stock_movement_one_target",
            ),
            models.CheckConstraint(
                condition=Q(kind=Kind.CANCEL, cancels__isnull=False)
                | (~Q(kind=Kind.CANCEL) & Q(cancels__isnull=True)),
                name="stock_movement_cancel_target",
            ),
            models.UniqueConstraint(
                fields=["token"],
                condition=Q(token__isnull=False),
                name="stock_movement_token_unique",
            ),
            models.UniqueConstraint(
                fields=["material_line"],
                condition=Q(material_line__isnull=False),
                name="stock_movement_line_unique",
            ),
            models.UniqueConstraint(
                fields=["cancels"],
                condition=Q(cancels__isnull=False),
                name="stock_movement_cancels_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.quantity} {self.unit}"

    @property
    def about(self) -> Movement:
        """La prise dont une annulation parle : elle porte le chantier ou l'intervention, que
        l'annulation ne répète pas (contrainte ``stock_movement_take_fields``) ; sinon lui-même."""
        return self.cancels if self.cancels_id else self


class StockSettings(models.Model):
    """Réglage du dépôt (FR-023, D-293) : une seule ligne, créée à la première lecture."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    notify_each_take = models.BooleanField("prévenir la Direction à chaque prise", default=True)
    updated_at = models.DateTimeField("modifié le", null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="modifié par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "réglage du dépôt"
        verbose_name_plural = "réglages du dépôt"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="stock_settings_single_row"),
        ]

    def __str__(self) -> str:
        return "réglage du dépôt"

    @classmethod
    def load(cls) -> StockSettings:
        found, _ = cls.objects.get_or_create(pk=1)
        return found
