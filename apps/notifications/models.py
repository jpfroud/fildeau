"""Notifications, appareils, envois d'urgence et délai d'alerte (spec 004, data-model.md).

La table ``KINDS`` donne, pour chaque type, le texte de la cloche, le texte envoyé à l'appareil
(le type et le numéro seulement, FR-006) et la page à ouvrir : une seule table pour les deux
textes (revue technique). Le texte de l'appareil n'est jamais gardé : il se recalcule.
"""

from dataclasses import dataclass

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

MAX_TEXT = 200
MAX_MESSAGE = 200
# Effacement des notifications (FR-008) ; les envois d'urgence restent avec l'intervention.
RETENTION_DAYS = 90
# Appareils d'un compte : au-delà, le plus ancien est retiré (D-218).
MAX_DEVICES = 10
# Délai d'alerte au bureau, en minutes (FR-021, D-219).
DEFAULT_ALERT_DELAY = 10
MIN_ALERT_DELAY = 5
MAX_ALERT_DELAY = 60
# Durée estimée d'une urgence, en minutes (FR-015, D-217).
DURATIONS = (30, 60, 90, 120, 180, 240, 360, 480)
DEFAULT_DURATION = 60


class Kind(models.TextChoices):
    ASSIGNED = "assigned", "Affectation"
    REMOVED = "removed", "Retrait"
    MOVED = "moved", "Intervention déplacée"
    CANCELLED = "cancelled", "Intervention annulée"
    REOPENED = "reopened", "Intervention rouverte"
    URGENT = "urgent", "Urgence"
    URGENT_OFFER = "urgent_offer", "Urgence à prendre"
    URGENT_ACK = "urgent_ack", "Urgence prise en compte"
    URGENT_TAKEN = "urgent_taken", "Urgence prise"
    URGENT_DECLINED = "urgent_declined", "Urgence refusée"
    URGENT_UNANSWERED = "urgent_unanswered", "Urgence sans réponse"
    LEAVE_REQUEST = "leave_request", "Demande de congé"
    LEAVE_CANCELLED = "leave_cancelled", "Congé annulé"
    LEAVE_DECISION = "leave_decision", "Congé"
    # Groupes de discussion (spec 012) : une ligne non lue par personne et par groupe (D-235).
    CHAT_MESSAGE = "chat_message", "Nouveau message"
    CHAT_ADDED = "chat_added", "Ajout à un groupe"
    # Bons reçus (spec 009, D-239) : une ligne par réception, pour le bureau.
    ORDER_RECEIVED = "order_received", "Bon reçu"
    # Chantiers (lot F5, D-223) : une ligne par étape en retard, pour la Direction.
    WORKSITE_LATE = "worksite_late", "Chantier en retard"
    # Entretiens périodiques (spec 014, D-254) : une ligne par passage de la tâche, pour le bureau.
    MAINTENANCE_DUE = "maintenance_due", "Entretien à planifier"
    MAINTENANCE_FAILED = "maintenance_failed", "Entretien non créé"
    # Heures (lot F6, research.md R8) : demande de correction vers la Direction, réponse vers la
    # personne ; jamais urgentes.
    HOURS_REQUEST = "hours_request", "Demande de correction des heures"
    HOURS_ANSWER = "hours_answer", "Réponse sur les heures"
    # Dépôt (spec 017, D-293) : prises regroupées en une ligne non lue par personne, alertes de
    # seuil par article, pour la Direction.
    STOCK_TAKEN = "stock_taken", "Prise au dépôt"
    STOCK_LOW = "stock_low", "Stock à racheter"
    # Géolocalisation (lot F12, D-312) : une ligne par alerte d'échéance d'un véhicule, pour la
    # Direction.
    VEHICLE_SOON = "vehicle_soon", "Échéance proche"
    VEHICLE_OVERDUE = "vehicle_overdue", "Échéance dépassée"
    # Équipes des étapes de chantier (spec 024, D-494, D-495) : un message par personne et par
    # enregistrement, aussi pour un sous-traitant de l'équipe.
    CREW_ADDED = "crew_added", "Ajout à une étape"
    CREW_REMOVED = "crew_removed", "Retrait d'une étape"
    CREW_MOVED = "crew_moved", "Étape déplacée"
    SITE_CANCELLED = "site_cancelled", "Chantier annulé"
    SITE_RESTORED = "site_restored", "Chantier réactivé"
    # Heures changées ou semaine rouverte par le bureau (lot L6, D-543) : une ligne par personne et
    # par jour de changement. Après les types de 024 : l'ordre des choix est celui des migrations
    # (0009_crew_kinds, puis 0010_hours_changed), que ``makemigrations --check`` compare.
    HOURS_CHANGED = "hours_changed", "Heures changées par le bureau"
    # Rendez-vous simples (spécification 025, R7) : à chaque personne ajoutée, déplacée ou retirée
    # d'un rendez-vous à venir ; jamais urgents.
    MEETING_ADDED = "meeting_added", "Rendez-vous"
    MEETING_MOVED = "meeting_moved", "Rendez-vous déplacé"
    MEETING_REMOVED = "meeting_removed", "Rendez-vous retiré"


