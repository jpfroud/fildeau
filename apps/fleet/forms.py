"""Saisie d'un véhicule (lot F12, spec 019, US2 ; FR-013, FR-014 ; data-model.md, Vehicle).

- Nom : obligatoire, 60 caractères au plus.
- Plaque : format suisse, enregistrée « GE 123456 » (code d'un des 26 cantons, une espace, 1 à
  6 chiffres) ; à la saisie, les minuscules, espaces, points et tirets sont acceptés. Unique
  parmi les véhicules du parc : la plaque d'un véhicule retiré peut être reprise.
- Conducteur habituel : facultatif, un compte actif, dans l'ordre alphabétique (nom, prénom) ;
  le conducteur d'un véhicule dont le compte a été désactivé reste proposé à ce véhicule.
- Prochaines échéances de service et d'expertise : facultatives.
- Identifiant du traceur : seulement dans le formulaire de la Direction (FR-013) ; envoyé par le
  Bureau, il est ignoré, car le champ n'existe pas pour lui. Unique parmi les véhicules du parc.

Chaque erreur est écrite en français simple, à côté de son champ, jamais une erreur de la base.
"""

import re

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.dates import plausible
from apps.core.seen import SeenMixin, reopen
from apps.interventions.text import squeeze

from .models import CANTONS, NAME_LENGTH, TRACKER_LENGTH, TRACKER_PATTERN, Vehicle

PLATE_TYPED = re.compile(r"^([A-Z]{2})([0-9]{1,6})$")
PLATE_FORMAT = (
    "Écrivez la plaque comme sur le véhicule : le code du canton, puis 1 à 6 chiffres "
    "(par exemple GE 123456)."
)
PLATE_TAKEN = "Un véhicule du parc porte déjà cette plaque."
TRACKER_FORMAT = (
    "L'identifiant du traceur s'écrit avec des lettres sans accent, des chiffres et les signes "
    "« - », « _ », « . » ou « : »."
)
TRACKER_TAKEN = "Un véhicule du parc porte déjà ce traceur."
INACTIVE = "compte désactivé"
ALREADY_NOTED = (
    "Une autre personne vient de noter cette échéance. Rien n'est enregistré, pour ne pas effacer "
    "sa date."
)
# Champs du formulaire, dans l'ordre de la page ; le dernier, pour la Direction seulement.
FIELDS = ("name", "plate", "driver", "service_due", "inspection_due", "tracker_id")


def normalize_plate(value) -> str:
    """« ge-123.456 » → « GE 123456 » ; une saisie qui n'a pas la forme d'une plaque est rendue
    telle quelle, en majuscules (le formulaire la refuse)."""
    typed = re.sub(r"[\s.\-]", "", str(value or "")).upper()
    found = PLATE_TYPED.match(typed)
    return f"{found[1]} {found[2]}" if found else typed


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class NextDueForm(forms.Form):
    """« Service fait » ou « Expertise passée » (G4) : la prochaine date seule, après
    aujourd'hui."""

    due = forms.DateField(
        validators=[plausible],
        widget=_date_input(),
        error_messages={
            "required": "Indiquez la prochaine date.",
            "invalid": "Indiquez une date valide.",
        },
    )

    # L'échéance que montrait la page : une autre depuis, et celle-ci l'effacerait (D-661, D-892).
    was = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, label: str, current=None, **kwargs):
        self.current = current.isoformat() if current else ""
        super().__init__(*args, initial={"was": self.current}, **kwargs)
        self.fields["due"].label = label

    def clean_due(self):
        due = self.cleaned_data["due"]
        if due <= timezone.localdate():
            raise ValidationError("Indiquez une date après aujourd'hui.")
        return due

    def clean(self):
        """Une page ouverte avant la mise à jour n'a pas ce champ : elle passe (D-071). Un second
        appui écrit la même date : il passe aussi."""
        cleaned = super().clean()
        due = cleaned.get("due")
        opened = "was" in self.data and cleaned.get("was") != self.current
        if due and opened and due.isoformat() != self.current:
            raise ValidationError(reopen(ALREADY_NOTED), code="stale")
        return cleaned


class DriverField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        name = user.display_name
        return name if user.still_here() else f"{name} ({INACTIVE})"


