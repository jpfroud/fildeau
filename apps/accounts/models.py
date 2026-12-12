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
