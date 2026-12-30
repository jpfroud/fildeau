"""Demandes d'intervention (FR-021, FR-030, FR-047), compteur des numéros et planning (US3)."""

from dataclasses import dataclass

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Length, Mod
from django.db.models.lookups import Exact, GreaterThan, LessThanOrEqual
from django.utils import timezone

from apps.core.durations import duration_label
from apps.core.uploads import EXTENSIONS, MEGABYTE
from apps.directory.models import Location, Person, Requester

from .appointments import Appointment, AppointmentSlot, long_date
from .text import headline, unit_text, used_label

MAX_ATTACHMENT_SIZE = 20 * MEGABYTE
MAX_SUBJECT = 80
# Durée comptée d'une intervention (lot F6, FR-018, D-262) : de 5 min à 99 h 55, par 5 min.
COUNTED_STEP = 5
COUNTED_MAX = 5995


class Priority(models.TextChoices):
    NORMAL = "normal", "Normale"
    URGENT = "urgent", "Urgente"


class Kind(models.TextChoices):
    """Nature d'une demande (F14, research.md R5) : un dépannage, sauf une demande créée par un
    entretien périodique (``apps.maintenance``)."""

    DEPANNAGE = "depannage", "Dépannage"
    ENTRETIEN = "entretien", "Entretien"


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
# Au bureau, « Terminée » se lit du côté de la facturation (recette R22-6, D-798).
OFFICE_LABELS = {Status.TERMINEE: "À facturer"}
OFFICE_STATES = [(value, OFFICE_LABELS.get(value, label)) for value, label in Status.choices]
# Seules ces interventions se modifient sur le terrain ; ensuite, plus rien (FR-039, D-035), sauf
# un oubli (D-809) : du matériel ou une photo, tant qu'elle est « Terminée ».
FIELD_OPEN = (Status.PLANIFIEE, Status.EN_COURS)
# « Terminée » pour l'intervenant, avant et après la facturation : le même écran (D-031, D-809).
FIELD_DONE = (Status.TERMINEE, *BILLING_STATUSES)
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


