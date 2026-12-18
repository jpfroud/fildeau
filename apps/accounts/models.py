from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower


class Role(models.TextChoices):
    DIRECTION = "direction", "Direction"
    BUREAU = "bureau", "Bureau"
    TECHNICIEN = "technicien", "Technicien"


def normalize_username(value) -> str:
    return (value or "").strip().lower()


class FildeauUserManager(UserManager):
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
        ]

    def save(self, *args, **kwargs):
        self.username = normalize_username(self.username)
        super().save(*args, **kwargs)

    def allows(self, policy: str) -> bool:
        """Politique d'accès d'une vue (apps.core.policies), vérifiée côté serveur."""
        if not self.is_active:
            return False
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
        return False

    @property
    def is_office(self) -> bool:
        """Bureau ou Direction : écrans du bureau (demandes, répertoire)."""
        return self.allows("office")

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.username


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
