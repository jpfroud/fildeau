"""Groupes de discussion (spec 012, data-model.md) : groupes, membres, messages et fichiers.

Les comptes ne sont jamais effacés (désactivés) : les liens vers une personne sont ``PROTECT``.
Chaque lecture d'une conversation est une plage d'identifiants dans un groupe (index
``(group, id)``) ; toute écriture dans un groupe prend d'abord le verrou de sa ligne, si bien
que les identifiants d'un groupe sont validés dans leur ordre (research.md R2).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.video import MOV, MP4

MAX_NAME = 60
MAX_TEXT = 2000
MAX_FILES = 10
# Messages d'une page, et de chaque paquet de « Messages précédents » (FR-007).
PAGE_SIZE = 50
JPEG = "image/jpeg"
PDF = "application/pdf"
# Vidéos (lot L7, D-510) : les règles de « Documents » (core.video).
VIDEOS = (MP4, MOV)


class Group(models.Model):
    """Un groupe de discussion ; archivé : lecture seule pour ses membres (FR-004)."""

    name = models.CharField("nom", max_length=MAX_NAME)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="créé par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("créé le", default=timezone.now)
    # Heure du dernier message, lignes d'information comprises : ordre de la liste (FR-006).
    last_message_at = models.DateTimeField("dernier message le", null=True, blank=True)
    archived_at = models.DateTimeField("archivé le", null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="archivé par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "groupe de discussion"
        verbose_name_plural = "groupes de discussion"
        constraints = [
            # Un nom n'est porté que par un seul groupe actif, sans tenir compte des majuscules
            # (FR-001) ; un groupe archivé le libère.
            models.UniqueConstraint(
                Lower("name"),
                condition=Q(archived_at__isnull=True),
                name="chat_group_active_name_unique",
            ),
            models.CheckConstraint(condition=~Q(name=""), name="chat_group_name_not_empty"),
            # Archivé par une personne, ou la nuit sans personne (groupe d'une entreprise dont
            # plus aucun accès ne court, lot L7, D-513) : jamais une personne sans archivage.
            models.CheckConstraint(
                condition=Q(archived_by__isnull=True) | Q(archived_at__isnull=False),
                name="chat_group_archived_by_only_archived",
            ),
        ]

    def __str__(self) -> str:
        return f"groupe {self.pk}"

    @property
    def is_active(self) -> bool:
        return self.archived_at is None


class Membership(models.Model):
    """Un compte membre d'un groupe ; retirer un membre efface sa ligne (la ligne
    d'information et le journal en gardent la trace)."""

    group = models.ForeignKey(
        Group, verbose_name="groupe", on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="compte",
        on_delete=models.PROTECT,
        related_name="chat_memberships",
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajouté par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    added_at = models.DateTimeField("ajouté le", default=timezone.now)
    muted = models.BooleanField("notifications coupées", default=False)
    # Dernier message lu ; à l'ajout, le dernier message du groupe (FR-002b) ; ne recule jamais.
    last_read_id = models.BigIntegerField("dernier message lu", default=0)
    # Conversation ouverte et utilisée jusqu'à (research.md R3) : pas de notification.
    present_until = models.DateTimeField("présent jusqu'à", null=True, blank=True)

    class Meta:
        verbose_name = "membre"
        verbose_name_plural = "membres"
        indexes = [models.Index(fields=["user"], name="chat_membership_user")]
        constraints = [
            models.UniqueConstraint(fields=["group", "user"], name="chat_membership_unique"),
            models.CheckConstraint(
                condition=Q(last_read_id__gte=0), name="chat_membership_last_read_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"membre {self.pk}"


class Kind(models.TextChoices):
    MESSAGE = "message", "Message"
    EVENT = "event", "Ligne d'information"


class Event(models.TextChoices):
    CREATED = "created", "Création"
    ADDED = "added", "Ajout"
    REMOVED = "removed", "Retrait"
    RENAMED = "renamed", "Renommage"
    ARCHIVED = "archived", "Archivage"
    REACTIVATED = "reactivated", "Réactivation"


class Message(models.Model):
    """Ce qu'un membre écrit (texte et fichiers), ou une ligne d'information de Fildeau."""

    group = models.ForeignKey(
        Group, verbose_name="groupe", on_delete=models.CASCADE, related_name="messages"
    )
    # Auteur du message, ou personne qui a fait le geste d'une ligne d'information.
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="auteur", on_delete=models.PROTECT, related_name="+"
    )
    kind = models.CharField("sorte", max_length=8, choices=Kind.choices, default=Kind.MESSAGE)
    event = models.CharField(
        "événement", max_length=12, choices=Event.choices, blank=True, default=""
    )
    # Personne ajoutée ou retirée (lignes « added » et « removed »).
    subject = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne concernée",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    # 2 000 caractères au plus pour un message (contrôlé par le service) ; nouveau nom d'une
    # ligne « renamed » ; vide une fois le message retiré.
    text = models.TextField("texte", blank=True, default="")
    # Jeton d'envoi de la page (research.md R7) : un nouvel essai ne crée rien deux fois.
    token = models.UUIDField("jeton d'envoi", null=True, blank=True)
    created_at = models.DateTimeField("envoyé le", default=timezone.now)
    retracted_at = models.DateTimeField("retiré le", null=True, blank=True)

    class Meta:
        verbose_name = "message"
        verbose_name_plural = "messages"
        indexes = [models.Index(fields=["group", "id"], name="chat_message_group_id")]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=Kind.values), name="chat_message_kind_valid"
            ),
            # Un événement pour une ligne d'information, et seulement pour elle.
            models.CheckConstraint(
                condition=Q(kind=Kind.MESSAGE, event="")
                | Q(kind=Kind.EVENT, event__in=Event.values),
                name="chat_message_event_matches_kind",
            ),
            # Seul un message se retire, et il n'a alors plus de texte (FR-012).
            models.CheckConstraint(
                condition=Q(retracted_at__isnull=True) | Q(kind=Kind.MESSAGE, text=""),
                name="chat_message_retracted_empty",
            ),
            models.UniqueConstraint(
                fields=["author", "token"], name="chat_message_author_token_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"message {self.pk}"

    @property
    def is_event(self) -> bool:
        return self.kind == Kind.EVENT

    @property
    def is_retracted(self) -> bool:
        return self.retracted_at is not None


class MessageFile(models.Model):
    """Une photo (réenregistrée en JPEG), un PDF (D-234) ou une vidéo MP4 ou MOV gardée telle
    quelle (lot L7, D-510) d'un message."""

    message = models.ForeignKey(
        Message, verbose_name="message", on_delete=models.CASCADE, related_name="files"
    )
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=100)
    content_type = models.CharField("type", max_length=40)
    size = models.PositiveIntegerField("taille")
    sha256 = models.CharField("empreinte", max_length=64)
    position = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        verbose_name = "fichier d'un message"
        verbose_name_plural = "fichiers des messages"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["message", "position"], name="chat_messagefile_position_unique"
            ),
            models.CheckConstraint(
                condition=Q(position__lt=MAX_FILES), name="chat_messagefile_position_range"
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=[JPEG, PDF, *VIDEOS]),
                name="chat_messagefile_type_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"fichier {self.pk}"

    @property
    def is_photo(self) -> bool:
        return self.content_type == JPEG

    @property
    def is_video(self) -> bool:
        return self.content_type in VIDEOS


class ThumbsUp(models.Model):
    """Pouce d'un membre sur le message d'un autre (lot L7, FR-028, D-511) : un par personne et
    par message ; ni notification, ni non-lu (FR-030) ; effacé quand le message est retiré."""

    message = models.ForeignKey(
        Message, verbose_name="message", on_delete=models.CASCADE, related_name="thumbs_up"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("mis le", default=timezone.now)

    class Meta:
        verbose_name = "pouce"
        verbose_name_plural = "pouces"
        constraints = [
            models.UniqueConstraint(fields=["message", "user"], name="chat_thumbsup_unique"),
        ]

    def __str__(self) -> str:
        return f"pouce {self.pk}"
