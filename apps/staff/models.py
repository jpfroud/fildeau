"""Employés, congés et jours fériés (lot F4, spec 010, data-model.md).

Couche au-dessus du planning (D-180) : les absences et les couleurs de planning restent celles
de 002 (``apps.interventions``), lues et écrites par ses fonctions, sans migration chez elle.
Aucune donnée de santé : les motifs restent ceux du planning (Congé, Formation, Autre).
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Mod
from django.db.models.lookups import Exact
from django.utils import timezone

from apps.core.dates import YEARS
from apps.core.templatetags.texts import MONTHS
from apps.core.uploads import EXTENSIONS, MEGABYTE, PDF
from apps.interventions.models import ABSENCE_PERIODS

PERIODS = [value for value, _ in ABSENCE_PERIODS]
ACTIVITY_RATES = list(range(5, 101, 5))
RETENTION_YEARS = (2, 3, 5, 10)


class Employee(models.Model):
    """Fiche d'un employé : une par compte (créée avec le compte, ``signals``)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="compte",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="employee",
    )
    job_title = models.CharField("fonction", max_length=60, blank=True, default="")
    work_phone = models.CharField("téléphone professionnel", max_length=30, blank=True, default="")
    # Montré au bureau seulement (FR-025, D-420) ; l'application n'y envoie rien.
    work_email = models.EmailField("e-mail professionnel", blank=True, default="", db_default="")
    start_date = models.DateField("entrée en fonction", null=True, blank=True)
    activity_rate = models.PositiveSmallIntegerField("taux d'activité (%)", default=100)
    # Nom du fichier enregistré (staff-photos/…), jamais une adresse ; vide : initiales.
    photo = models.CharField("photo", max_length=200, blank=True, default="")
    # Premier jour hors de l'entreprise, vide quand le compte est actif : le lendemain de la date de
    # sortie (``User.last_day``, D-868), sinon le premier passage de la purge après la
    # désactivation. La
    # conservation des documents se compte depuis cette date (FR-032, D-423).
    inactive_since = models.DateField("désactivé depuis", null=True, blank=True)

    class Meta:
        verbose_name = "fiche d'employé"
        verbose_name_plural = "fiches d'employés"
        constraints = [
            models.CheckConstraint(
                condition=Q(activity_rate__in=ACTIVITY_RATES),
                name="staff_employee_activity_rate_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"fiche {self.user_id}"


class StaffSettings(models.Model):
    """Réglages des employés (une seule ligne, pk = 1) : canton, jours fériés travaillés,
    durée de conservation. Vide : jours fériés inconnus et rien n'est effacé (D-075)."""

    canton = models.CharField("canton", max_length=2, blank=True, default="")
    # Codes des jours fériés que l'entreprise travaille (catalogue de ``holidays``).
    worked_holidays = models.JSONField("jours fériés travaillés", default=list, blank=True)
    retention_years = models.PositiveSmallIntegerField(
        "durée de conservation (années)", null=True, blank=True
    )

    class Meta:
        verbose_name = "réglages des employés"
        verbose_name_plural = "réglages des employés"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="staff_settings_single_row"),
            models.CheckConstraint(
                condition=Q(retention_years__isnull=True) | Q(retention_years__in=RETENTION_YEARS),
                name="staff_settings_retention_valid",
            ),
        ]

    def __str__(self) -> str:
        return "réglages des employés"


class Closure(models.Model):
    """Fermeture de l'entreprise (vacances de fin d'année, pont…) : jours fermés au planning,
    jamais comptés dans les vacances (D-100). Donnée de l'entreprise : un retrait l'efface."""

    start_date = models.DateField("premier jour")
    end_date = models.DateField("dernier jour")
    label = models.CharField("libellé", max_length=60)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisie par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("saisie le", auto_now_add=True)

    class Meta:
        verbose_name = "fermeture"
        verbose_name_plural = "fermetures"
        ordering = ["start_date", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")), name="staff_closure_dates_ordered"
            ),
        ]

    def __str__(self) -> str:
        return self.label


