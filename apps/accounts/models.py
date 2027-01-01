from datetime import date, datetime, timedelta

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.db.models.functions import Lower, Now
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.core.normalize import NAME_KEY_LENGTH, name_key

from . import devices, lockout


class Role(models.TextChoices):
    DIRECTION = "direction", "Direction"
    BUREAU = "bureau", "Bureau"
    TECHNICIEN = "technicien", "Technicien"
    # Lot F11 (D-305) : une personne d'une entreprise extérieure, sur ses chantiers seulement.
    SOUS_TRAITANT = "sous_traitant", "Sous-traitant"


# Rôles des employés : les formulaires et la commande des comptes ne proposent que ceux-ci ;
# un sous-traitant se crée par ses pages (apps/subcontractors), jamais par un compte (FR-005).
STAFF_ROLES = (Role.DIRECTION, Role.BUREAU, Role.TECHNICIEN)
# Rôles du bureau : politique « office », et sessions fermées pour qui reçoit l'un d'eux (D-551).
OFFICE_ROLES = frozenset({Role.DIRECTION, Role.BUREAU})

# Politiques ouvertes à un sous-traitant dont l'accès court (D-306) ; toute autre lui est
# fermée, et toutes le sont quand son accès a pris fin (D-303).
SUBCONTRACTOR_POLICIES = frozenset({"authenticated", "subcontractor", "worksite"})

# Compte qui n'entre plus, même avec le bon mot de passe (``User.refusal``) : connexion refusée et
# session fermée. Fin d'accès (D-303, FR-011) ou mot de passe provisoire pas changé à temps (D-556).
REFUSED_CODE = "refused"
ACCESS_ENDED = "Votre accès a pris fin le {}. Demandez au bureau de le prolonger."
# Employé parti (D-868) : dit à partir du lendemain de son dernier jour.
LAST_DAY_PASSED = (
    "Votre dernier jour était le {}\u00a0: votre accès est fermé. Demandez à la Direction si "
    "besoin."
)
ACCOUNT_CLOSED = "Ce compte est désactivé\u00a0: demandez {}."
# Au journal, « Mettre fin à l'accès » : fermé tout de suite, la veille devient son dernier jour.
END_ACCESS = "subcontractor.end_access"
PROVISIONAL_AGE = timedelta(days=30)


def provisional_change(since: datetime) -> str:
    """La règle d'un mot de passe provisoire, la même phrase partout (constat R45-4, D-843)."""
    until = timezone.localtime(since + PROVISIONAL_AGE)
    return f"à changer à la première connexion, avant le {until:%d.%m.%Y}"


PROVISIONAL_ENDED = (
    "Votre mot de passe provisoire n'est plus valable : il fallait le changer dans les "
    f"{PROVISIONAL_AGE.days} jours. Demandez-en un nouveau {{}}."
)

COMPANY_NAME_TAKEN = "Une autre entreprise porte déjà ce nom."
COMPANY_NAME_EMPTY = "Indiquez le nom de l'entreprise."


def normalize_username(value) -> str:
    return (value or "").strip().lower()


def access_end_days(people) -> dict[int, date]:
    """Jour où l'accès de chaque sous-traitant a pris fin, tel qu'il se lit (recette R40-6, D-685) :
    celui du geste « Mettre fin à l'accès », où il travaillait encore ; sinon son dernier jour. Une
    lecture du journal pour tous."""
    ends = {person.pk: person.access_ends_on for person in people if person.access_ends_on}
    gestures = AuditEntry.objects.filter(
        action=END_ACCESS, object_type="account", object_id__in=[str(pk) for pk in ends]
    )
    closed = {
        (int(pk), timezone.localdate(at)) for pk, at in gestures.values_list("object_id", "at")
    }
    after = {pk: day + timedelta(days=1) for pk, day in ends.items()}
    return {pk: after[pk] if (pk, after[pk]) in closed else ends[pk] for pk in ends}