class VehicleForm(SeenMixin, forms.Form):
    optional_fields = ("driver", "service_due", "inspection_due", "tracker_id")
    name = forms.CharField(
        label="Nom",
        max_length=NAME_LENGTH,
        help_text="Par exemple « Fourgon 1 ».",
        error_messages={
            "required": "Indiquez le nom du véhicule.",
            "max_length": f"Le nom fait {NAME_LENGTH} caractères au plus.",
        },
    )
    plate = forms.CharField(
        label="Plaque",
        max_length=20,
        help_text="Code du canton, puis numéro : GE 123456.",
        widget=forms.TextInput(attrs={"autocapitalize": "characters", "autocomplete": "off"}),
        error_messages={"required": "Indiquez la plaque.", "max_length": PLATE_FORMAT},
    )
    driver = DriverField(
        label="Conducteur habituel",
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label="Aucun",
        error_messages={"invalid_choice": "Choisissez un compte actif."},
    )
    service_due = forms.DateField(
        validators=[plausible],
        label="Prochain service",
        required=False,
        widget=_date_input(),
        error_messages={"invalid": "Indiquez une date valide."},
    )
    inspection_due = forms.DateField(
        validators=[plausible],
        label="Prochaine expertise",
        required=False,
        widget=_date_input(),
        error_messages={"invalid": "Indiquez une date valide."},
    )
    tracker_id = forms.CharField(
        label="Identifiant du traceur",
        max_length=TRACKER_LENGTH,
        required=False,
        help_text="Celui que le fournisseur des traceurs donne à ce véhicule.",
        widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
        error_messages={
            "max_length": f"L'identifiant du traceur fait {TRACKER_LENGTH} caractères au plus."
        },
    )

    def __init__(self, *args, vehicle: Vehicle | None = None, direction: bool = False, **kw):
        self.vehicle = vehicle
        super().__init__(*args, **kw)
        accounts = here_q()
        if vehicle is not None and vehicle.driver_id is not None:
            accounts |= Q(pk=vehicle.driver_id)
        self.fields["driver"].queryset = (
            get_user_model()
            .objects.filter(accounts)
            .order_by("last_name", "first_name", "username")
        )
        if not direction:
            del self.fields["tracker_id"]

    @classmethod
    def initial_for(cls, vehicle: Vehicle) -> dict:
        return {field: getattr(vehicle, field) for field in FIELDS if field != "driver"} | {
            "driver": vehicle.driver_id
        }

    def _others_in_fleet(self):
        """Véhicules du parc à comparer : tous, sauf celui qu'on modifie. Un véhicule retiré ne
        réserve rien ; modifié, il n'est comparé à personne (la remise au parc le fera)."""
        if self.vehicle is not None and self.vehicle.retired_at is not None:
            return Vehicle.objects.none()
        others = Vehicle.objects.in_fleet()
        if self.vehicle is not None:
            others = others.exclude(pk=self.vehicle.pk)
        return others

    def clean_name(self) -> str:
        name = squeeze(self.cleaned_data.get("name"))
        if not name:
            raise ValidationError("Indiquez le nom du véhicule.")
        return name

    def clean_plate(self) -> str:
        plate = normalize_plate(self.cleaned_data.get("plate"))
        if not plate:
            raise ValidationError("Indiquez la plaque.")
        found = PLATE_TYPED.match(plate.replace(" ", ""))
        if found is None:
            raise ValidationError(PLATE_FORMAT)
        if found[1] not in CANTONS:
            raise ValidationError(f"« {found[1]} » n'est pas le code d'un canton suisse.")
        if self._others_in_fleet().filter(plate=plate).exists():
            raise ValidationError(PLATE_TAKEN)
        return plate

    def clean_tracker_id(self) -> str:
        tracker = str(self.cleaned_data.get("tracker_id") or "").strip()
        if not re.fullmatch(TRACKER_PATTERN, tracker):
            raise ValidationError(TRACKER_FORMAT)
        if tracker and self._others_in_fleet().filter(tracker_id=tracker).exists():
            raise ValidationError(TRACKER_TAKEN)
        return tracker


class ReceptionForm(forms.Form):
    """Activation de la réception des positions (US4, FR-024, D-311) : la date de
    l'information écrite des employés et la confirmation du règlement, exigées."""

    informed_on = forms.DateField(
        validators=[plausible],
        label="Employés informés par écrit le",
        widget=_date_input(),
        help_text="Date à laquelle chaque employé a reçu l'information écrite.",
        error_messages={
            "required": "Indiquez la date de l'information écrite des employés.",
            "invalid": "Indiquez une date valide.",
        },
    )
    rules_confirmed = forms.BooleanField(
        label="Le règlement d'utilisation des traceurs est en vigueur.",
        error_messages={"required": "Confirmez que le règlement d'utilisation est en vigueur."},
    )

    def clean_informed_on(self):
        value = self.cleaned_data["informed_on"]
        if value > timezone.localdate():
            raise forms.ValidationError("La date de l'information ne peut pas être à venir.")
        return value
