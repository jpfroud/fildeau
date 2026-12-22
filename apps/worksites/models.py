"""Chantiers, étapes, photos, observations, plans et documents (spec 011, data-model.md) ;
travaux supplémentaires, acomptes, budget d'heures et coût horaire (spec 020, D-336).

Rien n'est supprimé par l'application (B-77) : une étape, une photo, une observation, un
document, un travail supplémentaire ou un acompte se retire (``removed_at``) et reste en base ;
seul le fichier d'une photo ou d'un document retiré est effacé, après la validation, comme les
pièces jointes. Dates, état et avancement d'un chantier se calculent de ses étapes actives
(``with_progress``) ; les règles de l'état et du retard sont dans ``states`` (un seul juge,
revue du plan R4). Aucun total d'argent n'est stocké : tout se calcule (``finance``).
"""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Count, F, Max, Min, Q
from django.db.models.functions import Coalesce, Greatest, Least, TruncDate
from django.utils import timezone

from apps.core.office_files import CONTENT_TYPES, IMAGES, SPREADSHEETS, VIDEOS, size_valid
from apps.core.templatetags.texts import chf_text
from apps.directory.models import Building, Requester
from apps.interventions.appointments import AppointmentSlot, StepMoment, slot_errors
from apps.interventions.models import MAX_ATTACHMENT_SIZE

