"""Demandes d'intervention (FR-021, FR-030, FR-047), compteur des numéros et planning (US3)."""

import re

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.uploads import EXTENSIONS, MEGABYTE
from apps.directory.models import Location, Person, Requester

from .appointments import Appointment, AppointmentSlot, long_date

MAX_ATTACHMENT_SIZE = 20 * MEGABYTE

# Objet court d'une intervention, titre des cartes et de la fiche du téléphone (D-146) : la
# demande n'a pas encore de champ « objet » (il viendra avec son lot) ; on prend le début de la
# description. Fin de la première phrase : « . », « ! » ou « ? » (espace française admise) après
# un mot de quatre signes au moins, puis une majuscule (« M. Dupont » et « App. 21 » ne coupent
# pas).
SUBJECT_MAX = 60
_SENTENCE_END = re.compile(r"\w{4}(?P<end>[ \u00a0\u202f]?[.!?])(?=\s+[A-ZÀ-ÖØ-Þ])")


def short_subject(description: str) -> str:
    """Première ligne de la description jusqu'à la fin de sa première phrase ; au-delà de
    60 signes, coupée entre deux mots, avec des points de suspension."""
    line = next((part.strip() for part in description.splitlines() if part.strip()), "")
    if match := _SENTENCE_END.search(line):
        line = line[: match.start("end")]
    line = line.rstrip(" .,;:")
    if len(line) <= SUBJECT_MAX:
        return line
    head = line[: SUBJECT_MAX + 1]
    head = head.rsplit(" ", 1)[0] if " " in head else line[:SUBJECT_MAX]
    return head.rstrip(" .,;:") + "…"


class Priority(models.TextChoices):
    NORMAL = "normal", "Normale"
    URGENT = "urgent", "Urgente"


class Status(models.TextChoices):
    """Tous les états sont déclarés dès L1 ; les transitions arrivent avec leurs livraisons."""

    A_PLANIFIER = "a_planifier", "À planifier"
    PLANIFIEE = "planifiee", "Planifiée"
    EN_COURS = "en_cours", "En cours"
    TERMINEE = "terminee", "Terminée"
    A_POURSUIVRE = "a_poursuivre", "À poursuivre"
    FACTUREE = "facturee", "Facturée"
    NON_FACTURABLE = "non_facturable", "Non facturable"
    ANNULEE = "annulee", "Annulée"


# Interventions qui figurent au planning : à partir de « Planifiée », jamais les annulées
# (D-031, D-034). Ce sont aussi les seules qu'un intervenant affecté peut ouvrir.
IN_PLANNING = (
    Status.PLANIFIEE,
    Status.EN_COURS,
    Status.A_POURSUIVRE,
    Status.TERMINEE,
    Status.FACTUREE,
    Status.NON_FACTURABLE,
)
# Statuts de facturation, montrés « Terminée » à l'intervenant (FR-004, D-031).
BILLING_STATUSES = (Status.FACTUREE, Status.NON_FACTURABLE)
# Seules ces interventions se modifient sur le terrain ; ensuite, plus rien (FR-039, D-035).
FIELD_OPEN = (Status.PLANIFIEE, Status.EN_COURS)
# Clôturées avec un motif (D-044, D-046) ; la vue de suivi les masque par défaut (D-050).
CLOSED = (Status.NON_FACTURABLE, Status.ANNULEE)


class ContinueReason(models.TextChoices):
    """Motif d'une intervention « À poursuivre » (US4-9, D-035)."""

    PIECE_MANQUANTE = "piece_manquante", "Pièce manquante"
    ACCES_IMPOSSIBLE = "acces_impossible", "Accès impossible"
    AUTRE = "autre", "Autre"


class ContinueAccess(models.TextChoices):
    """Pourquoi l'accès était impossible ([F162], D-113, D-151)."""

    OCCUPANT_ABSENT = "occupant_absent", "Occupant absent"
    CLE_INDISPONIBLE = "cle_indisponible", "Clé non disponible"
    ACCES_REFUSE = "acces_refuse", "Accès refusé"
    AUTRE = "autre", "Autre raison"


class ContactRole(models.TextChoices):
    OCCUPANT = "occupant", "Occupant"
    CONCIERGE = "concierge", "Concierge"
    AUTRE = "autre", "Autre"


