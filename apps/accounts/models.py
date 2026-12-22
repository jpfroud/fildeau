from datetime import date

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.audit import record
from apps.core.normalize import NAME_KEY_LENGTH, name_key

from . import devices


class Role(models.TextChoices):
    DIRECTION = "direction", "Direction"
    BUREAU = "bureau", "Bureau"
    TECHNICIEN = "technicien", "Technicien"
    # Lot F11 (D-305) : une personne d'une entreprise extérieure, sur ses chantiers seulement.
    SOUS_TRAITANT = "sous_traitant", "Sous-traitant"


# Rôles des employés : les formulaires et la commande des comptes ne proposent que ceux-ci ;
# un sous-traitant se crée par ses pages (apps/subcontractors), jamais par un compte (FR-005).
STAFF_ROLES = (Role.DIRECTION, Role.BUREAU, Role.TECHNICIEN)

# Politiques ouvertes à un sous-traitant dont l'accès court (D-306) ; toute autre lui est
# fermée, et toutes le sont quand son accès a pris fin (D-303).
SUBCONTRACTOR_POLICIES = frozenset({"authenticated", "subcontractor", "worksite"})

# Fin d'accès (D-303, FR-011) : refus de la connexion et fermeture de la session.
ACCESS_ENDED_CODE = "access_ended"
ACCESS_ENDED = "Votre accès a pris fin le {}. Demandez au bureau de le prolonger."

COMPANY_NAME_TAKEN = "Une autre entreprise porte déjà ce nom."
COMPANY_NAME_EMPTY = "Indiquez le nom de l'entreprise."


def normalize_username(value) -> str:
    return (value or "").strip().lower()


class FildeauUserQuerySet(models.QuerySet):
    def staff(self):
        """Comptes du personnel : tous sauf les sous-traitants (« Employés », « Congés »,
        fiches d'employé et de compte, responsable d'un chantier ; revue technique R6)."""
        return self.exclude(role=Role.SOUS_TRAITANT)

    def with_open_access(self, today: date):
        """Sans les sous-traitants dont l'accès a pris fin (les autres comptes n'ont pas de
        fin d'accès : contrainte ``accounts_user_subcontractor_fields``)."""
        return self.filter(Q(access_ends_on__isnull=True) | Q(access_ends_on__gte=today))

    def reachable(self, today: date):
        """Comptes qui peuvent recevoir une notification : actifs, accès en cours (R10)."""
        return self.filter(is_active=True).with_open_access(today)


class FildeauUserManager(UserManager.from_queryset(FildeauUserQuerySet)):
    def get_by_natural_key(self, username):
        return self.get(**{self.model.USERNAME_FIELD: normalize_username(username)})

    def create_user(self, username, email=None, password=None, **extra_fields):
        # « Intervient sur le terrain » : vrai par défaut pour un technicien (data-model.md).
        extra_fields.setdefault("is_field_worker", extra_fields.get("role") == Role.TECHNICIEN)
        return super().create_user(username, email, password, **extra_fields)