@dataclass(frozen=True)
class SiteContact:
    """Un contact sur place, le premier ou un suivant : la personne et son rôle."""

    person: Person
    role: str

    @property
    def role_label(self) -> str:
        return str(dict(ContactRole.choices).get(self.role, ""))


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
    # Objet court (F1, D-190) : le titre de l'intervention partout ; vide pour celles d'avant.
    subject = models.CharField(
        "objet", max_length=MAX_SUBJECT, blank=True, default="", db_default=""
    )
    description = models.TextField("description")
    priority = models.CharField(
        "priorité", max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        "statut", max_length=20, choices=Status.choices, default=Status.A_PLANIFIER
    )
    # Nature et échéance (F14) : « depannage » posé aussi dans la base, pour la version d'avant
    # qui insère des demandes sans connaître la colonne (D-071) ; échéance d'un entretien.
    kind = models.CharField(
        "nature",
        max_length=12,
        choices=Kind.choices,
        default=Kind.DEPANNAGE,
        db_default=Kind.DEPANNAGE.value,
    )
    due_date = models.DateField("échéance", null=True, blank=True)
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
    # Durée comptée par le bureau (lot F6, D-262) : déplacement compris ; jamais montrée au
    # terrain (FR-021). Vide : les heures facturables sont les heures saisies.
    counted_minutes = models.PositiveIntegerField("durée comptée (minutes)", null=True, blank=True)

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
                condition=Q(kind__in=Kind.values),
                name="interventions_intervention_kind_valid",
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
            # Durée comptée vide, ou de 5 min à 99 h 55 par 5 min (lot F6, FR-018).
            models.CheckConstraint(
                condition=Q(counted_minutes__isnull=True)
                | (
                    Q(counted_minutes__gte=COUNTED_STEP, counted_minutes__lte=COUNTED_MAX)
                    & Exact(Mod(F("counted_minutes"), COUNTED_STEP), 0)
                ),
                name="interventions_intervention_counted_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.number

    @property
    def is_urgent(self) -> bool:
        return self.priority == Priority.URGENT

    @property
    def title(self) -> str:
        """L'objet, sinon le début de la description (D-190, FR-002, règle de ``text``)."""
        return self.subject or headline(self.description)

    @property
    def appointment(self) -> Appointment:
        return Appointment.of(self)

    @property
    def office_label(self) -> str:
        """Statut montré au bureau et à la Direction : « À facturer » tant qu'une intervention
        terminée n'est pas facturée (D-798). Le terrain lit ``field_label``, jamais celui-ci."""
        return OFFICE_LABELS.get(self.status, self.get_status_display())

    @property
    def field_status_display(self) -> str:
        """Statut montré à l'intervenant : jamais un statut de facturation (D-031)."""
        if self.status in BILLING_STATUSES:
            return Status.TERMINEE.label
        return self.get_status_display()

    @property
    def contacts(self) -> list[SiteContact]:
        """Tous les contacts sur place, le premier d'abord, jamais deux fois la même personne. La
        version d'avant peut changer le premier sans connaître les suivants (D-071)."""
        found = []
        if self.onsite_contact is not None:
            found.append(SiteContact(self.onsite_contact, self.onsite_contact_role))
        found += [
            SiteContact(more.person, more.role)
            for more in self.more_contacts.all()
            if more.person_id != self.onsite_contact_id
        ]
        return found

    @property
    def contact_ids(self) -> set[int]:
        ids = {self.onsite_contact_id, *(more.person_id for more in self.more_contacts.all())}
        return ids - {None}

    @property
    def field_label(self) -> str:
        """Pastille des écrans du téléphone : « À réaliser » pour une intervention planifiée,
        comme la fiche de la maquette (s1-08, D-148) ; sinon le statut du terrain."""
        if self.status == Status.PLANIFIEE:
            return "À réaliser"
        return self.field_status_display

    @property
    def kind_label(self) -> str:
        """Nature : pastille des cartes et titre de la fiche du téléphone (D-146), début des
        barres du planning (D-137) ; « Dépannage », ou « Entretien » (F14)."""
        return self.get_kind_display()

    @property
    def is_maintenance(self) -> bool:
        return self.kind == Kind.ENTRETIEN

    @property
    def bill_to(self) -> Requester:
        """Destinataire de la facture : le demandeur par défaut (US2-3)."""
        return self.invoice_recipient or self.requester

    @property
    def is_field_open(self) -> bool:
        """L'intervenant peut encore la modifier : « Planifiée » ou « En cours » (D-035)."""
        return self.status in FIELD_OPEN

    @property
    def is_field_done(self) -> bool:
        """« Terminée » pour l'intervenant, facturée ou non : il ne voit pas la différence."""
        return self.status in FIELD_DONE

    @property
    def continue_reason_display(self) -> str:
        return continue_reason_text(
            self.continue_reason_kind, self.continue_access, self.continue_reason
        )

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


class PhotoLabel(models.TextChoices):
    """Étiquette facultative d'une photo (F1, D-197)."""

    AVANT = "avant", "Avant"
    PENDANT = "pendant", "Pendant"
    APRES = "apres", "Après"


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
        help_text="Décochée par défaut pour le bon et les autres documents, cochée pour les "
        "photos (D-020, D-643).",
    )
    # « Contient des prix » (D-643) : comme un document de chantier, jamais montré au technicien.
    has_prices = models.BooleanField("contient des prix", default=False, db_default=False)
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
    # F1 : étiquette d'une photo (D-197) et passage qui l'a comptée (D-191) ; vides avant F1.
    label = models.CharField(
        "étiquette",
        max_length=10,
        choices=PhotoLabel.choices,
        blank=True,
        default="",
        db_default="",
    )
    visit = models.ForeignKey(
        "Visit",
        verbose_name="passage",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="attachments",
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
                condition=Q(label__in=["", *PhotoLabel.values]),
                name="interventions_attachment_label_valid",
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
        """Le serveur en tire une vignette (D-147) : photo du terrain, réduite en JPEG à l'envoi,
        ou photo JPEG jointe par le bureau (recette R10-13, D-765). Les autres pièces (un PDF,
        une image d'un autre format) gardent leur tuile à icône."""
        return self.content_type == "image/jpeg"


class OnsiteContact(models.Model):
    """Contact sur place en plus du premier (D-872), qui reste dans ``Intervention``.

    Le premier garde ses colonnes : la version d'avant, encore en service pendant une mise en
    ligne ou reprise par un retour arrière, le lit et l'écrit sans connaître cette table (D-071).
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="more_contacts",
    )
    person = models.ForeignKey(
        Person, verbose_name="personne", on_delete=models.PROTECT, related_name="more_contacts+"
    )
    role = models.CharField(
        "rôle", max_length=20, choices=ContactRole.choices, default=ContactRole.AUTRE
    )
    position = models.PositiveSmallIntegerField("ordre")

    class Meta:
        # Lu tel quel sous « Supprimer cette fiche » : « 2 contacts sur place s'y rattachent ».
        verbose_name = "contact sur place"
        verbose_name_plural = "contacts sur place"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["intervention", "person"], name="interventions_onsitecontact_person_once"
            ),
            models.UniqueConstraint(
                fields=["intervention", "position"], name="interventions_onsitecontact_position"
            ),
            models.CheckConstraint(
                condition=Q(role__in=ContactRole.values),
                name="interventions_onsitecontact_role_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.intervention} : {self.person}"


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
OUTSIDE_SUFFIX = " (en dehors des heures)"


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
    # Passage signé qui couvre ces heures (F1, D-191) ; une correction du bureau le reprend.
    visit = models.ForeignKey(
        "Visit",
        verbose_name="passage",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="time_entries",
    )
    # Marque d'une durée sans heures (lot F6, D-260, FR-004) : comptée en dehors des heures de
    # travail. Fausse par défaut en base : la version précédente écrit encore ses saisies sans
    # elle pendant une mise en ligne (D-071).
    outside_hours = models.BooleanField(
        "en dehors des heures de travail", default=False, db_default=False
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
            # La marque ne va qu'avec une durée sans heures (lot F6).
            models.CheckConstraint(
                condition=Q(outside_hours=False) | Q(start_time__isnull=True),
                name="interventions_timeentry_outside_duration_only",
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
        """« 08:00–10:30 (2 h 30) » ou « 1 h 30 » pour une durée seule ; « 3 h (en dehors des
        heures) » pour une durée marquée (lot F6, FR-004)."""
        if self.duration_minutes is not None:
            outside = OUTSIDE_SUFFIX if self.outside_hours else ""
            return f"{duration_label(self.duration_minutes)}{outside}"
        span = f"{self.start_time:%H:%M}–{self.end_time:%H:%M}"
        return f"{span} ({duration_label(self.minutes)})"

    @property
    def label(self) -> str:
        """Jour et heures, tels qu'ils sont montrés et journalisés."""
        return f"{long_date(self.day)}, {self.hours_label}"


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
    # Passage signé qui couvre cette ligne (F1, D-191) ; une correction du bureau le reprend.
    visit = models.ForeignKey(
        "Visit",
        verbose_name="passage",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="material_lines",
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
        return f"{self.quantity_display} {unit_text(self.quantity, self.unit)} · {self.label}"

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None

    @property
    def used_label(self) -> str:
        """Ligne du rapport (s1-09) : « Joint 40 mm × 2 » ; l'unité sauf la pièce : « Tube × 3 m »
        (D-148)."""
        return used_label(self.label, self.quantity_display, self.unit)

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


# Rendez-vous simples (spécification 025, D-523 à D-528) --------------------------------------

MAX_MEETING_TITLE = 120
MAX_MEETING_PLACE = 200
MAX_MEETING_NOTE = 1000


class MeetingKind(models.TextChoices):
    """Sortes d'un rendez-vous simple (FR-001) ; « Offre à rendre » est une échéance (R8)."""

    VISITE = "visite", "Visite"
    SEANCE = "seance", "Séance"
    ATELIER = "atelier", "Atelier ou dépôt"
    OFFRE = "offre", "Offre à rendre"
    AUTRE = "autre", "Autre"


_OFFER = Q(kind=MeetingKind.OFFRE)
_HOURS = Q(slot=AppointmentSlot.HEURE)
_NO_TIMES = Q(start_time__isnull=True, end_time__isnull=True)


class Meeting(models.Model):
    """Rendez-vous simple (spécification 025) : une visite, une séance, un passage à l'atelier ou
    au dépôt, sans client ni bon ; jamais effacé, seulement retiré (R11). Une « Offre à rendre »
    n'a ni moment ni personne : un seul jour, son échéance (R8, D-526). Le nombre et la sorte des
    personnes sont vérifiés par le service, dans la transaction (data-model.md)."""

    title = models.CharField("titre", max_length=MAX_MEETING_TITLE)
    kind = models.CharField("sorte", max_length=10, choices=MeetingKind.choices)
    start_date = models.DateField("premier jour")
    end_date = models.DateField("dernier jour")
    slot = models.CharField("moment", max_length=10, choices=AppointmentSlot.choices, blank=True)
    start_time = models.TimeField("début", null=True, blank=True)
    end_time = models.TimeField("fin", null=True, blank=True)
    place = models.CharField("lieu", max_length=MAX_MEETING_PLACE, blank=True)
    note = models.TextField("note", max_length=MAX_MEETING_NOTE, blank=True)
    people = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name="personnes", related_name="meetings", blank=True
    )
    handed_at = models.DateTimeField("rendue le", null=True, blank=True)
    handed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="rendue par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    version = models.PositiveIntegerField("version", default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="noté par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("noté le", auto_now_add=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="retiré par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    removed_at = models.DateTimeField("retiré le", null=True, blank=True)

    class Meta:
        verbose_name = "rendez-vous"
        verbose_name_plural = "rendez-vous"
        ordering = ["start_date", "pk"]
        indexes = [
            models.Index(fields=["start_date", "end_date"], name="interventions_meeting_dates"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="interventions_meeting_dates_ordered",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=MeetingKind.values), name="interventions_meeting_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(slot__in=[*AppointmentSlot.values, ""]),
                name="interventions_meeting_slot_valid",
            ),
            # Une offre : un seul jour, ni moment ni heure ; tout autre rendez-vous a un moment.
            models.CheckConstraint(
                condition=(_OFFER & Q(slot="", end_date=F("start_date")) & _NO_TIMES)
                | (~_OFFER & ~Q(slot="")),
                name="interventions_meeting_offer_shape",
            ),
            # Les heures seulement avec « Heures précises », et la fin après le début.
            models.CheckConstraint(
                condition=(
                    _HOURS
                    & Q(start_time__isnull=False, end_time__isnull=False)
                    & Q(end_time__gt=F("start_time"))
                )
                | (~_HOURS & _NO_TIMES),
                name="interventions_meeting_hours",
            ),
            # « Rendue » : une offre seulement, la date et la personne ensemble.
            models.CheckConstraint(
                condition=Q(handed_at__isnull=True, handed_by__isnull=True)
                | (_OFFER & Q(handed_at__isnull=False, handed_by__isnull=False)),
                name="interventions_meeting_handed",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="interventions_meeting_version_positive"
            ),
            models.CheckConstraint(
                condition=REMOVAL_COMPLETE, name="interventions_meeting_removal_complete"
            ),
        ]

    def __str__(self) -> str:
        return f"rendez-vous {self.pk}"

    def span(self) -> Appointment:
        """Les jours et le moment, comme un rendez-vous d'intervention (R2) ; une offre n'a pas de
        moment : vide."""
        if self.kind == MeetingKind.OFFRE:
            return Appointment()
        return Appointment(
            self.start_date, self.end_date, self.slot, self.start_time, self.end_time
        )

    @property
    def is_offer(self) -> bool:
        return self.kind == MeetingKind.OFFRE

    @property
    def is_handed(self) -> bool:
        return self.handed_at is not None

    @property
    def is_removed(self) -> bool:
        return self.removed_at is not None


# Bon de travail signé (F1, D-190 à D-199) ---------------------------------------------------

APPEND_ONLY = "Un passage et sa signature ne se modifient ni ne se retirent (FR-015)."
MAX_SIGNER_NAME = 100
MAX_REMARK = 300
MAX_SIGNATURE_BYTES = 100 * 1024
MAX_PHRASE = 200


class AppendOnlyError(RuntimeError):
    """Tentative de modifier ou d'effacer un passage ou sa signature : une erreur de programme."""


class AppendOnlyQuerySet(models.QuerySet):
    """Passages et signatures en ajout seul, sans exception (FR-015, R13) : ni modification ni
    effacement en masse. La base ne l'impose pas encore (TODO D14, avec D-070)."""

    def update(self, **kwargs):
        raise AppendOnlyError(APPEND_ONLY)

    def delete(self):
        raise AppendOnlyError(APPEND_ONLY)

    def bulk_update(self, objs, fields, batch_size=None):
        raise AppendOnlyError(APPEND_ONLY)

    def bulk_create(
        self,
        objs,
        batch_size=None,
        ignore_conflicts=False,
        update_conflicts=False,
        update_fields=None,
        unique_fields=None,
    ):
        """Ajout en masse permis ; jamais de mise à jour en cas de conflit (revue de sécurité
        F1) : un INSERT … ON CONFLICT DO UPDATE réécrirait un passage."""
        if update_conflicts:
            raise AppendOnlyError(APPEND_ONLY)
        return super().bulk_create(
            objs,
            batch_size=batch_size,
            ignore_conflicts=ignore_conflicts,
            update_fields=update_fields,
            unique_fields=unique_fields,
        )


class AppendOnlyModel(models.Model):
    """Une ligne s'ajoute, puis ne change plus : ``save`` n'insère que des lignes neuves."""

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, **kwargs):
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields"):
            raise AppendOnlyError(APPEND_ONLY)
        # Une instance neuve qui porterait la clé d'une ligne existante ne la remplace jamais.
        kwargs["force_insert"] = True
        super().save(**kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError(APPEND_ONLY)


def continue_reason_text(kind: str, access: str, reason: str) -> str:
    """Motif de « À poursuivre » en toutes lettres, avec sa raison et sa précision :
    « Accès impossible (clé non disponible) : … ». Un « Accès impossible » d'avant T1 n'a
    pas de raison : il s'affiche comme avant. Même règle pour l'intervention et ses passages."""
    if not kind:
        return ""
    label = ContinueReason(kind).label
    if kind == ContinueReason.AUTRE:
        return reason
    if kind == ContinueReason.ACCES_IMPOSSIBLE and access:
        label = f"{label} ({ContinueAccess(access).label.lower()})"
    return f"{label} : {reason}" if reason else label


class VisitOutcome(models.TextChoices):
    TERMINEE = "terminee", "Intervention terminée"
    A_POURSUIVRE = "a_poursuivre", "À poursuivre"
    # Travail prévu sur plusieurs jours, avant le dernier (recette R14-1, D-756) : le passage est
    # enregistré, l'intervention reste planifiée aux jours restants, sans motif.
    CONTINUE = "continue", "Continue comme prévu"


class VisitProof(models.TextChoices):
    SIGNATURE = "signature", "Signature du client"
    ABSENT = "absent", "Client absent"
    REFUS = "refus", "Refus de signer"


class Visit(AppendOnlyModel):
    """Passage signé (F1, D-191) : la fin d'une visite sur le terrain, avec la preuve du client.

    Garde le récapitulatif tel que le client l'a vu (texte JSON canonique exact, ``visits``,
    D-193, R17) et, pour « À poursuivre », une copie du motif (bureau seulement). Les lignes et
    photos couvertes le désignent (``visit``). Jamais modifié ni retiré : la marque « corrigé
    par le bureau après la signature » se calcule à la lecture (R13).
    """

    intervention = models.ForeignKey(
        Intervention,
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="visits",
        db_index=False,  # index (intervention, recorded_at) ci-dessous
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="enregistré par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    recorded_at = models.DateTimeField("enregistré le", default=timezone.now)
    outcome = models.CharField("issue", max_length=20, choices=VisitOutcome.choices)
    proof = models.CharField("preuve", max_length=20, choices=VisitProof.choices)
    signer_name = models.CharField(
        "nom du signataire", max_length=MAX_SIGNER_NAME, blank=True, default=""
    )
    remark = models.CharField("remarque", max_length=MAX_REMARK, blank=True, default="")
    summary = models.TextField("récapitulatif signé")
    continue_reason_kind = models.CharField(
        "motif", max_length=20, choices=ContinueReason.choices, blank=True, default=""
    )
    continue_access = models.CharField(
        "raison de l'accès impossible",
        max_length=20,
        choices=ContinueAccess.choices,
        blank=True,
        default="",
    )
    continue_reason = models.TextField("précision du motif", blank=True, default="")

    class Meta:
        verbose_name = "passage"
        verbose_name_plural = "passages"
        ordering = ["recorded_at", "pk"]
        indexes = [
            models.Index(fields=["intervention", "recorded_at"], name="interventions_visit_time"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(outcome__in=VisitOutcome.values),
                name="interventions_visit_outcome_valid",
            ),
            models.CheckConstraint(
                condition=Q(proof__in=VisitProof.values), name="interventions_visit_proof_valid"
            ),
            # Un nom exactement avec une signature (FR-013).
            models.CheckConstraint(
                condition=(Q(proof=VisitProof.SIGNATURE) & ~Q(signer_name=""))
                | (~Q(proof=VisitProof.SIGNATURE) & Q(signer_name="")),
                name="interventions_visit_signer_name_with_signature",
            ),
            # Une remarque seulement pour « Client absent » et « Refus de signer » (FR-013).
            models.CheckConstraint(
                condition=~Q(proof=VisitProof.SIGNATURE) | Q(remark=""),
                name="interventions_visit_remark_without_signature",
            ),
            models.CheckConstraint(
                condition=Q(continue_reason_kind__in=["", *ContinueReason.values]),
                name="interventions_visit_continue_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(continue_access__in=["", *ContinueAccess.values]),
                name="interventions_visit_continue_access_valid",
            ),
            # Le motif accompagne « À poursuivre », et lui seulement (D-035, D-151) ; « Continue
            # comme prévu » n'en a pas (recette R14-1, D-756).
            models.CheckConstraint(
                condition=(Q(outcome=VisitOutcome.A_POURSUIVRE) & ~Q(continue_reason_kind=""))
                | (
                    Q(outcome__in=[VisitOutcome.TERMINEE, VisitOutcome.CONTINUE])
                    & Q(continue_reason_kind="", continue_access="", continue_reason="")
                ),
                name="interventions_visit_reason_with_continue",
            ),
            models.CheckConstraint(
                condition=~Q(summary=""), name="interventions_visit_summary_given"
            ),
        ]

    def __str__(self) -> str:
        return f"passage {self.pk}"

    @property
    def is_signed(self) -> bool:
        return self.proof == VisitProof.SIGNATURE

    @property
    def continue_reason_display(self) -> str:
        """Le motif copié à l'enregistrement (bureau seulement, FR-025)."""
        return continue_reason_text(
            self.continue_reason_kind, self.continue_access, self.continue_reason
        )


class VisitSignature(AppendOnlyModel):
    """Image de la signature d'un passage (F1, D-192, D-195), à part pour ne jamais la charger
    avec la liste des passages (R19). PNG dessiné par le serveur ; les traits reçus ne sont pas
    gardés (R16). Servie au seul bureau, sans cache, et dans le rapport PDF."""

    visit = models.OneToOneField(
        Visit,
        verbose_name="passage",
        primary_key=True,
        on_delete=models.PROTECT,
        related_name="signature",
    )
    image = models.BinaryField("image")

    class Meta:
        verbose_name = "signature"
        verbose_name_plural = "signatures"
        constraints = [
            models.CheckConstraint(
                condition=GreaterThan(Length("image"), 0),
                name="interventions_visitsignature_image_given",
            ),
            models.CheckConstraint(
                condition=LessThanOrEqual(Length("image"), MAX_SIGNATURE_BYTES),
                name="interventions_visitsignature_image_size",
            ),
        ]

    def __str__(self) -> str:
        return f"signature du passage {self.visit_id}"


class StockPhrase(models.Model):
    """Phrase type du compte rendu (F1, D-196) : gérée par la Direction, jamais supprimée ; une
    phrase désactivée ou modifiée ne change pas les textes déjà écrits (FR-022)."""

    text = models.CharField("phrase", max_length=MAX_PHRASE)
    position = models.PositiveIntegerField("rang")
    active = models.BooleanField("active", default=True)

    class Meta:
        verbose_name = "phrase type"
        verbose_name_plural = "phrases types"
        ordering = ["position", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(text=""), name="interventions_stockphrase_text_given"
            ),
        ]

    def __str__(self) -> str:
        return self.text
