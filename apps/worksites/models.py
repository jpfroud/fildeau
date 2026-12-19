"""Chantiers, étapes, photos, observations, plans et documents (spec 011, data-model.md).

Rien n'est supprimé par l'application (B-77) : une étape, une photo, une observation ou un
document se retire (``removed_at``) et reste en base ; seul le fichier d'une photo ou d'un
document retiré est effacé, après la validation, comme les pièces jointes. Dates, état et
avancement d'un chantier se calculent de ses étapes actives (``with_progress``) ; les règles
de l'état et du retard sont dans ``states`` (un seul juge, revue du plan R4).
"""

from django.conf import settings
from django.db import models
from django.db.models import Count, F, Max, Min, Q
from django.utils import timezone

from apps.core.uploads import EXTENSIONS
from apps.directory.models import Building, Requester
from apps.interventions.models import MAX_ATTACHMENT_SIZE

MAX_NAME = 120
MAX_LABEL = 120
MAX_REFERENCE = 50
MAX_OBSERVATION = 2000
MAX_ANNOUNCE_NOTE = 200
NUMBER_PATTERN = r"^CH-[0-9]{4}-[0-9]{3,}$"


def _removal_complete(model: str) -> models.CheckConstraint:
    """Retrait doux : la date et l'auteur ensemble, ou ni l'un ni l'autre."""
    return models.CheckConstraint(
        condition=Q(removed_at__isnull=True, removed_by__isnull=True)
        | Q(removed_at__isnull=False, removed_by__isnull=False),
        name=f"worksites_{model}_removal_complete",
    )


class WorksiteCounter(models.Model):
    """Dernier numéro de chantier attribué dans l'année ; ligne verrouillée à l'attribution."""

    year = models.PositiveIntegerField("année", primary_key=True)
    last_number = models.PositiveIntegerField("dernier numéro", default=0)

    class Meta:
        verbose_name = "compteur des chantiers"
        verbose_name_plural = "compteurs des chantiers"

    def __str__(self) -> str:
        return f"{self.year} : {self.last_number}"


class WorksiteQuerySet(models.QuerySet):
    def with_progress(self, today):
        """Dates, avancement et retard tirés des étapes actives, en une requête (D-226).

        ``steps_late`` : étapes non terminées dont la fin est passée (``end_date < today``) ;
        ``next_end`` : plus proche fin d'une étape non terminée (échéances).
        """
        active = Q(steps__removed_at__isnull=True)
        open_ = active & Q(steps__done_at__isnull=True)
        return self.annotate(
            steps_total=Count("steps", filter=active),
            steps_done=Count("steps", filter=active & Q(steps__done_at__isnull=False)),
            steps_late=Count("steps", filter=open_ & Q(steps__end_date__lt=today)),
            first_day=Min("steps__start_date", filter=active),
            last_day=Max("steps__end_date", filter=active),
            next_end=Min("steps__end_date", filter=open_),
            last_done_at=Max("steps__done_at", filter=active),
        )