# Page ouverte par une notification, si la personne y a encore accès (FR-003, FR-013).
TO_INTERVENTION = "intervention"  # fiche du bureau, sinon celle du technicien
TO_URGENT = "urgent"  # fiche de l'urgence, pour qui l'a reçue
TO_OFFICE = "office"  # fiche du bureau seulement
TO_LEAVE_REVIEW = "leave_review"  # congés à décider (Direction)
TO_MY_LEAVE = "my_leave"
TO_CHAT = "chat"  # conversation du groupe, pour un membre seulement
TO_ORDERS = "orders"  # « Bons reçus », pour le bureau
TO_WORKSITE = "worksite"  # fiche du chantier, si la personne le voit encore (lot F5)
TO_TO_PLAN = "to_plan"  # la demande d'entretien, sinon « À planifier », pour le bureau
TO_MAINTENANCE = "maintenance"  # liste des entretiens, pour le bureau
TO_HOURS_REVIEW = "hours_review"  # demandes de correction des heures, pour la Direction
TO_MY_HOURS = "my_hours"  # « Mes heures », si la personne intervient encore (lot F6)
TO_STOCK_MOVEMENTS = "stock_movements"  # mouvements du dépôt, pour le bureau (spec 017)
TO_STOCK_ARTICLE = "stock_article"  # fiche de l'article, pour le bureau, s'il existe encore
TO_VEHICLE = "vehicle"  # fiche du véhicule, pour le bureau et la Direction (lot F12)
TO_MEETING = "meeting"  # fiche du rendez-vous, si la personne y figure encore (spécification 025)


@dataclass(frozen=True)
class KindInfo:
    """``bell`` : texte de la cloche (``{number}``, ``{facts}``) ; ``device`` : texte de
    l'appareil, le type et le numéro seulement ; ``urgent`` : envoi prioritaire et court."""

    bell: str
    device: str
    target: str
    urgent: bool = False