class LeaveEntitlement(models.Model):
    """Droit annuel aux vacances d'un employé, par demi-journées, avec son report."""

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="employé",
        on_delete=models.CASCADE,
        related_name="leave_entitlements",
    )
    year = models.PositiveSmallIntegerField("année")
    days = models.DecimalField("droit (jours)", max_digits=5, decimal_places=1)
    carryover = models.DecimalField("report (jours)", max_digits=5, decimal_places=1, default=0)
    # Recette P50-6 (D-790) : une entreprise qui commence en cours d'année ; ces jours comptent
    # dans « Pris » et sont retirés du solde. Valeur par défaut dans la base : la version en
    # service écrit encore ses lignes sans ce champ.
    taken_before = models.DecimalField(
        "déjà pris avant Fildeau (jours)", max_digits=5, decimal_places=1, default=0, db_default=0
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisi par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    updated_at = models.DateTimeField("saisi le", auto_now=True)

    class Meta:
        verbose_name = "droit annuel"
        verbose_name_plural = "droits annuels"
        constraints = [
            models.UniqueConstraint(fields=["employee", "year"], name="staff_entitlement_unique"),
            models.CheckConstraint(
                condition=Q(year__gte=YEARS[0], year__lte=YEARS[1]),
                name="staff_entitlement_year_valid",
            ),
            models.CheckConstraint(
                condition=Q(days__gte=0, days__lte=365), name="staff_entitlement_days_range"
            ),
            models.CheckConstraint(
                condition=Q(carryover__gte=-365, carryover__lte=365),
                name="staff_entitlement_carryover_range",
            ),
            models.CheckConstraint(
                condition=Exact(Mod(F("days") * 2, 1), 0), name="staff_entitlement_days_half"
            ),
            models.CheckConstraint(
                condition=Exact(Mod(F("carryover") * 2, 1), 0),
                name="staff_entitlement_carryover_half",
            ),
            models.CheckConstraint(
                condition=Q(taken_before__gte=0, taken_before__lte=365),
                name="staff_entitlement_before_range",
            ),
            models.CheckConstraint(
                condition=Exact(Mod(F("taken_before") * 2, 1), 0),
                name="staff_entitlement_before_half",
            ),
        ]

    def __str__(self) -> str:
        return f"droit {self.year} de {self.employee_id}"


class LeaveKind(models.TextChoices):
    VACANCES = "vacances", "Vacances"  # compte dans le solde
    CONGE = "conge", "Congé"  # congé spécial : ne compte pas


# Libellés montrés (D-202) : pour un employé, tout est un « congé » ; le type « Congé » se lit
# donc « Congé spécial » dans le formulaire et les listes. Les choix enregistrés ne changent pas
# (aucune migration).
KIND_LABELS = {LeaveKind.VACANCES: "Vacances", LeaveKind.CONGE: "Congé spécial"}


class LeaveStatus(models.TextChoices):
    PENDING = "pending", "En attente"
    ACCEPTED = "accepted", "Acceptée"
    REFUSED = "refused", "Refusée"
    CANCELLED = "cancelled", "Annulée"
    WITHDRAWN = "withdrawn", "Retirée"


class LeaveRequest(models.Model):
    """Demande de congé d'un employé et sa décision (data-model.md, transitions dans ``leave``).

    La remarque et le motif ne vont jamais au journal. Une demande acceptée d'un intervenant
    porte l'absence « Congé » créée au planning ; une purge qui efface cette absence laisse la
    demande sans lien (SET_NULL, revue R14)."""

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="employé",
        on_delete=models.PROTECT,
        related_name="leave_requests",
    )
    kind = models.CharField("type", max_length=10, choices=LeaveKind.choices)
    start_date = models.DateField("premier jour")
    end_date = models.DateField("dernier jour")
    period = models.CharField("moment", max_length=10, choices=ABSENCE_PERIODS)
    note = models.CharField("remarque", max_length=200, blank=True, default="")
    status = models.CharField(
        "état", max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.PENDING
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisie par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("demandée le", auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="décidée par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    decided_at = models.DateTimeField("décidée le", null=True, blank=True)
    decision_note = models.CharField("motif", max_length=200, blank=True, default="")
    absence = models.ForeignKey(
        "interventions.Absence",
        verbose_name="absence du planning",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = "demande de congé"
        verbose_name_plural = "demandes de congé"
        ordering = ["start_date", "pk"]
        indexes = [
            models.Index(fields=["employee", "start_date"], name="staff_leave_employee_start"),
            models.Index(fields=["status", "start_date"], name="staff_leave_status_start"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")), name="staff_leave_dates_ordered"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=LeaveKind.values), name="staff_leave_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(period__in=PERIODS), name="staff_leave_period_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=LeaveStatus.values), name="staff_leave_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(status=LeaveStatus.PENDING, decided_at__isnull=True)
                | (~Q(status=LeaveStatus.PENDING) & Q(decided_at__isnull=False)),
                name="staff_leave_decision_complete",
            ),
            models.CheckConstraint(
                condition=Q(absence__isnull=True)
                | Q(status__in=[LeaveStatus.ACCEPTED, LeaveStatus.WITHDRAWN]),
                name="staff_leave_absence_when_accepted",
            ),
        ]

    def __str__(self) -> str:
        return f"demande {self.pk}"

    @property
    def is_pending(self) -> bool:
        return self.status == LeaveStatus.PENDING

    @property
    def is_accepted(self) -> bool:
        return self.status == LeaveStatus.ACCEPTED


# Jours de travail (lot F6, spec 015, D-268) : les sept jours, du lundi au dimanche.
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
HALF_DAY_FIELDS = tuple(
    f"{weekday}_{part}" for weekday in WEEKDAYS for part in ("morning", "afternoon")
)


class WorkSchedule(models.Model):
    """Jours de travail d'une personne à partir d'une date (temps partiels, FR-030, D-268).

    Le réglage d'un jour est la ligne de plus grand ``valid_from`` jusqu'à ce jour ; sans
    ligne, toutes les demi-journées. Une même date se met à jour (l'ancienne valeur au
    journal) ; une autre date crée une ligne : l'historique reste. Une demi-journée cochée un
    jour où l'entreprise n'a pas de plage ne compte pas (horaires de l'entreprise).
    """

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="personne",
        on_delete=models.PROTECT,
        related_name="work_schedules",
    )
    valid_from = models.DateField("à partir du")
    monday_morning = models.BooleanField("lundi matin", default=True)
    monday_afternoon = models.BooleanField("lundi après-midi", default=True)
    tuesday_morning = models.BooleanField("mardi matin", default=True)
    tuesday_afternoon = models.BooleanField("mardi après-midi", default=True)
    wednesday_morning = models.BooleanField("mercredi matin", default=True)
    wednesday_afternoon = models.BooleanField("mercredi après-midi", default=True)
    thursday_morning = models.BooleanField("jeudi matin", default=True)
    thursday_afternoon = models.BooleanField("jeudi après-midi", default=True)
    friday_morning = models.BooleanField("vendredi matin", default=True)
    friday_afternoon = models.BooleanField("vendredi après-midi", default=True)
    saturday_morning = models.BooleanField("samedi matin", default=True)
    saturday_afternoon = models.BooleanField("samedi après-midi", default=True)
    sunday_morning = models.BooleanField("dimanche matin", default=True)
    sunday_afternoon = models.BooleanField("dimanche après-midi", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="saisi par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("saisi le", default=timezone.now)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="modifié par",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    updated_at = models.DateTimeField("modifié le", null=True, blank=True)

    class Meta:
        verbose_name = "jours de travail"
        verbose_name_plural = "jours de travail"
        ordering = ["employee", "-valid_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "valid_from"], name="staff_workschedule_one_per_date"
            ),
        ]

    def __str__(self) -> str:
        return f"jours de travail {self.pk}"

    def half_days(self, weekday: int) -> tuple[bool, bool]:
        """Matin et après-midi travaillés ce jour de la semaine (0 pour lundi)."""
        name = WEEKDAYS[weekday]
        return getattr(self, f"{name}_morning"), getattr(self, f"{name}_afternoon")


def month_name(day) -> str:
    """« décembre 2026 »."""
    return f"{MONTHS[day.month - 1]} {day.year}"


class DocumentKind(models.TextChoices):
    """Sortes de documents d'un employé (FR-027) : aucune pour un document de santé (D-422). La
    fiche de salaire a son mois, sa page et ses droits à part (US11, D-864)."""

    CONTRAT = "contrat", "Contrat"
    PERMIS = "permis", "Permis"
    ATTESTATION = "attestation", "Attestation"
    FORMATION = "formation", "Certificat de formation"
    SALAIRE = "salaire", "Fiche de salaire"


# Les sortes de la page « Documents » (Direction et personne seulement, D-422).
PAPER_KINDS = [choice for choice in DocumentKind.choices if choice[0] != DocumentKind.SALAIRE]
DOCUMENT_MAX_SIZE = 20 * MEGABYTE


class EmployeeDocument(models.Model):
    """Document d'un employé (lot L6, spec 010, US8, D-422), vu par la Direction et par la
    personne seulement : jamais dans la rubrique « Documents » ni dans la recherche. Une fiche de
    salaire (US11, D-864) est aussi vue et rangée par le Bureau ; elle seule a un mois.

    Un retrait efface la ligne et le fichier ; le journal garde qui, quand, de qui et quelle
    sorte, jamais le nom du fichier (``documents``). Sans relation inverse : ces documents ne se
    lisent que par les fonctions de ``documents``, jamais en partant d'un compte."""

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="employé",
        on_delete=models.PROTECT,
        related_name="+",
    )
    kind = models.CharField("sorte", max_length=12, choices=DocumentKind.choices)
    # Premier jour du mois d'une fiche de salaire ; vide pour tout autre document.
    period = models.DateField("mois", null=True, blank=True)
    file = models.FileField("fichier", max_length=200)
    original_name = models.CharField("nom d'origine", max_length=120)
    content_type = models.CharField("type", max_length=30)
    size = models.PositiveIntegerField("taille (octets)")
    sha256 = models.CharField("empreinte SHA-256", max_length=64)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ajouté par",
        on_delete=models.PROTECT,
        related_name="+",
    )
    uploaded_at = models.DateTimeField("ajouté le", default=timezone.now)

    class Meta:
        verbose_name = "document d'un employé"
        verbose_name_plural = "documents des employés"
        ordering = ["-uploaded_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=DocumentKind.values), name="staff_document_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=list(EXTENSIONS)), name="staff_document_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(size__gt=0, size__lte=DOCUMENT_MAX_SIZE),
                name="staff_document_size_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    kind=DocumentKind.SALAIRE,
                    period__isnull=False,
                    period__day=1,
                    content_type=PDF,
                )
                | (~Q(kind=DocumentKind.SALAIRE) & Q(period__isnull=True)),
                name="staff_document_payslip_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"document {self.pk}"

    @property
    def title(self) -> str:
        """« Décembre 2026 » pour une fiche de salaire, sinon la sorte."""
        return month_name(self.period).capitalize() if self.period else self.get_kind_display()