class Worksite(models.Model):
    """Un chantier : du devis accepté à sa fin, étape par étape (FR-002)."""

    number = models.CharField("numéro", max_length=20, unique=True, editable=False)
    name = models.CharField("nom", max_length=MAX_NAME)
    requester = models.ForeignKey(
        Requester, verbose_name="client", on_delete=models.PROTECT, related_name="worksites+"
    )
    building = models.ForeignKey(
        Building, verbose_name="lieu", on_delete=models.PROTECT, related_name="worksites+"
    )
    # Réservés au bureau : jamais dans le contexte d'une page du terrain (D-221, D-228).
    quote_reference = models.CharField("référence du devis", max_length=MAX_REFERENCE, blank=True)
    quote_amount = models.DecimalField(
        "montant du devis (CHF)", max_digits=12, decimal_places=2, null=True, blank=True
    )
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="responsable",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="managed_worksites+",
    )
    team = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        verbose_name="équipe par défaut",
        blank=True,
        related_name="worksite_teams",
    )
    cover = models.ForeignKey(
        "Photo",
        verbose_name="photo du chantier",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    cancelled_at = models.DateTimeField("annulé le", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="annulé par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cancelled_worksites+",
    )
    invoice_reference = models.CharField(
        "référence de la facture", max_length=MAX_REFERENCE, blank=True
    )
    invoiced_at = models.DateTimeField("facture notée le", null=True, blank=True)
    invoiced_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="facture notée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoiced_worksites+",
    )
    created_at = models.DateTimeField("créé le", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créé par",
        on_delete=models.PROTECT,
        related_name="created_worksites+",
    )
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    objects = WorksiteQuerySet.as_manager()

    class Meta:
        verbose_name = "chantier"
        verbose_name_plural = "chantiers"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(number__regex=NUMBER_PATTERN), name="worksites_worksite_number_format"
            ),
            models.CheckConstraint(
                condition=Q(quote_amount__isnull=True) | Q(quote_amount__gte=0),
                name="worksites_worksite_quote_amount_positive",
                violation_error_message="Le montant du devis ne peut pas être négatif.",
            ),
            models.CheckConstraint(
                condition=Q(cancelled_at__isnull=True, cancelled_by__isnull=True)
                | Q(cancelled_at__isnull=False, cancelled_by__isnull=False),
                name="worksites_worksite_cancel_complete",
            ),
            models.CheckConstraint(
                condition=Q(
                    invoice_reference="", invoiced_at__isnull=True, invoiced_by__isnull=True
                )
                | (
                    ~Q(invoice_reference="")
                    & Q(invoiced_at__isnull=False, invoiced_by__isnull=False)
                ),
                name="worksites_worksite_invoice_complete",
            ),
            models.CheckConstraint(
                condition=Q(cancelled_at__isnull=True) | Q(invoice_reference=""),
                name="worksites_worksite_not_cancelled_and_invoiced",
                violation_error_message="Un chantier annulé n'a pas de référence de facture.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.number} {self.name}"

    @property
    def is_cancelled(self) -> bool:
        return self.cancelled_at is not None

    @property
    def is_invoiced(self) -> bool:
        return bool(self.invoice_reference)


class StepQuerySet(models.QuerySet):
    def active(self):
        """Étapes non retirées (le rang, l'avancement et le planning ne comptent qu'elles)."""
        return self.filter(removed_at__isnull=True)

    def in_order(self):
        """Ordre des étapes d'un chantier : par dates (FR-005), puis par création."""
        return self.order_by("start_date", "end_date", "pk")


class Step(models.Model):
    """Une étape datée d'un chantier, avec son équipe (FR-005)."""

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="steps"
    )
    label = models.CharField("libellé", max_length=MAX_LABEL)
    start_date = models.DateField("début")
    end_date = models.DateField("fin")
    team = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        verbose_name="équipe",
        blank=True,
        related_name="worksite_steps",
    )
    done_at = models.DateTimeField("terminée le", null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="terminée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="done_worksite_steps+",
    )
    # Date de fin déjà signalée à la Direction (D-223) : une notification par date de fin.
    late_notice_end = models.DateField("retard signalé pour la fin du", null=True, blank=True)
    # Dernière fin annoncée par un sous-traitant de l'équipe (lot F11, R7, D-309) : tout ou
    # rien ; l'historique des annonces est au journal (« worksite.step_announce »).
    announced_end = models.DateField("fin annoncée", null=True, blank=True)
    announced_note = models.CharField(
        "remarque de la fin annoncée",
        max_length=MAX_ANNOUNCE_NOTE,
        blank=True,
        default="",
        db_default="",
    )
    announced_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="fin annoncée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    announced_at = models.DateTimeField("fin annoncée le", null=True, blank=True)
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_steps+",
    )
    created_at = models.DateTimeField("créée le", default=timezone.now)

    objects = StepQuerySet.as_manager()

    class Meta:
        verbose_name = "étape"
        verbose_name_plural = "étapes"
        ordering = ["start_date", "end_date", "pk"]
        indexes = [
            models.Index(fields=["start_date", "end_date"], name="worksites_step_dates"),
            models.Index(
                fields=["end_date"],
                condition=Q(done_at__isnull=True, removed_at__isnull=True),
                name="worksites_step_open_end",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="worksites_step_dates_ordered",
                violation_error_message="La fin de l'étape ne peut pas précéder son début.",
            ),
            models.CheckConstraint(
                condition=Q(done_at__isnull=True, done_by__isnull=True)
                | Q(done_at__isnull=False, done_by__isnull=False),
                name="worksites_step_done_complete",
            ),
            _removal_complete("step"),
            models.CheckConstraint(
                condition=Q(removed_at__isnull=True) | Q(done_at__isnull=True),
                name="worksites_step_removed_not_done",
            ),
            models.CheckConstraint(
                condition=Q(
                    announced_end__isnull=True,
                    announced_by__isnull=True,
                    announced_at__isnull=True,
                    announced_note="",
                )
                | Q(
                    announced_end__isnull=False,
                    announced_by__isnull=False,
                    announced_at__isnull=False,
                ),
                name="worksites_step_announce_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.label

    @property
    def is_done(self) -> bool:
        return self.done_at is not None


class Observation(models.Model):
    """Texte écrit (ou dicté) sur le chantier ou une étape ; jamais notifié ([F146])."""

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="observations"
    )
    step = models.ForeignKey(
        Step,
        verbose_name="étape",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="observations",
    )
    text = models.TextField("texte", max_length=MAX_OBSERVATION)
    created_at = models.DateTimeField("écrite le", default=timezone.now)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="auteur",
        on_delete=models.PROTECT,
        related_name="worksite_observations+",
    )
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_observations+",
    )

    class Meta:
        verbose_name = "observation"
        verbose_name_plural = "observations"
        ordering = ["created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(text=""), name="worksites_observation_text_present"
            ),
            _removal_complete("observation"),
        ]

    def __str__(self) -> str:
        return f"observation {self.pk}"