MAX_NAME = 120
MAX_LABEL = 120
MAX_REFERENCE = 50
MAX_CONTACT = 120
MAX_PHONE = 30
MAX_OBSERVATION = 2000
MAX_ANNOUNCE_NOTE = 200
NUMBER_PATTERN = r"^CH-[0-9]{4}-[0-9]{3,}$"
# Bornes du suivi financier (spec 020, data-model.md) : la base les vérifie aussi.
MAX_AMOUNT = Decimal("9999999999.99")
MAX_HOURLY_RATE = Decimal("999.99")
MAX_HOURS_BUDGET = 99999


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
    # Contact sur place, facultatif (lot L5, rang 12, D-487) : lu par toute l'équipe du chantier,
    # sous-traitants compris ; ni prix ni régie. db_default : la version encore en service, qui
    # ignore ces colonnes, crée un chantier sans elles (D-071).
    contact_name = models.CharField(
        "contact sur place", max_length=MAX_CONTACT, blank=True, default="", db_default=""
    )
    contact_phone = models.CharField(
        "téléphone du contact", max_length=MAX_PHONE, blank=True, default="", db_default=""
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
    # Budget d'heures facultatif (spec 020, D-333) : bureau seulement, jamais au terrain.
    hours_budget = models.PositiveIntegerField("budget d'heures", null=True, blank=True)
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
            models.CheckConstraint(
                condition=Q(hours_budget__isnull=True)
                | Q(hours_budget__gte=1, hours_budget__lte=MAX_HOURS_BUDGET),
                name="worksites_worksite_hours_budget_range",
                violation_error_message="Le budget d'heures va de 1 à 99 999 heures.",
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


def step_last_day(prefix: str = ""):
    """``Step.last_day`` en base : la même règle, pour un filtre ou une valeur lue. ``prefix``
    mène à l'étape depuis une autre table (``"step__"`` : les membres de son équipe)."""
    start, end = F(f"{prefix}start_date"), F(f"{prefix}end_date")
    return Greatest(start, Least(end, Coalesce(TruncDate(f"{prefix}done_at"), end)))


class StepQuerySet(models.QuerySet):
    def active(self):
        """Étapes non retirées (le rang, l'avancement et le planning ne comptent qu'elles)."""
        return self.filter(removed_at__isnull=True)

    def occupying(self, first, last):
        """Étapes dont un jour qui compte (``Step.last_day``) tombe entre ``first`` et ``last``."""
        return self.alias(counted_until=step_last_day()).filter(
            start_date__lte=last, counted_until__gte=first
        )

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
    # Moment de l'étape (spec 024, D-497, R1) : le même chaque jour, aux mots des rendez-vous ;
    # « Toute la journée » pour les étapes d'avant et pour la version en service (D-071).
    slot = models.CharField(
        "moment",
        max_length=10,
        choices=AppointmentSlot.choices,
        default=AppointmentSlot.JOURNEE.value,
        db_default=AppointmentSlot.JOURNEE.value,
    )
    start_time = models.TimeField("heure de début", null=True, blank=True)
    end_time = models.TimeField("heure de fin", null=True, blank=True)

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
            models.CheckConstraint(
                condition=Q(slot__in=AppointmentSlot.values),
                name="worksites_step_slot_known",
            ),
            # Heures précises : début et fin, la fin après le début ; aucun autre moment n'en a.
            # Chaque partie est testée sans NULL, comme le rendez-vous d'une intervention.
            models.CheckConstraint(
                condition=(
                    Q(slot=AppointmentSlot.HEURE)
                    & Q(start_time__isnull=False, end_time__isnull=False)
                    & Q(end_time__gt=F("start_time"))
                )
                | (
                    ~Q(slot=AppointmentSlot.HEURE)
                    & Q(start_time__isnull=True, end_time__isnull=True)
                ),
                name="worksites_step_slot_times",
            ),
        ]

    def __str__(self) -> str:
        return self.label

    def clean(self):
        """Moment et heures : les règles et les messages du créneau d'un rendez-vous (R2)."""
        errors = slot_errors(self.slot, self.start_time, self.end_time, noun="moment")
        if errors:
            raise ValidationError(errors)

    @property
    def moment(self) -> StepMoment:
        return StepMoment.of(self)

    @property
    def last_day(self):
        """Dernier jour qui compte : le plus tôt de la fin prévue et du jour, à l'heure suisse, où
        l'étape a été terminée, jamais avant son début (D-672). Rouverte, elle reprend sa fin.
        En base : ``step_last_day``, la même règle."""
        if self.done_at is None:
            return self.end_date
        return max(self.start_date, min(self.end_date, timezone.localdate(self.done_at)))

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


class ExtraWorkState(models.TextChoices):
    """États d'un travail supplémentaire (spec 020) : jamais montrés au terrain (FR-003)."""

    # « À décider » partout (relecture iOS R-42, D-539) : à facturer ou non ?
    TO_CLASSIFY = "to_classify", "À décider"
    BILLABLE = "billable", "À facturer"
    NOT_BILLABLE = "not_billable", "Non facturable"


class ExtraWorkQuerySet(models.QuerySet):
    def left_to_invoice(self):
        """« À facturer » et dans aucune facture (D-673) : chantier pas encore facturé, ou travail
        que sa facture ne comprend pas."""
        return self.filter(removed_at__isnull=True, state=ExtraWorkState.BILLABLE).filter(
            Q(worksite__invoice_reference="") | Q(after_invoice=True)
        )


class ExtraWork(models.Model):
    """Travail supplémentaire (spec 020, D-330, D-331) : décrit par l'équipe ou le bureau,
    classé par le bureau « À facturer » ou « Non facturable ».

    Jamais modifié : pour le corriger, on le retire et on le note de nouveau. Son état, son
    classement et ``after_invoice`` ne vont jamais dans le contexte d'une page du terrain
    (``sheets.ExtraWorkView``, D-221).
    """

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="extra_works"
    )
    step = models.ForeignKey(
        Step,
        verbose_name="étape",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="extra_works",
    )
    text = models.TextField("description", max_length=MAX_OBSERVATION)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="auteur",
        on_delete=models.PROTECT,
        related_name="worksite_extra_works+",
    )
    created_at = models.DateTimeField("noté le", default=timezone.now)
    state = models.CharField(
        "état",
        max_length=20,
        choices=ExtraWorkState.choices,
        default=ExtraWorkState.TO_CLASSIFY,
        db_default=ExtraWorkState.TO_CLASSIFY,
    )
    classified_at = models.DateTimeField("classé le", null=True, blank=True)
    classified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="classé par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="classified_worksite_extra_works+",
    )
    # La facture du chantier ne le comprend pas (D-331, D-673) : noté après elle, ou décidé « À
    # facturer » après elle. « À facturer » sans cette marque : compris dans la facture.
    after_invoice = models.BooleanField("noté après la facture", default=False, db_default=False)
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_extra_works+",
    )

    objects = ExtraWorkQuerySet.as_manager()

    class Meta:
        verbose_name = "travail supplémentaire"
        verbose_name_plural = "travaux supplémentaires"
        ordering = ["created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(text__regex=r"\S"), name="worksites_extrawork_text_present"
            ),
            models.CheckConstraint(
                condition=Q(state__in=ExtraWorkState.values),
                name="worksites_extrawork_state_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    state=ExtraWorkState.TO_CLASSIFY,
                    classified_at__isnull=True,
                    classified_by__isnull=True,
                )
                | (
                    ~Q(state=ExtraWorkState.TO_CLASSIFY)
                    & Q(classified_at__isnull=False, classified_by__isnull=False)
                ),
                name="worksites_extrawork_classification_complete",
            ),
            _removal_complete("extrawork"),
        ]

    def __str__(self) -> str:
        return f"travail supplémentaire {self.pk}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


class Deposit(models.Model):
    """Acompte d'un chantier (spec 020, D-332) : montant, date et référence bexio en simple
    texte, sans aucun appel à bexio (lot F13). Bureau et Direction seulement."""

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="deposits"
    )
    amount = models.DecimalField("montant (CHF)", max_digits=12, decimal_places=2)
    date = models.DateField("date")
    reference = models.CharField("référence bexio", max_length=MAX_REFERENCE, blank=True)
    created_at = models.DateTimeField("saisi le", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisi par",
        on_delete=models.PROTECT,
        related_name="worksite_deposits+",
    )
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_worksite_deposits+",
    )

    class Meta:
        verbose_name = "acompte"
        verbose_name_plural = "acomptes"
        ordering = ["date", "created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="worksites_deposit_amount_positive",
                violation_error_message="Le montant d'un acompte est plus grand que zéro.",
            ),
            _removal_complete("deposit"),
        ]

    def __str__(self) -> str:
        return f"acompte {self.pk}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


