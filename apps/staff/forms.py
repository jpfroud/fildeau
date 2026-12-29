"""Formulaires des employés, des congés et des jours fériés (lot F4, spec 010).

Les règles restent dans les services (``leave``, ``employees``, ``photos``) ; les formulaires
contrôlent la saisie et mettent chaque message sous son champ.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.html import format_html

from apps.accounts.forms import AccountCreateForm, fill_username, follow_names, require_names
from apps.core.seen import SeenMixin
from apps.core.uploads import size_attrs
from apps.core.working_hours import SHORT_DAYS, company_hours
from apps.directory.forms import PhoneField
from apps.interventions import photos as field_photos
from apps.interventions.appointments import WEEKDAYS as DAY_NAMES
from apps.interventions.colors import initials
from apps.interventions.models import ABSENCE_PERIODS, PlanningColor

from . import holidays, leave, schedules
from .models import (
    ACTIVITY_RATES,
    DOCUMENT_MAX_SIZE,
    KIND_LABELS,
    PAPER_KINDS,
    RETENTION_YEARS,
    YEARS,
    LeaveKind,
    month_name,
)

PHOTO_TYPES = "image/jpeg,image/png,image/webp"
DOCUMENT_TYPES = f"application/pdf,.pdf,{PHOTO_TYPES}"
PHONE = re.compile(r"[0-9 +().\-]*")
HALF_STEP = Decimal("0.5")
SATURDAY = 5
# Fiches de salaire (D-864) : trois ans de mois proposés, pour reprendre les anciennes.
PAYSLIP_MONTHS = 36


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _check_half(value: Decimal | None, name: str) -> None:
    if value is not None and (value / HALF_STEP) % 1:
        raise ValidationError({name: "Saisissez des jours entiers ou des demi-journées (0,5)."})


# B-G19 (D-394) : une phrase complète, la même sous le champ et dans l'erreur.
PHONE_HELP = (
    "Écrivez le numéro avec des chiffres et des espaces ; les signes + ( ) - . sont acceptés."
)


# Sous l'aide, jamais la même phrase deux fois (constat R45-3).
PHONE_WRONG = "Ce numéro contient une lettre ou un signe de trop : corrigez-le."


class CardFields(forms.Form):
    """Champs de la fiche, les mêmes en ajoutant un employé et en modifiant sa fiche (D-427)."""

    optional_fields = ("job_title", "work_phone", "work_email", "start_date")

    job_title = forms.CharField(label="Fonction", max_length=60, required=False)
    work_phone = PhoneField(
        label="Téléphone professionnel",
        max_length=30,
        required=False,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "off"}),
        help_text=PHONE_HELP,
    )
    work_email = forms.EmailField(
        label="E-mail professionnel",
        max_length=254,
        required=False,
        widget=forms.EmailInput(attrs={"autocomplete": "off"}),
        help_text="Vu par la Direction et le Bureau.",
        error_messages={
            "invalid": "Écrivez une adresse e-mail valide, par exemple nom@example.com."
        },
    )
    start_date = forms.DateField(label="Entrée en fonction", required=False, widget=_date_input())

    def clean_work_phone(self):
        phone = " ".join(self.cleaned_data["work_phone"].split())
        if not PHONE.fullmatch(phone):
            raise ValidationError(PHONE_WRONG)
        return phone

    def clean_job_title(self):
        return " ".join(self.cleaned_data["job_title"].split())


def _color_choices(person, *, chosen: bool) -> list[tuple[str, str]]:
    """Chaque couleur avec le repère de la personne tel qu'au planning (B-F15), et son nom ;
    « Automatique » tant qu'aucune n'est choisie."""
    mark = initials([person])[person.pk]
    choices = [
        (
            color,
            format_html(
                '<span class="chip chip--{}" aria-hidden="true">{}</span> {}', color, mark, name
            ),
        )
        for color, name in PlanningColor.choices
    ]
    return choices if chosen else [("", "Automatique"), *choices]


class EmployeeForm(SeenMixin, CardFields):
    """« Modifier la fiche » (Direction, FR-005) : la fiche, la couleur de planning d'un intervenant
    et la photo, avec l'accord de la personne (FR-006) ; un seul enregistrement (E-G10, D-427)."""

    optional_fields = (*CardFields.optional_fields, "photo")

    activity_rate = forms.TypedChoiceField(
        label="Taux d'activité",
        coerce=int,
        choices=[(rate, f"{rate} %") for rate in reversed(ACTIVITY_RATES)],
        initial=100,
    )
    photo = forms.FileField(
        label="Photo",
        required=False,
        widget=forms.FileInput(
            attrs={
                "accept": PHOTO_TYPES,
                "data-reduce": "",
                **size_attrs(DOCUMENT_MAX_SIZE, images_only=True),
            }
        ),
        help_text="JPEG, PNG ou WebP, 20 Mo au plus.",
    )
    consent = forms.BooleanField(
        label="La personne a donné son accord pour cette photo", required=False
    )

    def __init__(self, *args, person, color: str = "", has_photo: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_day = person.last_day
        if has_photo:
            self.fields["photo"].label = "Nouvelle photo"
            self.fields["remove_photo"] = forms.BooleanField(
                label="Retirer la photo actuelle",
                required=False,
                help_text="Elle sera effacée pour de bon.",
            )
        if person.is_field_worker:
            self.fields["color"] = forms.ChoiceField(
                label="Couleur au planning",
                choices=_color_choices(person, chosen=bool(color)),
                required=False,
                initial=color,
                widget=forms.RadioSelect(attrs={"class": "choice-row emp-colors"}),
                help_text="Une couleur déjà prise reste possible : la page vous le signale.",
            )

    def clean_start_date(self):
        """Jamais après la date de sortie (D-868) : l'une des deux serait fausse."""
        start = self.cleaned_data["start_date"]
        if start and self.last_day and start > self.last_day:
            raise ValidationError(
                f"Sa date de sortie est le {self.last_day:%d.%m.%Y} : l'entrée en fonction est "
                "avant."
            )
        return start

    def clean_photo(self):
        uploaded = self.cleaned_data["photo"]
        if uploaded:
            field_photos.check(uploaded)  # en-tête seulement : rien n'est décodé ici
        return uploaded

    def clean(self):
        cleaned = super().clean()
        sent = self.files.get("photo")
        if sent and not cleaned.get("consent"):
            self.add_error("consent", "Cochez l'accord de la personne : sans lui, pas de photo.")
        elif cleaned.get("consent") and not sent:
            # Après une erreur, l'accord reste coché mais le navigateur a oublié la photo : sans
            # ce rappel, la fiche s'enregistrerait sans elle.
            self.add_error("photo", "Choisissez la photo, ou décochez l'accord de la personne.")
        return cleaned


class NewEmployeeForm(AccountCreateForm, CardFields):
    """« Ajouter un employé » : la personne et sa connexion, d'une page (E-G11, D-427) ; plein
    temps ou temps partiel (constat R45-2, D-843) : les jours de travail se cochent ensuite."""

    FULL, PART = "plein", "partiel"

    working_time = forms.ChoiceField(
        label="Temps de travail",
        choices=[(FULL, "Plein temps"), (PART, "Temps partiel")],
        initial=FULL,
        required=False,  # une page ouverte avant la mise à jour ne l'envoie pas (D-071)
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
    )
    activity_rate = forms.TypedChoiceField(
        label="Taux d'activité d'un temps partiel",
        coerce=int,
        empty_value=None,
        required=False,
        choices=[("", "Choisir le taux")]
        + [(rate, f"{rate} %") for rate in reversed(ACTIVITY_RATES) if rate < 100],
        help_text="Les jours de travail se cochent à la page suivante.",
    )

    @property
    def is_part_time(self) -> bool:
        return self.cleaned_data.get("working_time") == self.PART

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        require_names(self)
        self.fields["role"].help_text = "Vous pourrez le changer ensuite."
        follow_names(self.fields["username"], "first_name", "last_name")

    def clean(self):
        fill_username(self, "username", "first_name", "last_name")
        cleaned = super().clean()
        if cleaned.get("working_time") != self.PART:
            cleaned["activity_rate"] = 100
        elif not cleaned.get("activity_rate") and "activity_rate" not in self.errors:
            self.add_error("activity_rate", "Choisissez le taux d'activité.")
        return cleaned


class DocumentForm(forms.Form):
    """Ajouter un document à un employé (Direction, FR-027) : sa sorte et son fichier."""

    kind = forms.ChoiceField(
        label="Sorte",
        choices=PAPER_KINDS,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        error_messages={"required": "Choisissez la sorte du document."},
    )
    file = forms.FileField(
        label="Choisir un fichier",
        widget=forms.FileInput(
            attrs={"accept": DOCUMENT_TYPES, "data-reduce": "", **size_attrs(DOCUMENT_MAX_SIZE)}
        ),
        help_text="PDF ou image, 20 Mo au plus.",
        error_messages={"required": "Choisissez un fichier."},
    )


def payslip_months(today: date) -> list[tuple[str, str]]:
    """Mois proposés, le mois en cours d'abord : (« 2026-12 », « Décembre 2026 »)."""
    found, first = [], today.replace(day=1)
    for _ in range(PAYSLIP_MONTHS):
        found.append((f"{first:%Y-%m}", month_name(first).capitalize()))
        first = (first - timedelta(days=1)).replace(day=1)
    return found


class PayslipForm(forms.Form):
    """Déposer une fiche de salaire (Bureau et Direction, FR-043) : son mois et son PDF."""

    month = forms.ChoiceField(
        label="Mois",
        error_messages={
            "required": "Choisissez le mois.",
            "invalid_choice": "Choisissez un mois de la liste.",
        },
    )
    file = forms.FileField(
        label="Choisir un fichier",
        widget=forms.FileInput(
            attrs={"accept": "application/pdf,.pdf", **size_attrs(DOCUMENT_MAX_SIZE)}
        ),
        help_text="PDF, 20 Mo au plus.",
        error_messages={"required": "Choisissez un fichier."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = payslip_months(timezone.localdate())
        self.fields["month"].choices = choices
        self.fields["month"].initial = choices[0][0]

    def clean_month(self) -> date:
        return date.fromisoformat(f"{self.cleaned_data['month']}-01")


class LeaveForm(forms.Form):
    """Demande de congé : celle de l'employé pour lui-même, ou la saisie de la Direction."""

    optional_fields = ("note",)

    kind = forms.ChoiceField(
        label="Type",
        choices=list(KIND_LABELS.items()),
        initial=LeaveKind.VACANCES,
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
        help_text="Seules les vacances sont déduites du solde. Les congés spéciaux "
        "(déménagement, naissance…) ne le sont pas.",
    )
    start_date = forms.DateField(
        label="Premier jour",
        widget=_date_input(),
        error_messages={"required": "Indiquez le premier jour."},
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        help_text="Vide : un seul jour.",
    )
    period = forms.ChoiceField(
        label="Moment",
        choices=ABSENCE_PERIODS,
        initial=ABSENCE_PERIODS[0][0],
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
        help_text="Le même moment pour chaque jour.",
    )
    note = forms.CharField(
        label="Remarque",
        max_length=200,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="200 caractères au plus. Jamais de raison de santé.",
    )

    def __init__(self, *args, own: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self.own = own

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        if start and not cleaned.get("end_date"):
            cleaned["end_date"] = start
        if start and cleaned.get("end_date"):
            try:
                leave.check_dates(
                    start, cleaned["end_date"], today=timezone.localdate() if self.own else None
                )
            except ValidationError as error:
                for name, messages in error.message_dict.items():
                    for message in messages:
                        self.add_error(name, message)
        cleaned["note"] = " ".join(cleaned.get("note", "").split())
        return cleaned


class StaffChoice(forms.ModelChoiceField):
    """Une personne, par son nom."""

    def label_from_instance(self, obj) -> str:
        return obj.display_name


class LeaveForForm(LeaveForm):
    """« Saisir un congé » depuis « Congés / Vacances » (E-G8, D-426) : d'abord la personne."""

    field_order = ("employee",)

    employee = StaffChoice(
        label="Employé",
        queryset=None,
        empty_label="Choisir une personne",
        error_messages={"required": "Choisissez l'employé."},
    )

    def __init__(self, *args, people, **kwargs):
        super().__init__(*args, own=False, **kwargs)
        self.fields["employee"].queryset = people


class RefuseForm(forms.Form):
    optional_fields = ("note",)
    note = forms.CharField(
        label="Motif",
        max_length=200,
        required=False,
        help_text="Visible par l'employé, jamais écrit au journal.",
    )


# Un congé ne prend que les demi-journées travaillées (D-542) : le droit se compte pareil. Écrit
# au-dessus du droit d'une personne et de « Droits annuels ».
PART_TIME_RIGHT = (
    "Temps partiel\u00a0: comptez en jours de travail de la personne, par exemple 20 pour cinq "
    "semaines de quatre jours."
)


# Recette P50-6 (D-790) : une entreprise qui commence avec Fildeau en cours d'année.
TAKEN_BEFORE_HELP = (
    "Si l'entreprise commence avec Fildeau en cours d'année\u00a0: les jours de vacances de "
    "l'année déjà pris avant. Ils comptent dans «\u00a0Pris\u00a0» et sont retirés du solde."
)


class EntitlementForm(SeenMixin, forms.Form):
    """Droit annuel et report d'une année (Direction, FR-017) ; une correction n'efface plus celle
    d'une autre Direction (recette R46-13, D-661), sur chaque ligne de « Droits annuels » aussi."""

    year = forms.IntegerField(min_value=YEARS[0], max_value=YEARS[1], widget=forms.HiddenInput)
    days = forms.DecimalField(
        label="Droit annuel (jours)",
        min_value=0,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
    )
    carryover = forms.DecimalField(
        label="Report (jours)",
        min_value=-365,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        initial=0,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
        help_text="De l'année précédente\u00a0; négatif si pris d'avance.",
    )
    taken_before = forms.DecimalField(
        label="Déjà pris avant Fildeau (jours)",
        required=False,
        min_value=0,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        initial=0,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
        help_text=TAKEN_BEFORE_HELP,
    )

    def clean(self):
        cleaned = super().clean()
        for name in ("days", "carryover", "taken_before"):
            try:
                _check_half(cleaned.get(name), name)
            except ValidationError as error:
                self.add_error(name, error.message_dict[name])
        return cleaned


class EntitlementLineForm(EntitlementForm):
    """Une ligne de « Droits annuels » (E-G8, D-426) : vide, elle reste à saisir. Les valeurs
    lues à l'ouverture repartent avec la page (``show_hidden_initial``) : seules les lignes que
    la personne a changées sont enregistrées, jamais une valeur qu'un autre vient de corriger."""

    year = None
    days = forms.DecimalField(
        label="Droit",
        required=False,
        min_value=0,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        show_hidden_initial=True,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
    )
    carryover = forms.DecimalField(
        label="Report",
        required=False,
        min_value=-365,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        show_hidden_initial=True,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
    )
    taken_before = forms.DecimalField(
        label="Déjà pris avant Fildeau",
        required=False,
        min_value=0,
        max_value=365,
        max_digits=4,
        decimal_places=1,
        show_hidden_initial=True,
        widget=forms.NumberInput(attrs={"step": "0.5", "inputmode": "decimal"}),
    )

    def clean(self):
        cleaned = super().clean()
        if self.has_changed() and cleaned.get("days") is None and "days" not in self.errors:
            self.add_error("days", "Écrivez le droit annuel (0 s'il n'y en a pas).")
        return cleaned


def _holiday_label(day, name: str) -> str:
    """« ven 03.04.2026  Vendredi saint » (E-F4, D-428) : le jour de la semaine d'abord. Un jour
    férié de week-end ne change rien à la semaine de travail : en gris, et la page dit pourquoi,
    « (tombe un samedi) » (D-612)."""
    weekend = day.weekday() >= SATURDAY
    why = format_html(' <span class="emp-feast-why">(tombe un {})</span>', DAY_NAMES[day.weekday()])
    return format_html(
        '<span class="emp-feast{}"><span class="emp-day">{} {}</span> <span>{}{}</span></span>',
        " emp-feast--weekend" if weekend else "",
        SHORT_DAYS[day.weekday()],
        f"{day:%d.%m.%Y}",
        name,
        why if weekend else "",
    )


class HolidaySettingsForm(SeenMixin, forms.Form):
    """Canton et jours fériés que l'entreprise ne travaille pas (FR-013, FR-014)."""

    canton = forms.ChoiceField(
        label="Canton",
        choices=[("", "Pas encore choisi")] + holidays.CANTON_CHOICES,
        required=False,
    )
    observed = forms.MultipleChoiceField(
        label="Jours fériés où l'entreprise est fermée",
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "emp-holidays"}),
        help_text="Décochez les jours où l'entreprise travaille.",
    )

    def __init__(self, *args, canton: str = "", year: int | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        year = year or timezone.localdate().year
        self.fields["observed"].choices = [
            (holiday.code, _holiday_label(day, holiday.name))
            for day, holiday in holidays.year_list(canton, year)
        ]

    def clean(self):
        if self._lost():
            # Le canton a pu changer : des cases d'un autre canton ne sont pas une faute de saisie.
            self.errors.pop("observed", None)
        return super().clean()


class ClosureForm(forms.Form):
    start_date = forms.DateField(
        label="Premier jour",
        widget=_date_input(),
        error_messages={"required": "Indiquez le premier jour."},
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        help_text="Vide : un seul jour.",
    )
    label = forms.CharField(
        label="Libellé",
        max_length=60,
        help_text="Par exemple «\u00a0Fermeture de fin d'année\u00a0».",
        error_messages={"required": "Indiquez le libellé."},
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        if start and not cleaned.get("end_date"):
            cleaned["end_date"] = start
        if start and cleaned.get("end_date"):
            try:
                leave.check_dates(start, cleaned["end_date"], too_long=leave.CLOSURE_TOO_LONG)
            except ValidationError as error:
                for name, messages in error.message_dict.items():
                    for message in messages:
                        self.add_error(name, message)
        return cleaned


class RetentionForm(SeenMixin, forms.Form):
    """Durée de conservation (FR-019, FR-032) : absences et congés comptés depuis leur dernier
    jour, documents d'un employé depuis la désactivation de son compte. ``confirmed`` : les
    nombres lus sur la question d'une durée qui efface (D-711)."""

    not_seen = ("confirmed",)

    retention_years = forms.TypedChoiceField(
        label="Durée de conservation",
        coerce=int,
        empty_value=None,
        required=False,
        choices=[("", "Pas encore choisie")]
        + [(years, f"{years} ans") for years in RETENTION_YEARS],
        help_text="Tant qu'aucune durée n'est choisie, rien n'est effacé.",
    )
    confirmed = forms.CharField(required=False, widget=forms.HiddenInput)


def year_from(value, *, today: date | None = None) -> int:
    """Année demandée (``?annee=AAAA``, chiffres de 0 à 9), sinon l'année en cours."""
    today = today or timezone.localdate()
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) == 4:
        year = int(value)
        if YEARS[0] <= year <= YEARS[1]:
            return year
    return today.year


NO_HALF_DAY = (
    "Cochez au moins une demi-journée : sans jour de travail, aucune heure ni aucune vacance ne se "
    "compterait. Pour un départ, archivez l'employé depuis sa fiche."
)


class DepartureForm(SeenMixin, forms.Form):
    """« Archiver l'employé » et « Modifier la date » (D-868) : le dernier jour, et l'accès coupé
    avant lui si la Direction le veut. Les bornes sont dans le service (``departures``)."""

    last_day = forms.DateField(
        label="Date de sortie",
        widget=_date_input(),
        help_text="Son dernier jour dans l'entreprise, compris.",
    )
    cut_now = forms.BooleanField(label="Couper l'accès tout de suite", required=False)

    def __init__(self, *args, person, **kwargs):
        super().__init__(*args, **kwargs)
        cut = self.fields["cut_now"]
        if person.still_here():
            cut.help_text = (
                "Sans cette case, l'accès reste ouvert jusqu'à la fin de ce jour, puis se ferme "
                "tout seul."
            )
        else:
            cut.label = "Garder l'accès fermé"
            cut.help_text = (
                "Sans cette case, et avec une date à venir, l'accès se rouvre jusqu'à la fin de ce "
                "jour."
            )


class WorkScheduleForm(SeenMixin, forms.Form):
    """Jours de travail d'une personne à partir d'une date (Direction, FR-030, D-268) :
    « à partir du » et quatorze cases, cochées comme le réglage en vigueur."""

    # Proposée d'après le jour : jamais comparée (recette R46-13, D-661).
    not_seen = ("valid_from",)
    valid_from = forms.DateField(
        label="À partir du",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=(
            "Les jours d'avant gardent le réglage précédent ; une semaine validée ne change pas."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in schedules.FIELDS:
            weekday, half = name.rsplit("_", 1)
            label = DAY_NAMES[schedules.WEEKDAYS.index(weekday)]
            moment = "matin" if half == "morning" else "après-midi"
            self.fields[name] = forms.BooleanField(label=f"{label} {moment}", required=False)

    def clean_valid_from(self):
        day = self.cleaned_data["valid_from"]
        if not YEARS[0] <= day.year <= YEARS[1]:
            raise ValidationError(f"Choisissez une date entre {YEARS[0]} et {YEARS[1]}.")
        return day

    def clean(self):
        """Aucune demi-journée cochée parmi celles où l'entreprise ouvre : refusé (R44-5) ; une
        demi-journée fermée garde sa valeur sans compter ici."""
        cleaned = super().clean()
        opened = schedules.opened_fields() or schedules.FIELDS
        if not any(cleaned.get(name) for name in opened):
            self.add_error(None, NO_HALF_DAY)
        return cleaned

    def rows(self):
        """Une ligne par jour : son nom, puis le matin et l'après-midi, chacun avec sa case et
        « fermé » quand l'entreprise n'a pas de plage ce jour-là (B-G11, D-394). La case d'une
        demi-journée fermée garde sa valeur (champ caché) : elle compterait si l'entreprise
        ouvrait ce jour-là."""
        opened = {
            day.weekday: (
                bool(day.morning_start and day.morning_end),
                bool(day.afternoon_start and day.afternoon_end),
            )
            for day in company_hours()
        }
        rows = []
        for index, weekday in enumerate(schedules.WEEKDAYS):
            morning_open, afternoon_open = opened.get(index, (True, True))
            rows.append(
                (
                    DAY_NAMES[index].capitalize(),
                    [
                        (self[f"{weekday}_morning"], not morning_open),
                        (self[f"{weekday}_afternoon"], not afternoon_open),
                    ],
                )
            )
        return rows

    def values(self) -> dict[str, bool]:
        return {name: self.cleaned_data[name] for name in schedules.FIELDS}