KINDS = {
    # « Nouvelle intervention » plutôt qu'« Affectation », mot d'administration ; le numéro reste,
    # demandé dans la liste par FR-003 de la spéc. 004 (relecture du Safari d'iPhone, R-106).
    Kind.ASSIGNED: KindInfo(
        "Nouvelle intervention n° {number}{facts}",
        "Nouvelle intervention n° {number}",
        TO_INTERVENTION,
    ),
    Kind.REMOVED: KindInfo(
        "Retiré de l'intervention n° {number}{facts}", "Retrait n° {number}", TO_INTERVENTION
    ),
    Kind.MOVED: KindInfo(
        "Intervention n° {number} déplacée{facts}",
        "Intervention déplacée n° {number}",
        TO_INTERVENTION,
    ),
    Kind.CANCELLED: KindInfo(
        "Intervention n° {number} annulée{facts}",
        "Intervention annulée n° {number}",
        TO_INTERVENTION,
    ),
    Kind.REOPENED: KindInfo(
        "Intervention n° {number} rouverte{facts}",
        "Intervention rouverte n° {number}",
        TO_INTERVENTION,
    ),
    Kind.URGENT: KindInfo("Urgence n° {number}{facts}", "Urgence n° {number}", TO_URGENT, True),
    Kind.URGENT_OFFER: KindInfo(
        "Urgence à prendre n° {number}{facts}", "Urgence à prendre n° {number}", TO_URGENT, True
    ),
    Kind.URGENT_ACK: KindInfo(
        "Urgence n° {number} prise en compte{facts}",
        "Urgence prise en compte n° {number}",
        TO_OFFICE,
        True,
    ),
    Kind.URGENT_TAKEN: KindInfo(
        "Urgence n° {number} prise{facts}", "Urgence prise n° {number}", TO_OFFICE, True
    ),
    Kind.URGENT_DECLINED: KindInfo(
        "Urgence n° {number} refusée{facts}", "Urgence refusée n° {number}", TO_OFFICE, True
    ),
    Kind.URGENT_UNANSWERED: KindInfo(
        "Urgence n° {number} sans réponse", "Urgence sans réponse n° {number}", TO_OFFICE, True
    ),
    Kind.LEAVE_REQUEST: KindInfo(
        "Nouvelle demande de congé{facts}", "Nouvelle demande de congé", TO_LEAVE_REVIEW
    ),
    Kind.LEAVE_CANCELLED: KindInfo("Congé annulé{facts}", "Congé annulé", TO_LEAVE_REVIEW),
    # Texte entier composé par leave.py : « Congé accepté : … », « Absence ajoutée : … » (constat
    # R28-11, D-642) ; vers l'appareil, le geste seul (push.LEAVE_DEVICE, D-641).
    Kind.LEAVE_DECISION: KindInfo("{facts}", "Réponse à votre demande de congé", TO_MY_LEAVE),
    # Ni nom de groupe ni texte de message vers l'appareil (FR-015, SC-007) ; le nom du groupe se
    # lit à l'affichage de la cloche, pour un membre seulement.
    Kind.CHAT_MESSAGE: KindInfo("Nouveau message", "Nouveau message", TO_CHAT),
    Kind.CHAT_ADDED: KindInfo("Ajout à un groupe", "Ajout à un groupe", TO_CHAT),
    # Texte de la cloche calculé à la réception (nombre, e-mail ou dépôt et qui a déposé :
    # apps/notifications/intake.py) ; vers l'appareil, ni expéditeur, ni objet, ni fichier.
    Kind.ORDER_RECEIVED: KindInfo("{facts}", "Bon reçu", TO_ORDERS),
    # Lot F5 (D-223, FR-031) : numéros du chantier et des étapes, dates de fin ; jamais un nom,
    # une adresse ou un prix ; pas une urgence.
    Kind.WORKSITE_LATE: KindInfo(
        "Chantier n° {number} : {facts}", "Chantier en retard n° {number}", TO_WORKSITE
    ),
    # Texte de la cloche calculé au passage (objet, ou nombre : apps/notifications/maintenance.py) ;
    # vers l'appareil, le libellé seulement : ni objet, ni lieu (FR-007, FR-018).
    Kind.MAINTENANCE_DUE: KindInfo("{facts}", "Entretien à planifier", TO_TO_PLAN),
    Kind.MAINTENANCE_FAILED: KindInfo("{facts}", "Entretien non créé", TO_MAINTENANCE),
    # Lot F6 (FR-029) : à la cloche, le prénom et l'initiale de la personne et le jour ; vers
    # l'appareil, le libellé seulement : ni nom, ni message, ni réponse.
    Kind.HOURS_REQUEST: KindInfo(
        "Demande de correction des heures{facts}",
        "Demande de correction des heures",
        TO_HOURS_REVIEW,
    ),
    Kind.HOURS_ANSWER: KindInfo(
        "Réponse à votre demande de correction{facts}",
        "Réponse à votre demande de correction",
        TO_MY_HOURS,
    ),
    # Lot L6 (D-543) : texte de la cloche composé par les heures (jour et geste du bureau) ; vers
    # l'appareil, ni jour, ni nom.
    Kind.HOURS_CHANGED: KindInfo("{facts}", "Vos heures ont changé", TO_MY_HOURS),
    # Dépôt (spec 017, D-293) : texte de la cloche composé par le dépôt (quantité, unité, article
    # et personne, ou article et stock ; jamais un prix ni une adresse) ; vers l'appareil, le
    # libellé seulement.
    Kind.STOCK_TAKEN: KindInfo("{facts}", "Prise au dépôt", TO_STOCK_MOVEMENTS),
    Kind.STOCK_LOW: KindInfo("{facts}", "Stock à racheter", TO_STOCK_ARTICLE),
    # Géolocalisation (lot F12, FR-022) : à la cloche, le texte composé par ``fleet`` (seuil, nom,
    # plaque, échéance et date) ; vers l'appareil, le libellé seulement, aucun nom.
    Kind.VEHICLE_SOON: KindInfo("{facts}", "Échéance proche d'un véhicule", TO_VEHICLE),
    Kind.VEHICLE_OVERDUE: KindInfo("{facts}", "Échéance dépassée d'un véhicule", TO_VEHICLE),
    # Équipes des étapes de chantier (spec 024, FR-018, D-095, D-495) : vers l'appareil, le type
    # et le numéro seulement ; à la cloche, les étapes concernées composées par ``worksites``
    # (rang, libellé, dates, moment), jamais un nom, une adresse ni un prix.
    Kind.CREW_ADDED: KindInfo(
        "Ajout à une étape, chantier n° {number} : {facts}",
        "Ajout à une étape, chantier n° {number}",
        TO_WORKSITE,
    ),
    Kind.CREW_REMOVED: KindInfo(
        "Retrait d'une étape, chantier n° {number} : {facts}",
        "Retrait d'une étape, chantier n° {number}",
        TO_WORKSITE,
    ),
    Kind.CREW_MOVED: KindInfo(
        "Étape déplacée, chantier n° {number} : {facts}",
        "Étape déplacée, chantier n° {number}",
        TO_WORKSITE,
    ),
    Kind.SITE_CANCELLED: KindInfo(
        "Chantier annulé n° {number} : {facts}", "Chantier annulé n° {number}", TO_WORKSITE
    ),
    Kind.SITE_RESTORED: KindInfo(
        "Chantier réactivé n° {number} : {facts}", "Chantier réactivé n° {number}", TO_WORKSITE
    ),
    # Rendez-vous simples (spécification 025, R7) : à la cloche, le jour et le moment ; le titre et
    # le lieu se lisent à l'affichage, selon les droits du moment ; vers l'appareil, le libellé.
    Kind.MEETING_ADDED: KindInfo("Rendez-vous{facts}", "Rendez-vous", TO_MEETING),
    Kind.MEETING_MOVED: KindInfo("Rendez-vous déplacé{facts}", "Rendez-vous déplacé", TO_MEETING),
    Kind.MEETING_REMOVED: KindInfo("Rendez-vous retiré{facts}", "Rendez-vous retiré", TO_MEETING),
}
# Messages des équipes de chantier (spec 024) : les seuls, avec ceux des groupes, qu'un
# sous-traitant reçoit. La cloche leur ajoute le nom et la rue du chantier, comme pour une
# intervention (D-625, qui remplace D-495 dans la cloche) ; l'appareil, le type et le numéro.
CREW_KINDS = frozenset(
    {Kind.CREW_ADDED, Kind.CREW_REMOVED, Kind.CREW_MOVED, Kind.SITE_CANCELLED, Kind.SITE_RESTORED}
)
# Sur un même travail, la dernière alerte fait foi (constat R60-6) : pour chaque sorte, l'objet qui
# les relie et les sortes, plus anciennes, qu'elle rend dépassées (``services.notify``). Une étape
# n'en dépasse pas une autre : seul le chantier entier, annulé ou réactivé, dépasse ses messages.
# Les alertes du bureau (OFFICE_KINDS) attendent un geste : elles restent à part.
WORK_KINDS = frozenset(
    {
        Kind.ASSIGNED,
        Kind.REMOVED,
        Kind.MOVED,
        Kind.CANCELLED,
        Kind.REOPENED,
        Kind.URGENT,
        Kind.URGENT_OFFER,
    }
)
MEETING_KINDS = frozenset({Kind.MEETING_ADDED, Kind.MEETING_MOVED, Kind.MEETING_REMOVED})
SUPERSEDES = {
    **dict.fromkeys(WORK_KINDS, ("intervention", WORK_KINDS)),
    **dict.fromkeys(MEETING_KINDS, ("meeting", MEETING_KINDS)),
    **dict.fromkeys((Kind.SITE_CANCELLED, Kind.SITE_RESTORED), ("worksite", CREW_KINDS)),
}
# Types qu'un seul rôle reçoit (lot L6, D-549) : un compte qui quitte ce rôle perd ces lignes
# (``services.forget_reserved``). Tous les autres s'adressent à la personne elle-même ; un type
# ajouté se range d'un côté ou de l'autre (tests/notifications/test_role_change.py).
OFFICE_KINDS = frozenset(
    {
        Kind.URGENT_ACK,
        Kind.URGENT_TAKEN,
        Kind.URGENT_DECLINED,
        Kind.URGENT_UNANSWERED,
        Kind.ORDER_RECEIVED,
        Kind.MAINTENANCE_DUE,
        Kind.MAINTENANCE_FAILED,
    }
)
DIRECTION_KINDS = frozenset(
    {
        Kind.LEAVE_REQUEST,
        Kind.LEAVE_CANCELLED,
        Kind.WORKSITE_LATE,
        Kind.HOURS_REQUEST,
        Kind.STOCK_TAKEN,
        Kind.STOCK_LOW,
        Kind.VEHICLE_SOON,
        Kind.VEHICLE_OVERDUE,
    }
)
# Types regroupés en une ligne non lue par personne (nombre + 1) : chaque élément alerte
# l'appareil, étiquette ``fildeau-<id>-<nombre>`` (spec 012, research.md R4 ; spec 017, revue R5).
GROUPED = frozenset({Kind.CHAT_MESSAGE, Kind.STOCK_TAKEN, Kind.STOCK_LOW})
# Type que cette version ne connaît pas : une notification écrite par une version suivante,
# lue après un retour arrière (D-270). Son texte enregistré se lit ; aucun lien, jamais
# urgente, rien vers les appareils.
UNKNOWN_KIND = KindInfo("", "", "")