class User(AbstractUser):
    """Compte individuel. Aucun compte partagé ; l'administration Django n'est pas utilisée."""

    role = models.CharField("rôle", max_length=20, choices=Role.choices)
    is_field_worker = models.BooleanField(
        "intervient sur le terrain",
        default=False,
        help_text="Peut être affecté aux interventions.",
    )
    must_change_password = models.BooleanField("doit changer son mot de passe", default=False)
    sessions_revoked_at = models.DateTimeField(
        "sessions fermées le",
        null=True,
        blank=True,
        help_text="Toute session ouverte avant cette date est refusée.",
    )
    # Lot F11 (data-model.md) : entreprise et fin d'accès d'un sous-traitant, vides pour un
    # employé (contrainte ``accounts_user_subcontractor_fields``).
    company = models.ForeignKey(
        "Company",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="subcontractors",
        verbose_name="entreprise",
    )
    access_ends_on = models.DateField(
        "fin d'accès",
        null=True,
        blank=True,
        help_text="Dernier jour d'accès, inclus (jour de Genève).",
    )
    phone = models.CharField("téléphone", max_length=30, blank=True, default="", db_default="")

    objects = FildeauUserManager()

    REQUIRED_FIELDS = ["role"]

    class Meta:
        verbose_name = "compte"
        verbose_name_plural = "comptes"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(username=Lower("username")),
                name="accounts_user_username_lowercase",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values),
                name="accounts_user_role_valid",
            ),
            # Un sous-traitant a toujours une entreprise et une fin d'accès, et n'intervient
            # jamais « sur le terrain » des interventions ; un employé n'a ni l'une ni l'autre.
            models.CheckConstraint(
                condition=(
                    Q(
                        role="sous_traitant",
                        company__isnull=False,
                        access_ends_on__isnull=False,
                        is_field_worker=False,
                    )
                    | (
                        ~Q(role="sous_traitant")
                        & Q(company__isnull=True, access_ends_on__isnull=True)
                    )
                ),
                name="accounts_user_subcontractor_fields",
            ),
        ]

    def save(self, *args, **kwargs):
        self.username = normalize_username(self.username)
        super().save(*args, **kwargs)

    @property
    def is_subcontractor(self) -> bool:
        return self.role == Role.SOUS_TRAITANT

    def access_open(self, today: date | None = None) -> bool:
        """Vrai pour un employé ; pour un sous-traitant, jusqu'à sa fin d'accès incluse, au
        jour de Genève (D-303) : le lendemain à 0 h, tout lui est fermé."""
        if not self.is_subcontractor:
            return True
        today = today or timezone.localdate()
        return self.access_ends_on is not None and today <= self.access_ends_on

    def access_ended_message(self) -> str:
        """« Votre accès a pris fin le 31.12.2026. Demandez au bureau de le prolonger. »"""
        return ACCESS_ENDED.format(self.access_ends_on.strftime("%d.%m.%Y"))

    def allows(self, policy: str) -> bool:
        """Politique d'accès d'une vue (apps.core.policies), vérifiée côté serveur."""
        if not self.is_active:
            return False
        if self.is_subcontractor:
            return self.access_open() and policy in SUBCONTRACTOR_POLICIES
        if policy == "authenticated":
            return True
        if policy == "direction":
            return self.role == Role.DIRECTION
        if policy == "office":
            return self.role in {Role.DIRECTION, Role.BUREAU}
        if policy == "field":
            return self.is_field_worker
        if policy == "office_or_field":
            return self.allows("office") or self.allows("field")
        if policy == "worksite":
            # Fichiers des chantiers (D-306) : le bureau, le terrain, ou un sous-traitant ;
            # la vue décide ensuite par l'objet (chantier visible, document montré).
            return self.allows("office_or_field")
        return False

    def close_sessions(self, *changed: str) -> None:
        """Ferme toute session ouverte de ce compte et retire ses appareils des notifications
        (téléphone perdu, D-541), en un seul enregistrement avec les champs ``changed``. À
        appeler dans une transaction."""
        self.sessions_revoked_at = timezone.now()
        self.save(update_fields=[*changed, "sessions_revoked_at"])
        devices.forget(self)

    def set_provisional_password(self, password: str) -> None:
        """Mot de passe provisoire donné par le bureau ou la Direction : à changer à la
        connexion suivante ; toute session ouverte est fermée (revue technique R1)."""
        self.set_password(password)
        self.must_change_password = True
        self.close_sessions("password", "must_change_password")

    @property
    def is_office(self) -> bool:
        """Bureau ou Direction : écrans du bureau (demandes, répertoire)."""
        return self.allows("office")

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.username


class CompanyManager(models.Manager):
    def for_name(self, name, trade="", *, actor) -> Company:
        """Entreprise de ce nom, reprise par la clé de son nom ou créée (R7, FR-006).

        « Sanitaire  Exemple » reprend « sanitaire exemple ». Deux créations simultanées du
        même nom : la seconde bute sur la clé unique, dans un point de sauvegarde, et relit
        l'entreprise de la première (elle ne crée rien et n'écrit rien au journal)."""
        name = (name or "").strip()
        key = name_key(name)
        if not key:
            raise ValidationError(COMPANY_NAME_EMPTY)
        found = self.filter(name_key=key).first()
        if found is not None:
            return found
        try:
            with transaction.atomic():
                company = self.create(name=name, trade=(trade or "").strip(), created_by=actor)
        except IntegrityError:
            return self.get(name_key=key)
        record(
            "company.create",
            actor=actor,
            object_type="company",
            object_id=company.pk,
            new_value=company.name,
        )
        return company


