"""Bons reçus des régies : dépôt du bureau ou relève de la boîte des bons (spec 009, D-097).

Un bon reçu n'est pas encore une demande : le bureau le transforme en demande, le rattache à
une demande existante ou le classe sans suite. Le fichier traité devient la pièce jointe
« Bon de travail » de la demande (D-020) ; le texte lu dans un PDF n'est jamais gardé, seules
les propositions le sont (FR-013). Le texte d'un e-mail est gardé, pour le bureau seul, jusqu'au
traitement de son bon (spéc. 026, D-446, D-746).
"""

import re
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import JSONField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.functional import cached_property

from apps.interventions.models import ContactRole
from apps.interventions.text import headline

FOLDER = "bons-recus"


class Source(models.TextChoices):
    DEPOT = "depot", "Dépôt"
    EMAIL = "email", "E-mail"


class OrderStatus(models.TextChoices):
    A_TRAITER = "a_traiter", "À traiter"
    DEMANDE = "demande", "Demande créée"
    RATTACHE = "rattache", "Rattaché"
    SANS_SUITE = "sans_suite", "Sans suite"


class Problem(models.TextChoices):
    """Raison d'une ligne sans fichier (e-mail sans pièce jointe utilisable, FR-005)."""

    NO_ATTACHMENT = "no_attachment", "E-mail sans pièce jointe"
    UNSUPPORTED = "unsupported", "Pièce jointe d'un type que Fildeau ne lit pas"
    TOO_LARGE = "too_large", "Pièce jointe de plus de 20 Mo"
    HEIC = "heic", "Photo illisible : demandez un PDF ou un JPEG à la régie"
    TOO_MANY = "too_many", "Plus de 10 pièces jointes : les suivantes ne sont pas reprises"
    MESSAGE_TOO_LARGE = "message_too_large", "E-mail de plus de 30 Mo, non relevé"
    UNREADABLE_MESSAGE = "unreadable_message", "E-mail illisible pour Fildeau"


# Une pièce écartée à côté d'un texte ou d'un bon : dite, sans empêcher de créer l'intervention
# (R03-1, D-746).
LEFT_OUT = {
    Problem.HEIC: "Photo jointe illisible : demandez-la en JPEG. Elle ne sera pas dans "
    "l'intervention.",
    Problem.TOO_LARGE: "Pièce jointe de plus de 20 Mo : demandez un fichier plus léger. Elle ne "
    "sera pas dans l'intervention.",
    Problem.UNSUPPORTED: "Pièce jointe d'un type que Fildeau ne lit pas : demandez un PDF ou un "
    "JPEG. Elle ne sera pas dans l'intervention.",
    Problem.TOO_MANY: "Plus de 10 pièces jointes : les suivantes ne sont pas reprises. Lisez "
    "l'e-mail dans la boîte des bons.",
}
# Ce qu'un titre de liste montre d'un problème.
TITLE_CHARS = 60
# Au-delà, le texte d'un e-mail montre ses premières lignes, puis « Voir tout le texte » (R04-12).
START_LINES, START_CHARS = 8, 500


class Reading(models.TextChoices):
    NONE = "none", "Non lu"
    FOUND = "found", "Texte lu"
    NO_TEXT = "no_text", "Sans texte (PDF scanné)"
    UNREADABLE = "unreadable", "Texte illisible"


class ProposedFrom(models.TextChoices):
    SENDER = "sender", "Expéditeur déjà utilisé pour cette régie"
    EMAIL = "email", "Même adresse e-mail que la régie"
    DOMAIN = "domain", "Même domaine d'e-mail que la régie"
    TEXT = "text", "Nom de la régie lu dans le texte"


class ReadFrom(models.TextChoices):
    """Provenance d'une proposition lue (spéc. 026, D-444) : le PDF d'abord, l'e-mail ensuite."""

    PDF = "pdf", "lu dans le PDF"
    EMAIL = "email", "lu dans l'e-mail"