class Photo(models.Model):
    """Photo réduite d'un chantier, d'une étape ou d'une observation (FR-014, D-227).

    Servie seulement par la vue qui vérifie les droits, jamais sous /media/.
    """

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="photos"
    )
    step = models.ForeignKey(
        Step,
        verbose_name="étape",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="photos",
    )
    observation = models.ForeignKey(
        Observation,
        verbose_name="observation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="photos",
    )
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    size = models.PositiveIntegerField("taille (octets)")
    uploaded_at = models.DateTimeField("ajoutée le", default=timezone.now)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajoutée par",
        on_delete=models.PROTECT,
        related_name="worksite_photos+",
    )
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_photos+",
    )

    class Meta:
        verbose_name = "photo de chantier"
        verbose_name_plural = "photos de chantier"
        ordering = ["uploaded_at", "pk"]
        indexes = [
            models.Index(
                fields=["worksite", "-uploaded_at"],
                condition=Q(removed_at__isnull=True),
                name="worksites_photo_recent",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(size__gt=0) & Q(size__lte=MAX_ATTACHMENT_SIZE),
                name="worksites_photo_size_valid",
            ),
            _removal_complete("photo"),
        ]

    def __str__(self) -> str:
        return self.original_name

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


class DocumentKind(models.TextChoices):
    PLAN = "plan", "Plan"
    DOCUMENT = "document", "Document"


class Document(models.Model):
    """Plan ou document d'un chantier, ajouté par le bureau (FR-030 à FR-033, D-227).

    Visible par l'équipe seulement si le bureau le choisit, et jamais s'il contient des prix
    (formulaire et contrainte de la base).
    """

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="documents"
    )
    kind = models.CharField("nature", max_length=10, choices=DocumentKind.choices)
    label = models.CharField("libellé", max_length=MAX_LABEL, blank=True)
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    content_type = models.CharField("type", max_length=30)
    size = models.PositiveIntegerField("taille (octets)")
    has_prices = models.BooleanField("contient des prix", default=False)
    team_visible = models.BooleanField("visible par l'équipe", default=False)
    uploaded_at = models.DateTimeField("ajouté le", default=timezone.now)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajouté par",
        on_delete=models.PROTECT,
        related_name="worksite_documents+",
    )
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_documents+",
    )

    class Meta:
        verbose_name = "plan ou document"
        verbose_name_plural = "plans et documents"
        ordering = ["uploaded_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=DocumentKind.values), name="worksites_document_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=sorted(EXTENSIONS)),
                name="worksites_document_content_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(size__gt=0) & Q(size__lte=MAX_ATTACHMENT_SIZE),
                name="worksites_document_size_valid",
            ),
            # Un document à prix n'est jamais montré à l'équipe (D-227, TM-027).
            models.CheckConstraint(
                condition=~Q(has_prices=True, team_visible=True),
                name="worksites_document_prices_never_shown",
                violation_error_message=(
                    "Un document qui contient des prix n'est jamais visible par l'équipe."
                ),
            ),
            _removal_complete("document"),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def title(self) -> str:
        return self.label or self.original_name

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None