def kind_info(kind: str) -> KindInfo:
    """Lecture tolérante du type (D-270) : liste, page d'une notification et appareils.

    L'écriture reste stricte : ``services.notify`` n'écrit qu'un type de ``KINDS``.
    """
    return KINDS.get(kind, UNKNOWN_KIND)


def chat_text(count: int) -> str:
    """Ligne d'un groupe dans la cloche : « Nouveau message », « 3 nouveaux messages »."""
    return "Nouveau message" if count <= 1 else f"{count} nouveaux messages"


# Changements du planning pour un même intervenant : le plus fort l'emporte (FR-011).
PLANNING_ORDER = (Kind.REMOVED, Kind.CANCELLED, Kind.ASSIGNED, Kind.REOPENED, Kind.MOVED)


class Notification(models.Model):
    """Un message de Fildeau à une personne (FR-001) ; effacé 90 jours après (FR-008).

    Le texte ne contient ni prix, ni facturation, ni motif d'annulation ou d'« À poursuivre »
    (FR-027), ni adresse ou objet : ceux-ci se lisent à l'affichage, selon les droits du moment.
    """

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="destinataire",
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField("type", max_length=24, choices=Kind.choices)
    intervention = models.ForeignKey(
        "interventions.Intervention",
        verbose_name="intervention",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    dispatch = models.ForeignKey(
        "UrgentDispatch",
        verbose_name="envoi d'urgence",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    leave = models.ForeignKey(
        "staff.LeaveRequest",
        verbose_name="congé",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    chat_group = models.ForeignKey(
        "chat.Group",
        verbose_name="groupe de discussion",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    # Messages regroupés dans la ligne d'un groupe (« 3 nouveaux messages »), prises au dépôt ou
    # changements des heures d'un jour ; 1 pour les autres types. Valeur par défaut aussi dans la
    # base : la version encore en service pendant la mise en ligne écrit ses lignes sans cette
    # colonne (D-071).
    count = models.PositiveIntegerField("nombre de messages", default=1, db_default=1)
    worksite = models.ForeignKey(
        "worksites.Worksite",
        verbose_name="chantier",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Dépôt (spec 017) : l'article d'une alerte « Stock à racheter », ouvert depuis la cloche ;
    # nommé par sa chaîne, sans import (tests/test_boundaries.py).
    stock_article = models.ForeignKey(
        "stock.Article",
        verbose_name="article du dépôt",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Dépôt (D-686) : les prises que la ligne annonce ; celle qu'on annule s'y lit comme annulée.
    stock_takes = models.ManyToManyField(
        "stock.Movement", verbose_name="prises annoncées", blank=True, related_name="+"
    )
    # Géolocalisation (lot F12) : le véhicule d'une alerte d'échéance, ouvert depuis la cloche ;
    # nommé par sa chaîne, sans import (tests/test_boundaries.py).
    vehicle = models.ForeignKey(
        "fleet.Vehicle",
        verbose_name="véhicule",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Rendez-vous simples (spécification 025, R7) : le rendez-vous, ouvert depuis la cloche ; son
    # titre et son lieu se lisent à l'affichage, selon les droits du moment, jamais dans le texte.
    meeting = models.ForeignKey(
        "interventions.Meeting",
        verbose_name="rendez-vous",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
    )
    # Heures changées par le bureau (lot L6, D-543) : « Mes heures » s'ouvre sur la semaine de ce
    # jour.
    hours_day = models.DateField("jour des heures", null=True, blank=True)
    text = models.CharField("texte", max_length=MAX_TEXT)
    # Ce que la personne savait à l'envoi (D-625) : objet et rue de l'intervention, titre et lieu
    # du rendez-vous, nom et rue du chantier ; montrés à la place des valeurs du moment, même
    # quand elle n'y a plus accès ; jamais vers l'appareil.
    title = models.CharField(
        "objet à l'envoi", max_length=MAX_TEXT, blank=True, default="", db_default=""
    )
    place = models.CharField(
        "lieu à l'envoi", max_length=MAX_TEXT, blank=True, default="", db_default=""
    )
    created_at = models.DateTimeField("créée le", default=timezone.now)
    read_at = models.DateTimeField("lue le", null=True, blank=True)

    class Meta:
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["recipient", "-created_at"], name="notifications_recipient_recent"
            ),
            models.Index(
                fields=["recipient"],
                condition=Q(read_at__isnull=True),
                name="notifications_unread",
            ),
            models.Index(fields=["created_at"], name="notifications_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=Kind.values), name="notifications_notification_kind_valid"
            ),
            # Une seule ligne non lue par personne et par groupe (D-235) : filet de sûreté, le
            # verrou du groupe sérialise déjà les envois d'un groupe (spec 012, research.md R4).
            models.UniqueConstraint(
                fields=["recipient", "chat_group"],
                condition=Q(kind=Kind.CHAT_MESSAGE, read_at__isnull=True),
                name="notifications_chat_one_unread",
            ),
            # Une seule ligne de prises non lue par personne (spec 017, D-293) : filet de sûreté,
            # le verrou consultatif « STOC » sérialise déjà les regroupements.
            models.UniqueConstraint(
                fields=["recipient"],
                condition=Q(kind=Kind.STOCK_TAKEN, read_at__isnull=True),
                name="notifications_stock_one_unread",
            ),
        ]

    def __str__(self) -> str:
        return f"notification {self.pk}"

    @property
    def info(self) -> KindInfo:
        return kind_info(self.kind)

    @property
    def is_read(self) -> bool:
        return self.read_at is not None


class Device(models.Model):
    """Un appareil (navigateur) qui reçoit les notifications d'un compte (FR-004, D-218).

    Un abonnement appartient à un seul compte : activé par un autre compte sur le même
    navigateur, il passe à ce compte. Retiré sur une réponse 404 ou 410 du service et quand le
    compte est désactivé (FR-007).
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="compte",
        on_delete=models.CASCADE,
        related_name="push_devices",
    )
    endpoint = models.CharField("adresse du service", max_length=1000, unique=True)
    p256dh = models.CharField("clé de l'abonnement", max_length=100)
    auth = models.CharField("valeur d'authentification", max_length=40)
    name = models.CharField("nom", max_length=60)
    activated_at = models.DateTimeField("activé le", default=timezone.now)
    last_success_at = models.DateTimeField("dernier envoi réussi", null=True, blank=True)
    last_failure_at = models.DateTimeField("dernier envoi en échec", null=True, blank=True)

    class Meta:
        verbose_name = "appareil"
        verbose_name_plural = "appareils"
        ordering = ["-activated_at", "-pk"]

    def __str__(self) -> str:
        return f"appareil {self.pk}"

    @property
    def failing(self) -> bool:
        """Le dernier envoi n'est pas arrivé (montré dans « Mes appareils »)."""
        if self.last_failure_at is None:
            return False
        return self.last_success_at is None or self.last_failure_at > self.last_success_at


class Mode(models.TextChoices):
    DESIGNATED = "designated", "Intervenant désigné"
    TEAM = "team", "Proposée à l'équipe"


class State(models.TextChoices):
    SENT = "sent", "Envoyée"
    PROPOSED = "proposed", "Proposée à l'équipe"
    ACKNOWLEDGED = "acknowledged", "Prise en compte"
    DECLINED = "declined", "Refusée"
    TAKEN = "taken", "Prise"
    WITHDRAWN = "withdrawn", "Retirée"
    REPLACED = "replaced", "Remplacée"
    CLOSED = "closed", "Fermée"


# Ouverts : au tableau de bord, au planning, sur la fiche ; en attente : alerte et renvoi.
OPEN_STATES = (State.SENT, State.PROPOSED, State.ACKNOWLEDGED, State.DECLINED, State.TAKEN)
WAITING_STATES = (State.SENT, State.PROPOSED)


class UrgentDispatch(models.Model):
    """Un envoi d'urgence (FR-014 à FR-022) : gardé avec l'intervention, jamais effacé (B-77).

    Seul ``urgent`` écrit ces lignes (revue technique, R1). « Sans réponse » n'est pas un état
    enregistré : un envoi en attente dont ``alert_due_at`` est passé.
    """

    intervention = models.ForeignKey(
        "interventions.Intervention",
        verbose_name="intervention",
        on_delete=models.PROTECT,
        related_name="urgent_dispatches",
    )
    mode = models.CharField("mode", max_length=10, choices=Mode.choices)
    state = models.CharField("état", max_length=12, choices=State.choices)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="envoyée par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    sent_at = models.DateTimeField("envoyée le", default=timezone.now)
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="intervenant",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Désigné ; pour une proposition, celui qui l'a prise.",
    )
    starts_at = models.DateTimeField("début", null=True, blank=True)
    duration_minutes = models.PositiveSmallIntegerField("durée estimée", default=DEFAULT_DURATION)
    message = models.CharField("message", max_length=MAX_MESSAGE, blank=True, default="")
    recipients = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name="destinataires", related_name="+"
    )
    alert_delay = models.PositiveSmallIntegerField("délai d'alerte (minutes)")
    alert_due_at = models.DateTimeField("alerte prévue à")
    alerted_at = models.DateTimeField("alerte envoyée le", null=True, blank=True)
    resent_at = models.DateTimeField("renvoyée le", null=True, blank=True)
    answered_at = models.DateTimeField("réponse le", null=True, blank=True)
    answer_reason = models.CharField(
        "raison", max_length=MAX_MESSAGE, blank=True, default="", help_text="« Je ne peux pas »."
    )
    closed_at = models.DateTimeField("fermée le", null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="fermée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        verbose_name = "envoi d'urgence"
        verbose_name_plural = "envois d'urgence"
        ordering = ["-sent_at", "-pk"]
        indexes = [
            models.Index(
                fields=["state", "alert_due_at"],
                condition=Q(alerted_at__isnull=True),
                name="notifications_dispatch_due",
            ),
        ]
        constraints = [
            # Une seule urgence ouverte par intervention : deux envois en même temps, un passe.
            models.UniqueConstraint(
                fields=["intervention"],
                condition=Q(state__in=OPEN_STATES),
                name="notifications_dispatch_one_open",
            ),
            models.CheckConstraint(
                condition=Q(mode__in=Mode.values), name="notifications_dispatch_mode_valid"
            ),
            models.CheckConstraint(
                condition=Q(state__in=State.values), name="notifications_dispatch_state_valid"
            ),
            models.CheckConstraint(
                condition=~Q(mode=Mode.DESIGNATED) | Q(worker__isnull=False),
                name="notifications_dispatch_designated_worker",
            ),
            models.CheckConstraint(
                condition=Q(alert_delay__gte=MIN_ALERT_DELAY, alert_delay__lte=MAX_ALERT_DELAY),
                name="notifications_dispatch_alert_delay_range",
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__gte=30, duration_minutes__lte=480),
                name="notifications_dispatch_duration_range",
            ),
        ]

    def __str__(self) -> str:
        return f"envoi d'urgence {self.pk}"

    @property
    def is_open(self) -> bool:
        return self.state in OPEN_STATES

    @property
    def is_waiting(self) -> bool:
        return self.state in WAITING_STATES

    def is_late(self, now=None) -> bool:
        """En attente au-delà du délai : « Sans réponse », calculé à l'affichage (FR-021)."""
        return self.is_waiting and (now or timezone.now()) >= self.alert_due_at


class NotificationSettings(models.Model):
    """Réglage du délai d'alerte (FR-021, D-219) : une seule ligne, créée à la première lecture."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    alert_delay = models.PositiveSmallIntegerField(
        "délai d'alerte (minutes)", default=DEFAULT_ALERT_DELAY
    )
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
        verbose_name = "réglage des notifications"
        verbose_name_plural = "réglages des notifications"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="notifications_settings_single_row"),
            models.CheckConstraint(
                condition=Q(alert_delay__gte=MIN_ALERT_DELAY, alert_delay__lte=MAX_ALERT_DELAY),
                name="notifications_settings_alert_delay_range",
            ),
        ]

    def __str__(self) -> str:
        return "réglage des notifications"

    @classmethod
    def load(cls) -> NotificationSettings:
        found, _ = cls.objects.get_or_create(pk=1)
        return found