class ReceivedOrderQuerySet(models.QuerySet):
    def orders(self):
        """Les bons, sans les photos reçues avec l'un d'eux (R03-2) : listes, nombres, recherche."""
        return self.filter(main=None)

    def to_process(self):
        return self.orders().filter(status=OrderStatus.A_TRAITER)

    def with_duplicates(self):
        """Doublon (FR-020, D-176) : la première ligne reçue avant celle-ci avec le même contenu.

        Calculé dans la requête (sous-requête sur l'empreinte indexée), jamais ligne par ligne
        (revue technique, R9)."""
        earlier = (
            self.model._default_manager.filter(sha256=OuterRef("sha256"), pk__lt=OuterRef("pk"))
            .exclude(sha256="")
            .order_by("pk")
        )
        # La même photo reçue avec un autre bon renvoie à ce bon.
        first = earlier.annotate(order=Coalesce("main_id", "pk"))
        return self.annotate(
            duplicate_of_id=Subquery(first.values("order")[:1]),
            duplicate_received_at=Subquery(earlier.values("received_at")[:1]),
        )


class ReceivedOrder(models.Model):
    """Un fichier reçu (dépôt ou pièce jointe d'un e-mail), ou un e-mail sans fichier utilisable."""

    source = models.CharField("provenance", max_length=10, choices=Source.choices)
    status = models.CharField(
        "état", max_length=12, choices=OrderStatus.choices, default=OrderStatus.A_TRAITER
    )
    received_at = models.DateTimeField("reçu le", default=timezone.now)
    # Vide pour une ligne sans fichier, et après traitement (le fichier devient la pièce jointe).
    file = models.FileField("fichier", max_length=200, blank=True)
    original_name = models.CharField("nom du fichier", max_length=255, blank=True)
    content_type = models.CharField("type", max_length=50, blank=True)
    size = models.PositiveIntegerField("taille (octets)", default=0)
    # Empreinte du contenu reçu (avant la réduction d'une photo) : doublons (FR-020, D-176).
    sha256 = models.CharField("empreinte SHA-256", max_length=64, blank=True, db_index=True)
    problem = models.CharField("raison", max_length=20, choices=Problem.choices, blank=True)
    sender = models.CharField("expéditeur", max_length=254, blank=True)
    sender_name = models.CharField("nom de l'expéditeur", max_length=200, blank=True)
    subject = models.CharField("objet", max_length=300, blank=True)
    sent_at = models.DateTimeField("envoyé le", null=True, blank=True)
    # SHA-256 du Message-ID, à défaut de « UIDVALIDITY:UID » ; vide pour un dépôt (FR-006).
    message_key = models.CharField("clé de l'e-mail", max_length=64, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="déposé par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="received_orders+",
    )
    reading = models.CharField(
        "lecture du PDF", max_length=12, choices=Reading.choices, default=Reading.NONE
    )
    proposed_requester = models.ForeignKey(
        "directory.Requester",
        verbose_name="régie proposée",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    proposed_from = models.CharField(
        "provenance de la proposition", max_length=10, choices=ProposedFrom.choices, blank=True
    )
    proposed_reference = models.CharField("référence proposée", max_length=100, blank=True)
    proposed_street = models.CharField("rue proposée", max_length=200, blank=True)
    proposed_number = models.CharField("numéro proposé", max_length=20, blank=True)
    proposed_postal_code = models.CharField("NPA proposé", max_length=5, blank=True)
    proposed_city = models.CharField("localité proposée", max_length=100, blank=True)
    proposed_building = models.ForeignKey(
        "directory.Building",
        verbose_name="immeuble proposé",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Propositions lues dans le texte du PDF ou le corps de l'e-mail (spéc. 026, D-444) ; nom,
    # rôle, téléphone et problème s'effacent au traitement (PERSONAL_FIELDS, D-446). Colonnes
    # avec db_default : la version encore en service crée ses lignes sans elles (D-071).
    proposed_contact_name = models.CharField(
        "contact proposé", max_length=200, blank=True, default="", db_default=""
    )
    proposed_contact_role = models.CharField(
        "rôle proposé",
        max_length=20,
        choices=ContactRole.choices,
        blank=True,
        default="",
        db_default="",
    )
    proposed_contact_phone = models.CharField(
        "téléphone proposé", max_length=50, blank=True, default="", db_default=""
    )
    proposed_floor = models.CharField(
        "étage proposé", max_length=50, blank=True, default="", db_default=""
    )
    proposed_problem = models.TextField("problème proposé", blank=True, default="", db_default="")
    # Concierge nommé en plus du contact (demande A10, D-618), effacé au traitement comme lui.
    proposed_concierge_name = models.CharField(
        "concierge proposé", max_length=200, blank=True, default="", db_default=""
    )
    proposed_concierge_phone = models.CharField(
        "téléphone du concierge proposé", max_length=50, blank=True, default="", db_default=""
    )
    concierge_read_from = models.CharField(
        "concierge lu dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    contact_read_from = models.CharField(
        "contact lu dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    phone_read_from = models.CharField(
        "téléphone lu dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    floor_read_from = models.CharField(
        "étage lu dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    problem_read_from = models.CharField(
        "problème lu dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    # Texte de l'e-mail, avec ou sans pièce jointe (D-746) : nettoyé, 5 000 caractères au plus
    # (body.KEPT), pour le bureau seul ; effacé au traitement.
    message_text = models.TextField("texte de l'e-mail", blank=True, default="", db_default="")
    message_cut = models.BooleanField("texte coupé", default=False, db_default=False)
    # Recette du 22.12.2026 (D-742 à D-750). Plusieurs adresses possibles, chacune en un toucher ;
    # vide quand une seule est sûre.
    proposed_addresses = JSONField(
        "adresses possibles", default=list, blank=True, db_default=Value([], JSONField())
    )
    proposed_lodging = models.CharField(
        "logement proposé", max_length=100, blank=True, default="", db_default=""
    )
    urgent = models.BooleanField("urgent", default=False, db_default=False)
    # Demandeur écrit sur le bon mais absent du répertoire : proposé comme nouveau (R01-7, R04-6).
    read_requester_name = models.CharField(
        "demandeur lu", max_length=200, blank=True, default="", db_default=""
    )
    read_requester_kind = models.CharField(
        "type du demandeur lu", max_length=20, blank=True, default="", db_default=""
    )
    read_requester_phone = models.CharField(
        "téléphone du demandeur lu", max_length=50, blank=True, default="", db_default=""
    )
    read_requester_email = models.CharField(
        "e-mail du demandeur lu", max_length=254, blank=True, default="", db_default=""
    )
    # Photo reçue avec un autre bon (R03-2) : elle le suit partout, cachée des listes.
    main = models.ForeignKey(
        "self",
        verbose_name="bon qu'elle accompagne",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="companions",
    )
    # « Bon 2 sur 2 de ce PDF » (R01-8) ; 0 sur 2 : ce PDF contient peut-être plusieurs bons.
    part = models.PositiveSmallIntegerField("rang dans le PDF", default=0, db_default=0)
    parts = models.PositiveSmallIntegerField("bons dans le PDF", default=0, db_default=0)
    protected = models.BooleanField("PDF protégé", default=False, db_default=False)
    # Adresse lue dans l'e-mail quand le PDF n'en écrit pas (R03-5) ; vide pour celles d'avant.
    address_read_from = models.CharField(
        "adresse lue dans",
        max_length=5,
        choices=ReadFrom.choices,
        blank=True,
        default="",
        db_default="",
    )
    # Ce que ce bon a écrit sur l'intervention en s'y rattachant, et ce qu'il y avait avant :
    # « Détacher » le remet (R06-1, R06-3, D-747).
    given_reference = models.CharField(
        "référence apportée", max_length=100, blank=True, default="", db_default=""
    )
    replaced_reference = models.CharField(
        "référence remplacée", max_length=100, blank=True, default="", db_default=""
    )
    given_contact = models.ForeignKey(
        "directory.Person",
        verbose_name="contact apporté",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    replaced_contact = models.ForeignKey(
        "directory.Person",
        verbose_name="contact remplacé",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    replaced_contact_role = models.CharField(
        "rôle du contact remplacé", max_length=20, blank=True, default="", db_default=""
    )
    intervention = models.ForeignKey(
        "interventions.Intervention",
        verbose_name="demande",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="received_orders+",
    )
    attachment = models.ForeignKey(
        "interventions.Attachment",
        verbose_name="pièce jointe",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    dismiss_reason = models.CharField("motif", max_length=200, blank=True)
    # « Contact avec le client » (D-870), saisi par le bureau, pour lui seul : la dernière date de
    # chaque sorte, et une note libre. Gardé après le traitement (la fiche de l'intervention le
    # montre), donc hors de PERSONAL_FIELDS ; effacé avec le bon.
    no_answer_on = models.DateField("contact sans réponse le", null=True, blank=True)
    message_left_on = models.DateField("message laissé le", null=True, blank=True)
    contact_note = models.TextField("note", blank=True, default="", db_default="")
    processed_at = models.DateTimeField("traité le", null=True, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="traité par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="processed_orders+",
    )

    objects = ReceivedOrderQuerySet.as_manager()

    # Effacés au traitement (« Demande créée », « Rattaché ») et par la purge (D-446, revue
    # technique R3) ; l'étage, la régie, la référence et l'adresse restent (spéc. 009).
    PERSONAL_FIELDS = (
        "message_text",
        "message_cut",
        "proposed_contact_name",
        "proposed_contact_role",
        "proposed_contact_phone",
        "proposed_concierge_name",
        "proposed_concierge_phone",
        "concierge_read_from",
        "proposed_problem",
        "contact_read_from",
        "phone_read_from",
        "problem_read_from",
        "proposed_addresses",
        "read_requester_name",
        "read_requester_kind",
        "read_requester_phone",
        "read_requester_email",
    )

    class Meta:
        verbose_name = "bon reçu"
        verbose_name_plural = "bons reçus"
        ordering = ["received_at", "pk"]
        indexes = [
            models.Index(fields=["status", "received_at"], name="intake_order_status_received"),
        ]
        constraints = [
            # Un même e-mail relevé deux fois ne recrée rien (FR-006) ; une seule ligne sans
            # fichier par e-mail (empreinte vide).
            models.UniqueConstraint(
                fields=["message_key", "sha256"],
                condition=~Q(message_key=""),
                name="intake_receivedorder_once_per_message",
            ),
            models.CheckConstraint(
                condition=Q(source__in=Source.values),
                name="intake_receivedorder_source_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=OrderStatus.values),
                name="intake_receivedorder_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(reading__in=Reading.values),
                name="intake_receivedorder_reading_valid",
            ),
            models.CheckConstraint(
                condition=Q(problem="") | Q(problem__in=Problem.values),
                name="intake_receivedorder_problem_valid",
            ),
            models.CheckConstraint(
                condition=Q(status=OrderStatus.A_TRAITER) | Q(processed_at__isnull=False),
                name="intake_receivedorder_processed_dated",
            ),
            models.CheckConstraint(
                condition=~Q(status=OrderStatus.SANS_SUITE) | ~Q(dismiss_reason=""),
                name="intake_receivedorder_dismiss_reason",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=[OrderStatus.DEMANDE, OrderStatus.RATTACHE])
                | Q(intervention__isnull=False),
                name="intake_receivedorder_intervention_set",
            ),
        ]

    def __str__(self) -> str:
        return self.original_name or self.subject or f"Bon {self.pk}"

    @property
    def has_file(self) -> bool:
        return bool(self.file)

    @property
    def can_create(self) -> bool:
        """« Créer l'intervention » : un fichier, ou le texte de l'e-mail, même si sa pièce jointe
        est illisible (R03-1, D-746) ; un e-mail sans pièce jointe, même sans texte (D-449)."""
        return self.has_file or bool(self.message_text) or self.problem == Problem.NO_ATTACHMENT

    @cached_property
    def photos(self) -> list:
        """Photos à montrer : le bon s'il en est une, et celles reçues avec lui (R03-2)."""
        rows = [self, *self.companions.order_by("pk")] if self.pk else [self]
        return [row for row in rows if row.has_file and row.is_photo]

    def from_same_email(self) -> list:
        """Les autres bons du même e-mail (plusieurs PDF) : son texte est montré sur chacun, sans
        rien remplir (D-447)."""
        if not self.message_key or not self.pk:
            return []
        rows = type(self).objects.orders().filter(message_key=self.message_key)
        return list(rows.exclude(pk=self.pk).order_by("pk"))

    @property
    def companion_count(self) -> int:
        """Photos reçues avec ce bon, sans compter celle qui est le bon lui-même."""
        return sum(1 for photo in self.photos if photo.pk != self.pk)

    @property
    def message_start(self) -> str:
        """Premières lignes d'un long texte ; vide pour un court, montré en entier."""
        lines = self.message_text.split("\n")
        if len(lines) <= START_LINES and len(self.message_text) <= START_CHARS:
            return ""
        start = "\n".join(lines[:START_LINES])
        if len(start) > START_CHARS:
            start = start[:START_CHARS].rsplit(" ", 1)[0]
        return start.rstrip() + " …"

    @property
    def has_contact(self) -> bool:
        """Une date ou une note de « Contact avec le client » est saisie (D-870)."""
        return bool(self.no_answer_on or self.message_left_on or self.contact_note)

    @property
    def contact_marks(self) -> list[str]:
        """« Sans réponse le 29.12 », « Message laissé le 30.12 », « Note » : la mention de la liste
        (D-870) ; l'année seulement si ce n'est pas celle en cours."""
        year = timezone.localdate().year
        marks = [
            f"{said} le {day:%d.%m}" + ("" if day.year == year else f".{day:%Y}")
            for said, day in (
                ("Sans réponse", self.no_answer_on),
                ("Message laissé", self.message_left_on),
            )
            if day
        ]
        return [*marks, "Note"] if self.contact_note else marks

    @classmethod
    def erased(cls) -> dict:
        """Valeur vide de chaque champ de ``PERSONAL_FIELDS`` (son défaut)."""
        return {name: cls._meta.get_field(name).get_default() for name in cls.PERSONAL_FIELDS}

    @property
    def is_pdf(self) -> bool:
        return self.content_type == "application/pdf"

    @property
    def is_photo(self) -> bool:
        return self.content_type.startswith("image/")

    @property
    def is_open(self) -> bool:
        return self.status == OrderStatus.A_TRAITER

    @property
    def left_out(self) -> str:
        """La pièce jointe qui ne sera pas dans l'intervention, dite sur un bon qui peut quand même
        en devenir une (R03-1) ; vide pour les autres raisons."""
        return LEFT_OUT.get(self.problem, "") if self.is_open and self.can_create else ""

    @property
    def title(self) -> str:
        """Nom du bon dans les listes et sur sa fiche (R03-4, D-750 ; remplace D-441) : l'adresse
        dès qu'elle est lue, sinon le problème, sinon l'objet du message sans la référence du bon,
        sinon le nom du fichier."""
        problem = headline(self.proposed_problem, TITLE_CHARS)
        subject = without_reference(self.subject, self.proposed_reference)
        for text in (self.proposed_address, capital(problem), subject, self.original_name):
            if text.strip():
                return text.strip()
        return "E-mail sans objet" if self.source == Source.EMAIL else f"Bon {self.pk}"

    @property
    def icon(self) -> str:
        """Le triangle seulement tant qu'il y a quelque chose à vérifier (R07-3)."""
        if self.problem and self.is_open:
            return "i-alert"
        if self.is_photo:
            return "i-image"
        return "i-file" if self.content_type else "i-mail"

    @property
    def tone(self) -> str:
        """Couleur de la pastille d'état (système de design de la partie C1)."""
        if self.status == OrderStatus.A_TRAITER:
            return "warn"
        return "off" if self.status == OrderStatus.SANS_SUITE else "ok"

    @property
    def in_pdf(self) -> str:
        """« bon 2 sur 2 de ce PDF » (R01-8, D-755) ; vide pour un PDF qui n'en porte qu'un."""
        return f"bon {self.part} sur {self.parts} de ce PDF" if self.part else ""

    @property
    def maybe_several(self) -> bool:
        """Le PDF contient peut-être plusieurs bons : il n'a pas été coupé."""
        return self.parts > 1 and not self.part

    @property
    def nothing_read(self) -> bool:
        """Aucune proposition : ni demandeur, ni adresse, ni référence, ni personne, ni problème."""
        return not any((
            self.proposed_requester_id,
            self.read_requester_name,
            self.proposed_street,
            self.proposed_addresses,
            self.proposed_reference,
            self.proposed_contact_name,
            self.proposed_contact_phone,
            self.proposed_concierge_name,
            self.proposed_floor,
            self.proposed_lodging,
            self.proposed_problem,
        ))  # fmt: skip

    @property
    def unread(self) -> str:
        """Pourquoi le fichier du bon n'est pas lu, et quoi faire (R01-20, R02-2, R02-4)."""
        if self.is_photo:
            return "Une photo n'est pas lue : recopiez le bon."
        if self.protected:
            return (
                "Ce PDF est protégé par un mot de passe : demandez-le sans protection à la régie, "
                "ou recopiez-le ici."
            )
        if self.is_pdf and self.reading == Reading.NO_TEXT:
            return "Ce PDF est une image : il n'est pas lu, recopiez le bon."
        if self.is_pdf and self.reading == Reading.UNREADABLE:
            return "Ce PDF n'a pas pu être lu : recopiez le bon."
        return ""

    @property
    def has_several_requests(self) -> bool:
        """Un e-mail sans PDF qui écrit plusieurs adresses : autant de demandes (R04-7, D-752)."""
        in_mail = self.address_read_from == ReadFrom.EMAIL and not self.is_pdf
        return in_mail and len(self.proposed_addresses) > 1

    @property
    def created_numbers(self) -> list[str]:
        """Interventions déjà créées pour d'autres demandes de cet e-mail (R04-7, D-752) : ni un
        doublon, ni une intervention à proposer."""
        return [entry[DONE] for entry in self.proposed_addresses if entry.get(DONE)]

    @property
    def needs_postal_code(self) -> bool:
        """Adresse lue sans NPA, d'un immeuble que le répertoire ne connaît pas (R04-3)."""
        known = self.proposed_postal_code or self.proposed_building_id
        return bool(self.proposed_street) and not known

    @property
    def proposed_address(self) -> str:
        street = f"{self.proposed_street} {self.proposed_number}".strip()
        place = f"{self.proposed_postal_code} {self.proposed_city}".strip()
        return ", ".join(part for part in (street, place) if part)


# Adresse d'un e-mail (``proposed_addresses``) : le numéro de l'intervention déjà créée pour elle.
DONE = "done"


def capital(text: str) -> str:
    """Un titre commence par une majuscule, même pris au milieu d'une ligne du bon."""
    return text[:1].upper() + text[1:]


# Séparateurs laissés en bord d'objet quand la référence en est retirée.
EDGES = " -–—:/|,;."


def without_reference(subject: str, reference: str) -> str:
    """L'objet d'un e-mail sans la référence du bon, qui est écrite à part (relecture G13) :
    « Réf. BT-12 : Fuite sous l'évier » devient « Fuite sous l'évier »."""
    if not reference or not subject:
        return subject
    prefix = r"(?:\b(?:r[ée]f(?:[ée]rence)?|n[°o])\s*\.?\s*:?\s*)?"
    text = re.sub(prefix + re.escape(reference), " ", subject, flags=re.IGNORECASE)
    text = re.sub(r"\(\s*\)|\[\s*\]", " ", text)
    return " ".join(text.split()).strip(EDGES)


class SenderMemory(models.Model):
    """Régie retenue pour une adresse d'expéditeur (FR-010, D-173)."""

    address = models.CharField("adresse", max_length=254, unique=True)
    requester = models.ForeignKey(
        "directory.Requester",
        verbose_name="régie",
        on_delete=models.CASCADE,
        related_name="+",
    )
    # Adresse déjà utilisée pour deux régies différentes (adresse de transfert, par exemple) :
    # elle ne propose plus rien.
    ambiguous = models.BooleanField("ambiguë", default=False)
    updated_at = models.DateTimeField("mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "expéditeur retenu"
        verbose_name_plural = "expéditeurs retenus"

    def __str__(self) -> str:
        return self.address


class DeletedEmail(models.Model):
    """E-mail dont un bon a été supprimé par le bureau (D-867) : son empreinte seule, sans personne
    ni texte. Une boîte recréée fait relire les 30 derniers jours ; sans cette trace, le bon
    supprimé reviendrait. Effacée après 90 jours, comme les bons sans suite."""

    message_key = models.CharField("clé de l'e-mail", max_length=64, unique=True)
    deleted_at = models.DateTimeField("supprimé le", default=timezone.now)

    class Meta:
        verbose_name = "e-mail supprimé"
        verbose_name_plural = "e-mails supprimés"

    def __str__(self) -> str:
        return f"E-mail supprimé {self.pk}"


class MailboxProblem(models.TextChoices):
    AUTH = "auth", "Identifiant ou mot de passe refusé"
    CONNECTION = "connection", "Serveur de la boîte injoignable"
    CERTIFICATE = "certificate", "Certificat du serveur de la boîte refusé"
    LIMIT = "limit", "Plus de 300 e-mails reçus aujourd'hui"
    OTHER = "other", "Erreur inattendue"


class MailboxState(models.Model):
    """État de la relève : une seule ligne, écrite par la seule relève (intake/mailbox.py)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    enabled = models.BooleanField("activée", default=False)
    address = models.CharField("adresse relevée", max_length=254, blank=True)
    # Numéros IMAP : entiers de 32 bits sans signe.
    uidvalidity = models.BigIntegerField("UIDVALIDITY", null=True, blank=True)
    last_uid = models.BigIntegerField("dernier UID relevé", default=0)
    # E-mail en cours de lecture, noté avant sa lecture (e-mail qui fait échouer la relève, R4).
    pending_uid = models.BigIntegerField("UID en cours", null=True, blank=True)
    pending_tries = models.PositiveSmallIntegerField("essais sur cet e-mail", default=0)
    last_run_at = models.DateTimeField("dernière relève", null=True, blank=True)
    last_success_at = models.DateTimeField("dernière relève réussie", null=True, blank=True)
    problem = models.CharField("panne", max_length=12, choices=MailboxProblem.choices, blank=True)
    problem_since = models.DateTimeField("en panne depuis", null=True, blank=True)

    class Meta:
        verbose_name = "état de la relève"
        verbose_name_plural = "état de la relève"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="intake_mailboxstate_single_row"),
            models.CheckConstraint(
                condition=Q(problem="") | Q(problem__in=MailboxProblem.values),
                name="intake_mailboxstate_problem_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.address or "Relève des bons"

    def status(self, now) -> str:
        """« pas activée », « en panne » (panne notée, ou aucune relève depuis 20 minutes),
        sinon « active » (data-model.md)."""
        if not self.enabled:
            return MAILBOX_OFF
        if self.problem or self.last_run_at is None or self.last_run_at < now - STALE:
            return MAILBOX_DOWN
        return MAILBOX_ACTIVE

    def down_since(self, now):
        """Début de la panne en cours : panne notée, sinon dernière relève (relève arrêtée)."""
        if self.status(now) != MAILBOX_DOWN:
            return None
        return self.problem_since if self.problem else self.last_run_at


MAILBOX_OFF, MAILBOX_ACTIVE, MAILBOX_DOWN = "off", "active", "down"
# Relève attendue toutes les 5 minutes : au-delà de 20 minutes sans relève, elle est en panne.
STALE = timedelta(minutes=20)