class LabourCost(models.Model):
    """Coût horaire moyen de la main-d'œuvre (D-334) : une seule ligne, identifiant 1, créée au
    premier réglage de la Direction. Jamais lu pour le Bureau ni le terrain (FR-019, FR-020)."""

    hourly_rate = models.DecimalField("coût horaire moyen (CHF)", max_digits=5, decimal_places=2)
    updated_at = models.DateTimeField("réglé le", default=timezone.now)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="réglé par",
        on_delete=models.PROTECT,
        related_name="labour_cost_updates+",
    )

    class Meta:
        verbose_name = "coût horaire moyen"
        verbose_name_plural = "coût horaire moyen"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="worksites_labourcost_single_row"),
            models.CheckConstraint(
                condition=Q(hourly_rate__gt=0),
                name="worksites_labourcost_rate_range",
                violation_error_message="Le coût horaire est plus grand que zéro.",
            ),
        ]

    def __str__(self) -> str:
        return f"{chf_text(self.hourly_rate)} de l'heure"


class UsualSteps(models.Model):
    """Étapes habituelles proposées cochées à « Nouveau chantier » (lot L5, rang 10, D-485) :
    une seule ligne, identifiant 1, écrite au premier enregistrement du bureau dans Paramètres ;
    tant qu'elle manque, la liste du client (``usual.DEFAULTS``). Une étape par ligne du texte."""

    labels = models.TextField("étapes habituelles", blank=True)
    updated_at = models.DateTimeField("réglées le", default=timezone.now)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="réglées par",
        on_delete=models.PROTECT,
        related_name="usual_steps_updates+",
    )

    class Meta:
        verbose_name = "étapes habituelles"
        verbose_name_plural = "étapes habituelles"
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="worksites_usualsteps_single_row"),
        ]

    def __str__(self) -> str:
        return self.labels


class Photo(models.Model):
    """Photo réduite d'un chantier, d'une étape, d'une observation ou d'un travail
    supplémentaire (FR-014, D-227 ; spec 020).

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
    # Photo d'un travail supplémentaire (spec 020) : elle porte l'étape du travail.
    extra_work = models.ForeignKey(
        ExtraWork,
        verbose_name="travail supplémentaire",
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
            models.CheckConstraint(
                condition=Q(observation__isnull=True) | Q(extra_work__isnull=True),
                name="worksites_photo_one_owner",
            ),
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
    """Plan ou document d'un chantier, ajouté par le bureau (FR-030 à FR-033, D-227), ou par
    l'équipe d'une étape (lot L5, rang 17, D-488) : alors lié à cette étape.

    Visible par l'équipe seulement si le bureau le choisit (toujours pour un envoi de l'équipe,
    que le bureau peut cacher), et jamais s'il contient des prix (formulaire et contrainte de
    la base). Mêmes fichiers que dans la rubrique « Documents » (``office_files``, D-694) : une
    vidéo ou un tableur n'est jamais un plan, un tableur reste au bureau.
    """

    worksite = models.ForeignKey(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="documents"
    )
    # Étape de l'équipe qui l'a envoyé (rang 17) ; vide : ajouté par le bureau. Colonne
    # facultative, que la version en service ignore (D-071).
    step = models.ForeignKey(
        Step,
        verbose_name="étape",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="documents",
    )
    kind = models.CharField("nature", max_length=10, choices=DocumentKind.choices)
    label = models.CharField("libellé", max_length=MAX_LABEL, blank=True)
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    # 100 caractères : le type d'un classeur .xlsx en a 65 (D-694 ; 30 avant).
    content_type = models.CharField("type", max_length=100)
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
                condition=Q(content_type__in=sorted(CONTENT_TYPES)),
                name="worksites_document_content_type_valid",
            ),
            models.CheckConstraint(condition=size_valid(), name="worksites_document_size_valid"),
            models.CheckConstraint(
                condition=~Q(
                    kind=DocumentKind.PLAN, content_type__in=sorted(VIDEOS | SPREADSHEETS)
                ),
                name="worksites_document_plan_is_drawn",
            ),
            models.CheckConstraint(
                condition=~Q(team_visible=True, content_type__in=sorted(SPREADSHEETS)),
                name="worksites_document_spreadsheet_office_only",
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
    def is_video(self) -> bool:
        return self.content_type in VIDEOS

    @property
    def is_spreadsheet(self) -> bool:
        return self.content_type in SPREADSHEETS

    @property
    def look(self) -> str:
        """Sorte du fichier, comme dans la rubrique « Documents » (D-615) : ``plan``, ``video``,
        ``photo`` ou ``document``."""
        if self.kind == DocumentKind.PLAN:
            return "plan"
        if self.is_video:
            return "video"
        return "photo" if self.content_type in IMAGES else "document"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None