def here_q(prefix: str = "", today: date | None = None) -> Q:
    """Comptes qui entrent encore ce jour-là, en base (``User.still_here``) : actifs, sans fin
    d'accès passée (D-303) ni dernier jour passé (D-868). ``prefix`` : « user__ » depuis une autre
    table. À lire partout où une personne est proposée ou prévenue : entre 0 h et la purge de la
    nuit, un employé parti a encore ``is_active``."""
    today = today or timezone.localdate()
    found = Q(**{f"{prefix}is_active": True})
    for name in ("access_ends_on", "last_day"):
        field = f"{prefix}{name}"
        found &= Q(**{f"{field}__isnull": True}) | Q(**{f"{field}__gte": today})
    return found


class FildeauUserQuerySet(models.QuerySet):
    def staff(self):
        """Comptes du personnel : tous sauf les sous-traitants (« Employés », « Congés »,
        fiches d'employé et de compte, responsable d'un chantier ; revue technique R6)."""
        return self.exclude(role=Role.SOUS_TRAITANT)

    def with_open_access(self, today: date):
        """Sans les sous-traitants dont l'accès a pris fin, ni les employés dont le dernier jour
        est passé (D-868)."""
        return self.filter(
            Q(access_ends_on__isnull=True) | Q(access_ends_on__gte=today),
            Q(last_day__isnull=True) | Q(last_day__gte=today),
        )

    def reachable(self, today: date | None = None):
        """Comptes qui entrent encore, donc à prévenir ou à proposer : actifs, accès en cours
        (R10)."""
        return self.filter(here_q(today=today))

    def shown_to_office(self):
        """Employés que le Bureau voit (R10, complétée par D-868) : les comptes actifs et les
        employés archivés, qui ont une date de sortie ; un compte seulement désactivé reste à la
        Direction."""
        return self.filter(Q(is_active=True) | Q(last_day__isnull=False))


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
    # D-556 : la base date elle-même les comptes déjà créés (le délai part de la mise en ligne) et
    # ceux que la version précédente crée pendant un déploiement.
    provisional_since = models.DateTimeField(
        "mot de passe provisoire donné le",
        default=timezone.now,
        db_default=Now(),
        help_text="Ne compte que tant que le mot de passe est à changer.",
    )
    # D-555 : essais du mot de passe actuel, demandé pour le changer (``waiting``).
    password_failures = models.PositiveSmallIntegerField(
        "mots de passe actuels faux de suite", default=0, db_default=0
    )
    last_password_failure_at = models.DateTimeField(
        "dernier mot de passe actuel faux le", null=True, blank=True
    )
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
    # Départ d'un employé (D-868) ; jamais pour un sous-traitant, qui a ``access_ends_on``
    # (contrainte ``accounts_user_last_day_staff``).
    last_day = models.DateField(
        "dernier jour dans l'entreprise",
        null=True,
        blank=True,
        help_text="Dernier jour d'accès, inclus (jour de Genève).",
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
            models.CheckConstraint(
                condition=Q(last_day__isnull=True) | ~Q(role="sous_traitant"),
                name="accounts_user_last_day_staff",
            ),
        ]

    def save(self, *args, **kwargs):
        self.username = normalize_username(self.username)
        super().save(*args, **kwargs)

    @property
    def is_subcontractor(self) -> bool:
        return self.role == Role.SOUS_TRAITANT

    def access_open(self, today: date | None = None) -> bool:
        """Pour un sous-traitant, jusqu'à sa fin d'accès incluse, au jour de Genève (D-303) : le
        lendemain à 0 h, tout lui est fermé. Pour un employé, pareil avec son dernier jour, s'il
        en a un (D-868)."""
        today = today or timezone.localdate()
        if not self.is_subcontractor:
            return self.last_day is None or today <= self.last_day
        return self.access_ends_on is not None and today <= self.access_ends_on

    def still_here(self, today: date | None = None) -> bool:
        """Compte actif dont l'accès court : la règle de ``here_q``, pour un compte déjà lu."""
        return self.is_active and self.access_open(today)

    @property
    def has_left(self) -> bool:
        """Employé dont le dernier jour est passé, la purge de la nuit faite ou non (D-868)."""
        return self.last_day is not None and timezone.localdate() > self.last_day

    @property
    def is_archived(self) -> bool:
        """Employé avec une date de sortie, qui n'entre plus : « Anciens employés » (D-868)."""
        return self.last_day is not None and not self.still_here()

    @property
    def departure(self) -> str:
        """« parti le 31.12.2026 », ou « départ le 31.12.2026 » avant ; vide sans date."""
        if self.last_day is None:
            return ""
        return f"{'parti' if self.has_left else 'départ'} le {self.last_day:%d.%m.%Y}"

    def access_ended_message(self) -> str:
        """« Votre accès a pris fin le 31.12.2026. Demandez au bureau de le prolonger. »"""
        return ACCESS_ENDED.format(access_end_days([self])[self.pk].strftime("%d.%m.%Y"))

    @property
    def provisional_until(self) -> datetime | None:
        """Fin du délai pour changer un mot de passe provisoire (D-556) ; ``None`` sinon."""
        return self.provisional_since + PROVISIONAL_AGE if self.must_change_password else None

    @property
    def provisional_ended(self) -> bool:
        until = self.provisional_until
        return until is not None and timezone.now() >= until

    def provisional_ended_message(self) -> str:
        """Dit à qui en demander un nouveau : à la Direction, qui seule en donne un à un employé
        (FR-006), ou au bureau, qui gère les sous-traitants (D-300)."""
        return PROVISIONAL_ENDED.format("au bureau" if self.is_subcontractor else "à la Direction")

    def closed_message(self) -> str:
        """« Ce compte est désactivé : demandez à la Direction. » (R58-6)"""
        return ACCOUNT_CLOSED.format("au bureau" if self.is_subcontractor else "à la Direction")

    def refusal(self) -> str:
        """Pourquoi ce compte n'entre plus, même avec le bon mot de passe ; vide s'il entre. Dit
        après un mot de passe juste seulement, ou à la personne dont la session se ferme."""
        if self.has_left:
            return LAST_DAY_PASSED.format(self.last_day.strftime("%d.%m.%Y"))
        if not self.is_active:
            return self.closed_message()
        if not self.access_open():
            return self.access_ended_message()
        return self.provisional_ended_message() if self.provisional_ended else ""

    def allows(self, policy: str) -> bool:
        """Politique d'accès d'une vue (apps.core.policies), vérifiée côté serveur."""
        if not self.still_here():
            return False
        if self.is_subcontractor:
            return policy in SUBCONTRACTOR_POLICIES
        if policy == "authenticated":
            return True
        if policy == "direction":
            return self.role == Role.DIRECTION
        if policy == "office":
            return self.role in OFFICE_ROLES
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
        connexion suivante, dans les 30 jours (D-556) ; toute session ouverte est fermée (revue
        technique R1), les appareils quittent les notifications (D-541), et la personne entre
        aussitôt : l'attente du mot de passe actuel est levée (D-555), la connexion débloquée
        (D-712)."""
        self.set_password(password)
        self.must_change_password = True
        self.provisional_since = timezone.now()
        self.password_failures = 0
        self.last_password_failure_at = None
        self.close_sessions(
            "password",
            "must_change_password",
            "provisional_since",
            "password_failures",
            "last_password_failure_at",
        )
        lockout.forget(self.username)

    @property
    def is_office(self) -> bool:
        """Bureau ou Direction : écrans du bureau (demandes, répertoire)."""
        return self.allows("office")

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.username


USERNAME_TAKEN = "Cet identifiant existe déjà."
# Il reste toujours une personne de la Direction (D-868) : sans elle, plus personne ne gère les
# comptes. Une personne dont le départ est déjà noté ne compte pas.
LAST_DIRECTION = (
    "Personne d'autre de la Direction ne resterait dans l'entreprise : donnez d'abord ce rôle à "
    "quelqu'un d'autre."
)


def lock_departures(pk: int) -> None:
    """Verrouille ce compte et ceux de la Direction, toujours dans le même ordre : deux personnes
    de la Direction qui s'archivent l'une l'autre au même instant passent l'une après l'autre. À
    appeler dans une transaction, avant de lire le compte."""
    accounts = User.objects.select_for_update(of=("self",), no_key=True).order_by("pk")
    list(accounts.filter(Q(pk=pk) | Q(role=Role.DIRECTION)).values_list("pk", flat=True))


def is_last_direction(account) -> bool:
    """Seul compte actif de la Direction sans date de sortie."""
    staying = User.objects.filter(role=Role.DIRECTION, is_active=True, last_day__isnull=True)
    return staying.filter(pk=account.pk).exists() and not staying.exclude(pk=account.pk).exists()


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