class Company(models.Model):
    """Entreprise d'un ou de plusieurs sous-traitants (lot F11, D-305), montrée dans le
    Répertoire. Jamais supprimée : ses sous-traitants la gardent (``PROTECT``)."""

    COMPANY_FIELDS = ("name", "trade", "phone", "email", "address", "notes")

    name = models.CharField("nom", max_length=120)
    name_key = models.CharField("nom normalisé", max_length=NAME_KEY_LENGTH, editable=False)
    trade = models.CharField("métier", max_length=80, blank=True)
    phone = models.CharField("téléphone", max_length=30, blank=True)
    email = models.EmailField("e-mail", blank=True)
    address = models.CharField("adresse", max_length=200, blank=True)
    notes = models.TextField("remarques", blank=True)
    created_at = models.DateTimeField("créée le", auto_now_add=True)
    created_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name="créée par"
    )

    objects = CompanyManager()

    class Meta:
        verbose_name = "entreprise"
        verbose_name_plural = "entreprises"
        ordering = ["name_key"]
        constraints = [
            models.UniqueConstraint(fields=["name_key"], name="accounts_company_name_key_unique"),
            models.CheckConstraint(
                condition=~Q(name_key=""), name="accounts_company_name_key_not_empty"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.name = (self.name or "").strip()
        self.name_key = name_key(self.name)
        super().save(*args, **kwargs)

    def update_from(self, data: dict, *, actor) -> list[str]:
        """Fiche modifiée depuis le Répertoire ; clé recalculée (R7). Le nom d'une autre
        entreprise est refusé (erreur du champ « nom ») et l'objet reste tel qu'il était.
        Rend les champs changés."""
        values = {field: data[field] or "" for field in self.COMPANY_FIELDS if field in data}
        if "name" in values:
            values["name"] = values["name"].strip()
        changed = [field for field, value in values.items() if value != getattr(self, field)]
        if not changed:
            return []
        key = name_key(values.get("name", self.name))
        if not key:
            raise ValidationError({"name": COMPANY_NAME_EMPTY})
        if Company.objects.filter(name_key=key).exclude(pk=self.pk).exists():
            raise ValidationError({"name": COMPANY_NAME_TAKEN})
        for field in changed:
            setattr(self, field, values[field])
        try:
            with transaction.atomic():
                self.save()
        except IntegrityError as error:
            # Même nom enregistré entre-temps par une autre modification.
            self.refresh_from_db()
            raise ValidationError({"name": COMPANY_NAME_TAKEN}) from error
        record(
            "company.update",
            actor=actor,
            object_type="company",
            object_id=self.pk,
            field=", ".join(changed),
        )
        return changed


class TwoFactor(models.Model):
    """Double authentification d'un compte (lot T2, D-160 à D-169) : règles dans ``two_factor``.

    Les secrets sont des jetons chiffrés (clé dérivée de la clé secrète Django), jamais en
    clair ; une ligne sans secret actif est un compte sans application (date limite éventuelle).
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="two_factor",
        verbose_name="compte",
    )
    secret = models.TextField("application active (chiffrée)", blank=True)
    confirmed_at = models.DateTimeField("activée le", null=True, blank=True)
    pending_secret = models.TextField("application en attente (chiffrée)", blank=True)
    last_step = models.BigIntegerField("dernière période acceptée", default=0)
    deadline = models.DateTimeField("à activer avant le", null=True, blank=True)
    failures = models.PositiveSmallIntegerField("codes faux de suite", default=0)
    last_failure_at = models.DateTimeField("dernier code faux le", null=True, blank=True)

    class Meta:
        verbose_name = "double authentification"
        verbose_name_plural = "doubles authentifications"
        constraints = [
            models.CheckConstraint(
                condition=(
                    # "" = aucun secret (Bandit B106 : pas un mot de passe écrit en dur).
                    models.Q(secret="", confirmed_at__isnull=True)  # nosec B106
                    | (~models.Q(secret="") & models.Q(confirmed_at__isnull=False))  # nosec B106
                ),
                name="accounts_twofactor_secret_confirmed",
            ),
        ]

    def __str__(self) -> str:
        return f"double authentification de {self.user_id}"


class RecoveryCode(models.Model):
    """Code de secours : seulement son empreinte (HMAC salé, clé dérivée) ; usage unique."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="recovery_codes",
        verbose_name="compte",
    )
    salt = models.CharField("sel", max_length=32)
    digest = models.CharField("empreinte", max_length=64)
    created_at = models.DateTimeField("créé le", auto_now_add=True)
    used_at = models.DateTimeField("utilisé le", null=True, blank=True)

    class Meta:
        verbose_name = "code de secours"
        verbose_name_plural = "codes de secours"

    def __str__(self) -> str:
        return f"code de secours {self.pk} de {self.user_id}"