class InterventionCounter(models.Model):
    """Dernier numéro attribué dans l'année ; ligne verrouillée pendant l'attribution."""

    year = models.PositiveIntegerField("année", primary_key=True)
    last_number = models.PositiveIntegerField("dernier numéro", default=0)

    class Meta:
        verbose_name = "compteur des numéros"
        verbose_name_plural = "compteurs des numéros"

    def __str__(self) -> str:
        return f"{self.year} : {self.last_number}"


class Intervention(models.Model):
    number = models.CharField("numéro", max_length=20, unique=True, editable=False)
    requester = models.ForeignKey(
        Requester,
        verbose_name="demandeur",
        on_delete=models.PROTECT,
        related_name="requested_interventions+",
    )
    location = models.ForeignKey(
        Location, verbose_name="lieu", on_delete=models.PROTECT, related_name="interventions+"
    )
    onsite_contact = models.ForeignKey(
        Person,
        verbose_name="contact sur place",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="contact_interventions+",
    )
    onsite_contact_role = models.CharField(
        "rôle du contact", max_length=20, choices=ContactRole.choices, blank=True
    )
    invoice_recipient = models.ForeignKey(
        Requester,
        verbose_name="destinataire de la facture",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoiced_interventions+",
        help_text="Vide : la facture va au demandeur.",
    )
    work_order_ref = models.CharField("référence du bon", max_length=100, blank=True)
    description = models.TextField("description")
    priority = models.CharField(
        "priorité", max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        "statut", max_length=20, choices=Status.choices, default=Status.A_PLANIFIER
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créée par",
        on_delete=models.PROTECT,
        related_name="created_interventions+",
    )
    created_at = models.DateTimeField("créée le", default=timezone.now, db_index=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)
    version = models.PositiveIntegerField(
        "version", default=1, help_text="Augmentée à chaque modification (FR-047)."
    )
    # Rendez-vous (US3, D-032) : tout vide tant que la demande n'a pas de date.
    appointment_start_date = models.DateField("premier jour", null=True, blank=True)
    appointment_end_date = models.DateField("dernier jour", null=True, blank=True)
    appointment_slot = models.CharField(
        "créneau",
        max_length=10,
        choices=AppointmentSlot.choices,
        blank=True,
        default="",
        db_default="",
    )
    start_time = models.TimeField("heure de début", null=True, blank=True)
    end_time = models.TimeField("heure de fin", null=True, blank=True)
    # Terrain (US4, D-035, D-039) : compte rendu commun et motif de « À poursuivre ».
    report = models.TextField("compte rendu", blank=True, default="", db_default="")
    report_updated_at = models.DateTimeField("compte rendu modifié le", null=True, blank=True)
    report_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="compte rendu modifié par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    continue_reason_kind = models.CharField(
        "motif",
        max_length=20,
        choices=ContinueReason.choices,
        blank=True,
        default="",
        db_default="",
    )
    continue_reason = models.TextField("précision du motif", blank=True, default="", db_default="")
    # Depuis T1 (D-151) : raison de l'accès impossible et photo jointe au motif. Les règles entre
    # colonnes restent dans ``fieldwork`` : la version précédente, encore en service pendant
    # une mise en ligne (D-071), écrit « Accès impossible » sans raison.
    continue_access = models.CharField(
        "raison de l'accès impossible",
        max_length=20,
        choices=ContinueAccess.choices,
        blank=True,
        default="",
        db_default="",
    )
    continue_photo = models.ForeignKey(
        "Attachment",
        verbose_name="photo du motif",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    # Contrôle et facturation (L4, D-044 à D-046) : jamais montrés à l'intervenant (FR-005).
    invoice_ref = models.CharField(
        "référence de facture",
        max_length=40,
        blank=True,
        default="",
        db_default="",
        help_text="Numéro de la facture faite dans bexio (D-045).",
    )
    closing_reason = models.TextField(
        "motif",
        blank=True,
        default="",
        db_default="",
        help_text="Pourquoi elle est « Non facturable » ou « Annulée » (D-044, D-046).",
    )

    class Meta:
        verbose_name = "intervention"
        verbose_name_plural = "interventions"
        constraints = [
            models.CheckConstraint(
                condition=Q(number__regex=r"^[0-9]{4}-[0-9]{4,}$"),
                name="interventions_intervention_number_format",
            ),
            models.CheckConstraint(
                condition=Q(priority__in=Priority.values),
                name="interventions_intervention_priority_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=Status.values),
                name="interventions_intervention_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(onsite_contact_role__in=["", *ContactRole.values]),
                name="interventions_intervention_contact_role_valid",
            ),
            models.CheckConstraint(
                condition=Q(appointment_slot__in=["", *AppointmentSlot.values]),
                name="interventions_intervention_slot_valid",
            ),
            # Rendez-vous complet ou vide : premier et dernier jour dans l'ordre, et un créneau.
            # Chaque partie est testée sans NULL : une comparaison avec NULL laisserait passer.
            models.CheckConstraint(
                condition=Q(
                    appointment_start_date__isnull=True,
                    appointment_end_date__isnull=True,
                    appointment_slot="",
                )
                | (
                    Q(appointment_start_date__isnull=False, appointment_end_date__isnull=False)
                    & Q(appointment_end_date__gte=F("appointment_start_date"))
                    & ~Q(appointment_slot="")
                ),
                name="interventions_intervention_appointment_complete",
            ),
            # Heures précises : début et fin, la fin après le début ; aucun autre créneau n'en a.
            models.CheckConstraint(
                condition=(
                    Q(appointment_slot=AppointmentSlot.HEURE)
                    & Q(start_time__isnull=False, end_time__isnull=False)
                    & Q(end_time__gt=F("start_time"))
                )
                | (
                    ~Q(appointment_slot=AppointmentSlot.HEURE)
                    & Q(start_time__isnull=True, end_time__isnull=True)
                ),
                name="interventions_intervention_hours_valid",
            ),
            models.CheckConstraint(
                condition=~Q(status=Status.PLANIFIEE) | Q(appointment_start_date__isnull=False),
                name="interventions_intervention_planned_has_date",
            ),
            models.CheckConstraint(
                condition=Q(continue_reason_kind__in=["", *ContinueReason.values]),
                name="interventions_intervention_continue_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(continue_access__in=["", *ContinueAccess.values]),
                name="interventions_intervention_continue_access_valid",
            ),
            # « À poursuivre » : toujours un motif, et une précision pour « Autre » (D-035).
            models.CheckConstraint(
                condition=~Q(status=Status.A_POURSUIVRE)
                | (
                    ~Q(continue_reason_kind="")
                    & (~Q(continue_reason_kind=ContinueReason.AUTRE) | ~Q(continue_reason=""))
                ),
                name="interventions_intervention_continue_reason_given",
            ),
            # Une référence de facture exactement quand « Facturée » (D-045).
            models.CheckConstraint(
                condition=(Q(status=Status.FACTUREE) & ~Q(invoice_ref=""))
                | (~Q(status=Status.FACTUREE) & Q(invoice_ref="")),
                name="interventions_intervention_invoice_ref_when_invoiced",
            ),
            # Un motif exactement quand « Non facturable » ou « Annulée » (D-044, D-046).
            models.CheckConstraint(
                condition=(Q(status__in=CLOSED) & ~Q(closing_reason=""))
                | (~Q(status__in=CLOSED) & Q(closing_reason="")),
                name="interventions_intervention_closing_reason_when_closed",
            ),
        ]

    def __str__(self) -> str:
        return self.number

    @property
    def is_urgent(self) -> bool:
        return self.priority == Priority.URGENT

    @property
    def appointment(self) -> Appointment:
        return Appointment.of(self)

    @property
    def field_status_display(self) -> str:
        """Statut montré à l'intervenant : jamais un statut de facturation (D-031)."""
        if self.status in BILLING_STATUSES:
            return Status.TERMINEE.label
        return self.get_status_display()

    @property
    def field_label(self) -> str:
        """Pastille des écrans du téléphone : « À réaliser » pour une intervention planifiée,
        comme la fiche de la maquette (s1-08, D-148) ; sinon le statut du terrain."""
        if self.status == Status.PLANIFIEE:
            return "À réaliser"
        return self.field_status_display

    # Nature : toutes sont des dépannages jusqu'aux chantiers (F5) ; pastille des cartes et
    # titre de la fiche du téléphone (D-146), début des barres du planning (D-137).
    kind_label = "Dépannage"

    @property
    def subject(self) -> str:
        return short_subject(self.description)

    @property
    def bill_to(self) -> Requester:
        """Destinataire de la facture : le demandeur par défaut (US2-3)."""
        return self.invoice_recipient or self.requester

    @property
    def is_field_open(self) -> bool:
        """L'intervenant peut encore la modifier : « Planifiée » ou « En cours » (D-035)."""
        return self.status in FIELD_OPEN

    @property
    def continue_reason_display(self) -> str:
        """Motif de « À poursuivre » en toutes lettres, avec sa raison et sa précision :
        « Accès impossible (clé non disponible) : … ». Un « Accès impossible » d'avant T1 n'a
        pas de raison : il s'affiche comme avant."""
        if not self.continue_reason_kind:
            return ""
        label = ContinueReason(self.continue_reason_kind).label
        if self.continue_reason_kind == ContinueReason.AUTRE:
            return self.continue_reason
        if self.continue_reason_kind == ContinueReason.ACCES_IMPOSSIBLE and self.continue_access:
            label = f"{label} ({ContinueAccess(self.continue_access).label.lower()})"
        return f"{label} : {self.continue_reason}" if self.continue_reason else label

    @property
    def continue_photo_shown(self):
        """Photo jointe au motif, si elle n'a pas été retirée ; les droits restent ceux de la
        vue qui sert les pièces jointes (masquée pour le terrain : introuvable)."""
        photo = self.continue_photo if self.continue_photo_id else None
        return photo if photo is not None and not photo.is_removed else None


class AttachmentKind(models.TextChoices):
    BON = "bon", "Bon de travail"
    PHOTO = "photo", "Photo"  # à partir de L3 (photos du terrain)
    DOCUMENT = "document", "Document"


class Attachment(models.Model):
    """Pièce jointe d'une intervention : PDF ou image de 20 Mo au plus (FR-026, D-026).

    Jamais supprimée : un retrait efface le fichier du disque et garde la ligne (FR-028).
    Servie seulement par la vue qui vérifie les droits (FR-027), jamais sous /media/.
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="attachments",
    )
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    content_type = models.CharField("type", max_length=30)
    size = models.PositiveIntegerField("taille (octets)")
    sha256 = models.CharField("empreinte SHA-256", max_length=64)
    kind = models.CharField("nature", max_length=10, choices=AttachmentKind.choices)
    visible_to_field = models.BooleanField(
        "visible par le technicien",
        help_text="Décochée par défaut pour le bon, cochée pour les autres documents (D-020).",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajoutée par",
        on_delete=models.PROTECT,
        related_name="uploaded_attachments+",
    )
    uploaded_at = models.DateTimeField("ajoutée le", default=timezone.now)
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="removed_attachments+",
    )

    class Meta:
        verbose_name = "pièce jointe"
        verbose_name_plural = "pièces jointes"
        ordering = ["uploaded_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=AttachmentKind.values),
                name="interventions_attachment_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=sorted(EXTENSIONS)),
                name="interventions_attachment_content_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(size__gt=0) & Q(size__lte=MAX_ATTACHMENT_SIZE),
                name="interventions_attachment_size_valid",
            ),
            models.CheckConstraint(
                condition=Q(removed_at__isnull=True, removed_by__isnull=True)
                | Q(removed_at__isnull=False, removed_by__isnull=False),
                name="interventions_attachment_removal_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.original_name

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None

    @property
    def has_thumbnail(self) -> bool:
        """Photo du terrain, réduite en JPEG à l'envoi : le serveur en tire une vignette
        (D-147). Les autres pièces gardent leur tuile à icône."""
        return self.kind == AttachmentKind.PHOTO and self.content_type == "image/jpeg"


class Assignment(models.Model):
    """Intervenant affecté à une intervention (US3, CA-3).

    Retirer un intervenant supprime ce lien ; le journal de l'intervention garde qui l'a fait,
    quand et le nom de l'intervenant (D-033). Un compte désactivé garde ses affectations.
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenant",
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="affecté par",
        on_delete=models.PROTECT,
        related_name="made_assignments+",
    )
    assigned_at = models.DateTimeField("affecté le", default=timezone.now)
    # « Démarrer » (L3, D-035) : repris par « Terminer » pour préremplir les heures.
    started_at = models.DateTimeField("démarrée le", null=True, blank=True)

    class Meta:
        verbose_name = "affectation"
        verbose_name_plural = "affectations"
        constraints = [
            models.UniqueConstraint(
                fields=["intervention", "worker"], name="interventions_assignment_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.intervention} : {self.worker}"


REMOVAL_COMPLETE = Q(removed_at__isnull=True, removed_by__isnull=True) | Q(
    removed_at__isnull=False, removed_by__isnull=False
)
MAX_DAY_MINUTES = 24 * 60


class TimeEntry(models.Model):
    """Heures d'un intervenant sur une intervention (FR-037, D-036).

    Un début et une fin, ou une durée seule. Jamais supprimée : un retrait garde la ligne,
    marquée retirée, et le journal (data-model).
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="time_entries",
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenant",
        on_delete=models.PROTECT,
        related_name="time_entries",
    )
    day = models.DateField("jour")
    start_time = models.TimeField("début", null=True, blank=True)
    end_time = models.TimeField("fin", null=True, blank=True)
    duration_minutes = models.PositiveIntegerField("durée (minutes)", null=True, blank=True)
    entered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisi par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("saisi le", default=timezone.now)
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "heures"
        verbose_name_plural = "heures"
        ordering = ["day", "start_time", "pk"]
        indexes = [models.Index(fields=["worker", "day"], name="interventions_time_worker_day")]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    start_time__isnull=False,
                    end_time__isnull=False,
                    duration_minutes__isnull=True,
                    end_time__gt=F("start_time"),
                )
                | Q(
                    start_time__isnull=True,
                    end_time__isnull=True,
                    # Une comparaison avec NULL laisserait passer une ligne sans durée.
                    duration_minutes__isnull=False,
                    duration_minutes__gte=1,
                    duration_minutes__lte=MAX_DAY_MINUTES,
                ),
                name="interventions_timeentry_hours_or_duration",
            ),
            models.CheckConstraint(
                condition=REMOVAL_COMPLETE, name="interventions_timeentry_removal_complete"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.worker} : {self.label}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None

    @property
    def minutes(self) -> int:
        if self.duration_minutes is not None:
            return self.duration_minutes
        start = self.start_time.hour * 60 + self.start_time.minute
        return self.end_time.hour * 60 + self.end_time.minute - start

    @property
    def hours_label(self) -> str:
        """« 08:00–10:30 (2 h 30) » ou « 1 h 30 » pour une durée seule."""
        if self.duration_minutes is not None:
            return duration_label(self.duration_minutes)
        span = f"{self.start_time:%H:%M}–{self.end_time:%H:%M}"
        return f"{span} ({duration_label(self.minutes)})"

    @property
    def label(self) -> str:
        """Jour et heures, tels qu'ils sont montrés et journalisés."""
        return f"{long_date(self.day)}, {self.hours_label}"


def duration_label(minutes: int) -> str:
    """« 2 h », « 2 h 30 » ou « 45 min »."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02d}" if rest else f"{hours} h"


class MaterialLine(models.Model):
    """Matériel utilisé (FR-038, D-037) : quantité, unité et libellé, jamais de prix."""

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="material_lines",
    )
    quantity = models.DecimalField("quantité", max_digits=9, decimal_places=2)
    unit = models.CharField("unité", max_length=20)
    label = models.CharField("libellé", max_length=200)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajouté par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("ajouté le", default=timezone.now)
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "ligne de matériel"
        verbose_name_plural = "matériel"
        ordering = ["created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="interventions_materialline_quantity_positive"
            ),
            models.CheckConstraint(
                condition=~Q(unit="") & ~Q(label=""),
                name="interventions_materialline_unit_label_given",
            ),
            models.CheckConstraint(
                condition=REMOVAL_COMPLETE, name="interventions_materialline_removal_complete"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quantity_display} {self.unit} · {self.label}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None

    @property
    def used_label(self) -> str:
        """Ligne du rapport (s1-09) : « Joint 40 mm × 2 » ; l'unité sauf la pièce : « Tube × 3 m »
        (D-148)."""
        unit = "" if self.unit == "pce" else f" {self.unit}"
        return f"{self.label} × {self.quantity_display}{unit}"

    @property
    def quantity_display(self) -> str:
        """« 2 », « 1,5 » ou « 0,25 » : sans zéros inutiles, virgule décimale."""
        text = f"{self.quantity:f}"
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text.replace(".", ",")


class FieldSubmission(models.Model):
    """Jeton d'envoi d'un formulaire du terrain (D-040).

    Écrit dans la transaction de la saisie qu'il accompagne : un formulaire renvoyé après une
    réponse perdue est reconnu et n'enregistre rien deux fois.
    """

    token = models.UUIDField("jeton", primary_key=True)
    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="+",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="envoyé par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("reçu le", default=timezone.now)

    class Meta:
        verbose_name = "envoi du terrain"
        verbose_name_plural = "envois du terrain"

    def __str__(self) -> str:
        return str(self.token)


# Planning par mois et par jour (fonctionnalité 002) ----------------------------------------


class PlanningColor(models.TextChoices):
    """Palette des repères du planning (D-073) : couleurs claires, texte sombre.

    L'ordre est celui de l'attribution : les premières couleurs données se distinguent le plus.
    Chaque clé a sa classe ``chip--<clé>`` dans site.css ; un test vérifie les contrastes.
    """

    BLUE = "blue", "Bleu"
    ORANGE = "orange", "Orange"
    GREEN = "green", "Vert"
    PINK = "pink", "Rose"
    YELLOW = "yellow", "Jaune"
    PURPLE = "purple", "Violet"
    TEAL = "teal", "Turquoise"
    RED = "red", "Rouge"
    LIME = "lime", "Vert clair"
    INDIGO = "indigo", "Indigo"
    SAND = "sand", "Sable"
    CYAN = "cyan", "Cyan"


class WorkerColor(models.Model):
    """Couleur d'un intervenant dans le planning (FR-009, D-073), à part de son compte.

    Attribuée à la première lecture d'un planning qui le montre (``colors.colors_for``), puis
    gardée. Seule la Direction la change, depuis la fiche de l'employé (``colors.choose_color``,
    lot F4).
    """

    worker = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenant",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="planning_color",
    )
    color = models.CharField("couleur", max_length=10, choices=PlanningColor.choices)

    class Meta:
        verbose_name = "couleur de planning"
        verbose_name_plural = "couleurs de planning"
        constraints = [
            models.CheckConstraint(
                condition=Q(color__in=PlanningColor.values),
                name="interventions_workercolor_color_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.color


class AbsenceReason(models.TextChoices):
    """Motifs neutres (FR-012) : aucun champ libre, jamais de motif de santé (nLPD)."""

    CONGE = "conge", "Congé"
    FORMATION = "formation", "Formation"
    AUTRE = "autre", "Autre"


# Moments d'une absence : ceux des rendez-vous, sans « Heures précises » (R6).
ABSENCE_PERIODS = [
    (slot.value, slot.label)
    for slot in (AppointmentSlot.JOURNEE, AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI)
]


class Absence(models.Model):
    """Absence d'un intervenant (US3, D-075) : jamais modifiée ni supprimée, seulement retirée.

    Le moment vaut chaque jour, comme le créneau d'un rendez-vous ; ``span()`` la décrit avec
    les mêmes règles (matin avant 12 h, après-midi à partir de 12 h, D-032).
    """

    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenant",
        on_delete=models.PROTECT,
        related_name="absences",
    )
    start_date = models.DateField("premier jour")
    end_date = models.DateField("dernier jour")
    period = models.CharField("moment", max_length=10, choices=ABSENCE_PERIODS)
    reason = models.CharField("motif", max_length=10, choices=AbsenceReason.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisie par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("saisie le", auto_now_add=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retirée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    removed_at = models.DateTimeField("retirée le", null=True, blank=True)

    class Meta:
        verbose_name = "absence"
        verbose_name_plural = "absences"
        ordering = ["start_date", "pk"]
        indexes = [
            models.Index(fields=["start_date", "end_date"], name="interventions_absence_dates"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="interventions_absence_dates_ordered",
            ),
            models.CheckConstraint(
                condition=Q(period__in=[value for value, _ in ABSENCE_PERIODS]),
                name="interventions_absence_period_valid",
            ),
            models.CheckConstraint(
                condition=Q(reason__in=AbsenceReason.values),
                name="interventions_absence_reason_valid",
            ),
            models.CheckConstraint(
                condition=REMOVAL_COMPLETE, name="interventions_absence_removal_complete"
            ),
        ]

    def __str__(self) -> str:
        return f"absence {self.pk}"

    def span(self) -> Appointment:
        """Les jours et le moment de l'absence, comme un rendez-vous (chevauchements, R6)."""
        return Appointment(self.start_date, self.end_date, self.period)

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None
