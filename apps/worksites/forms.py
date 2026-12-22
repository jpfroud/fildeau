"""Formulaires des chantiers : fiche, étape, facture, photos, observation, document.

Client et lieu viennent du répertoire, choisis ou saisis comme pour une demande
(``DirectoryChoices``, D-023 à D-025) ; le responsable est un compte actif, l'équipe des
intervenants actifs du terrain. Une personne qui ne l'est plus reste proposée tant qu'elle est
déjà choisie : l'enregistrer ne la retire jamais sans le dire.
"""

import re
from datetime import date
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Case, Q, When
from django.utils import timezone

from apps.accounts.models import Role
from apps.core.search import containing
from apps.directory.models import Building
from apps.interventions import photos as photo_chain
from apps.interventions.appointments import AppointmentSlot, StepMoment, slot_errors
from apps.interventions.attachments import MAX_FILES
from apps.interventions.forms import (
    KIND_CHOICES,
    DirectoryChoices,
    MultipleFileField,
    MultipleFileInput,
)
from apps.interventions.forms_field import PHOTO_TYPES
from apps.interventions.planning import name_order

from . import services
from .models import (
    MAX_AMOUNT,
    MAX_ANNOUNCE_NOTE,
    MAX_LABEL,
    MAX_NAME,
    MAX_OBSERVATION,
    MAX_REFERENCE,
    DocumentKind,
)

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
TIME_INPUT = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
# Moment d'une étape (spec 024, contracts/ui.md) : aides sous les champs.
MOMENT_FIELDS = ("slot", "start_time", "end_time")
MOMENT_HELP = "Il vaut pour chaque jour de l'étape."
STARTED_HELP = (
    "Ce changement vaut aussi pour les jours déjà passés. Pour ne changer que la suite, "
    "terminez l'étape hier, puis ajoutez la suite avec le nouveau moment."
)
# Séparateurs des milliers admis (research.md R4) : apostrophes droite et typographique,
# espaces, espaces insécables (fine et normale).
GROUPING = str.maketrans("", "", "'’ \u00a0\u202f\u2009")
AMOUNT_PATTERN = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
ORDER_FIRST = "La fin de l'étape ne peut pas précéder son début."
TOO_MANY = f"Envoyez {MAX_FILES} photos au plus à la fois."
PRICES_HIDDEN = (
    "Un document qui contient des prix n'est jamais visible par l'équipe : décochez l'une des "
    "deux cases."
)


def _people(queryset, keep=()):
    """Comptes proposés, plus ceux déjà choisis ; dans l'ordre alphabétique."""
    keep_ids = [person.pk for person in keep if person is not None]
    found = queryset | get_user_model().objects.filter(pk__in=keep_ids)
    return found.distinct().order_by("last_name", "first_name", "username")


def field_workers(keep=()):
    """Intervenants actifs du terrain (équipes), plus les membres déjà choisis."""
    active = get_user_model().objects.filter(is_active=True, is_field_worker=True)
    return _people(active, keep)


def step_people(keep=()):
    """Équipe d'une étape (lot F11, FR-026) : les techniciens actifs, puis les sous-traitants
    dont l'accès court ; un membre déjà choisi reste proposé, même après la fin de son accès."""
    users = get_user_model().objects
    offered = users.filter(is_active=True, is_field_worker=True) | users.filter(
        is_active=True, role=Role.SOUS_TRAITANT
    ).with_open_access(timezone.localdate())
    keep_ids = [person.pk for person in keep if person is not None]
    found = (offered | users.filter(pk__in=keep_ids)).distinct()
    subcontractor_last = Case(When(role=Role.SOUS_TRAITANT, then=1), default=0)
    return (
        found.select_related("company")
        .annotate(subcontractor_last=subcontractor_last)
        .order_by("subcontractor_last", "last_name", "first_name", "username")
    )


class AmountField(forms.Field):
    """Montant en francs saisi à la suisse (spec 020, research.md R4, TM-083).

    Champ texte (``inputmode="decimal"``) : un ``type="number"`` refuserait « 12'500 » dans le
    navigateur (revue, constat 2.2). Lu ici, sur le serveur : « 12'500.50 », « 12 500,50 »,
    « 12’500 » ; refusés : point et virgule mêlés, plus de deux décimales, hors des bornes que
    chaque champ donne. Un montant enregistré se réaffiche sans séparateur (« 48763.20 ») et
    se relit tel quel.
    """

    widget = forms.TextInput
    MAX_LENGTH = 30
    default_error_messages = {
        "required": "Indiquez le montant.",
        "invalid": "Écrivez un montant en francs, par exemple 12'500.50.",
        "mixed": (
            "Écrivez les centimes après un point ou une virgule, sans mêler les deux "
            "(par exemple 12'500.50)."
        ),
        "decimals": "Deux décimales au plus : les centimes.",
        "negative": "Le montant ne peut pas être négatif.",
        "min_value": "Le montant doit être plus grand que zéro.",
        "max_value": "Ce montant est trop grand.",
    }

    def __init__(self, *, min_value=Decimal("0.01"), max_value=MAX_AMOUNT, **kwargs):
        self.min_value = min_value
        self.max_value = max_value
        super().__init__(**kwargs)

    def widget_attrs(self, widget):
        attrs = super().widget_attrs(widget)
        attrs.update(
            {"inputmode": "decimal", "autocomplete": "off", "maxlength": str(self.MAX_LENGTH)}
        )
        return attrs

    def prepare_value(self, value):
        if isinstance(value, Decimal):
            return format(value, "f")
        return value

    def _refuse(self, code: str):
        raise ValidationError(self.error_messages[code], code=code)

    def to_python(self, value) -> Decimal | None:
        text = str(value if value is not None else "").strip()
        if not text:
            return None
        if len(text) > self.MAX_LENGTH:
            self._refuse("invalid")
        text = text.translate(GROUPING)
        if "." in text and "," in text:
            self._refuse("mixed")
        text = text.replace(",", ".")
        if not AMOUNT_PATTERN.fullmatch(text):
            self._refuse("invalid")
        if "." in text and len(text.split(".", 1)[1]) > 2:
            self._refuse("decimals")
        amount = Decimal(text)
        if amount < 0:
            self._refuse("negative")
        if amount < self.min_value:
            self._refuse("min_value")
        if amount > self.max_value:
            self._refuse("max_value")
        return amount


class PeopleField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj) -> str:
        if obj.is_subcontractor and obj.company_id:
            return f"{obj.display_name} — {obj.company.name}"
        return obj.display_name


class PersonField(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return obj.display_name


class WorksiteForm(DirectoryChoices, forms.Form):
    """Fiche d'un chantier (FR-002) : création et modification par le bureau."""

    REQUESTER_MISSING = "Indiquez le client."
    REQUESTER_KIND_MISSING = "Choisissez le type de client."

    name = forms.CharField(
        label="Nom du chantier",
        max_length=MAX_NAME,
        error_messages={"required": "Indiquez le nom du chantier."},
        help_text="Par exemple « Immeuble Les Tilleuls – colonnes ».",
    )
    requester_id = forms.IntegerField(required=False, min_value=1)
    requester_name = forms.CharField(required=False, max_length=200)
    requester_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    requester_phone = forms.CharField(required=False, max_length=50)
    requester_email = forms.EmailField(required=False)
    building_id = forms.IntegerField(required=False, min_value=1)
    street = forms.CharField(required=False, max_length=200)
    number = forms.CharField(required=False, max_length=20)
    postal_code = forms.CharField(required=False, max_length=10)
    city = forms.CharField(required=False, max_length=100)
    quote_reference = forms.CharField(
        label="Référence du devis (bexio)", required=False, max_length=MAX_REFERENCE
    )
    # Saisie suisse (lot F7, research.md R2 et R4) : vide, « 0 », « 48763.20 » et « 48763 »
    # admis comme avant, « 12'500.50 » aussi ; le montant réaffiché se relit tel quel.
    quote_amount = AmountField(
        label="Montant du devis (CHF)",
        required=False,
        min_value=Decimal("0"),
        error_messages={"negative": "Le montant du devis ne peut pas être négatif."},
    )
    hours_budget = forms.IntegerField(
        label="Budget d'heures (facultatif)",
        required=False,
        min_value=1,
        max_value=99999,
        help_text="En heures entières. La carte « Suivi financier » le compare aux heures du "
        "chantier.",
        error_messages={
            "invalid": "Écrivez un nombre d'heures entier, par exemple 80.",
            "min_value": "Le budget d'heures est d'au moins 1 heure.",
            "max_value": "Le budget d'heures ne dépasse pas 99 999 heures.",
        },
    )
    manager = PersonField(
        label="Responsable (facultatif)",
        required=False,
        queryset=get_user_model().objects.none(),
        empty_label="Aucun",
    )
    team = PeopleField(
        label="Équipe par défaut",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checks"}),
        help_text="Elle est proposée pour chaque nouvelle étape, qui peut en changer.",
    )
    cover_upload = forms.FileField(
        label="Photo du chantier (facultative)",
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )

    def __init__(self, *args, worksite=None, **kwargs):
        self.worksite = worksite
        super().__init__(*args, **kwargs)
        current_team = list(worksite.team.all()) if worksite else []
        manager = worksite.manager if worksite else None
        # Responsable : un compte du personnel, jamais un sous-traitant (FR-026).
        active = get_user_model().objects.staff().filter(is_active=True)
        self.fields["manager"].queryset = _people(active, [manager])
        self.fields["team"].queryset = field_workers(current_team)
        if worksite is not None:
            photos = worksite.photos.filter(removed_at__isnull=True).order_by("-uploaded_at")
            self.fields["cover"] = forms.ModelChoiceField(
                label="Photo du chantier",
                required=False,
                queryset=photos,
                empty_label="La plus récente de ses photos",
            )
            self.order_fields([*self.fields])

    @staticmethod
    def initial_for(worksite) -> dict:
        return {
            "name": worksite.name,
            "requester_id": worksite.requester_id,
            "building_id": worksite.building_id,
            "quote_reference": worksite.quote_reference,
            "quote_amount": worksite.quote_amount,
            "hours_budget": worksite.hours_budget,
            "manager": worksite.manager_id,
            "team": [person.pk for person in worksite.team.all()],
            "cover": worksite.cover_id,
        }

    def clean_name(self) -> str:
        name = " ".join(self.cleaned_data["name"].split())
        if not name:
            raise ValidationError("Indiquez le nom du chantier.")
        return name

    def clean_quote_reference(self) -> str:
        return " ".join(self.cleaned_data.get("quote_reference", "").split())

    def clean_cover_upload(self):
        uploaded = self.cleaned_data.get("cover_upload")
        if uploaded:
            # Contrôle d'après le contenu et l'en-tête seuls : la photo n'est décodée qu'à
            # l'enregistrement (``files.add_photos``), une fois les droits vérifiés.
            photo_chain.check(uploaded)
        return uploaded

    def clean(self):
        cleaned = super().clean()
        self._clean_requester("requester", required=True)
        building = self._existing(Building.objects, "building_id", "Cet immeuble")
        cleaned["building"] = building
        if not building and not self._typed("building_id"):
            self._clean_new_building()
        return cleaned

    def pickers(self) -> dict:
        building = self._chosen(Building.objects.select_related("managing_agency"), "building_id")
        return {
            "requester": self._requester_picker("requester"),
            "building": self._building_picker(building),
        }


class StepForm(forms.Form):
    """Étape datée avec son équipe (FR-005) et son moment (spec 024) ; l'équipe par défaut est
    proposée à l'ajout."""

    label = forms.CharField(
        label="Libellé de l'étape",
        max_length=MAX_LABEL,
        error_messages={"required": "Indiquez le libellé de l'étape."},
        help_text=(
            "Par exemple « Dépose des appareils sanitaires ». Lu par l'équipe et dans ses "
            "messages : ni nom ni adresse."
        ),
    )
    start_date = forms.DateField(
        label="Début",
        widget=DATE_INPUT,
        error_messages={
            "required": "Indiquez la date de début.",
            "invalid": "Date de début invalide.",
        },
    )
    end_date = forms.DateField(
        label="Fin",
        widget=DATE_INPUT,
        error_messages={"required": "Indiquez la date de fin.", "invalid": "Date de fin invalide."},
    )
    slot = forms.ChoiceField(
        label="Moment",
        required=False,
        choices=AppointmentSlot.choices,
        initial=AppointmentSlot.JOURNEE.value,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text=MOMENT_HELP,
        error_messages={"invalid_choice": "Choisissez un moment."},
    )
    start_time = forms.TimeField(
        label="Heure de début",
        required=False,
        widget=TIME_INPUT,
        error_messages={"invalid": "Heure de début invalide."},
    )
    end_time = forms.TimeField(
        label="Heure de fin",
        required=False,
        widget=TIME_INPUT,
        error_messages={"invalid": "Heure de fin invalide."},
    )
    team = PeopleField(
        label="Équipe de l'étape",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "checks"}),
    )

    def __init__(self, *args, keep=(), moment=None, started=False, **kwargs):
        """``moment`` : celui de l'étape modifiée, gardé si l'envoi ne le porte pas (page ouverte
        avant la mise en ligne du moment, D-071) ; ``started`` : l'étape a commencé (FR-002)."""
        super().__init__(*args, **kwargs)
        self.fields["team"].queryset = step_people(keep)
        self.kept_moment = moment or StepMoment()
        if started:
            self.fields["slot"].help_text = f"{MOMENT_HELP} {STARTED_HELP}"

    def clean_label(self) -> str:
        label = " ".join(self.cleaned_data["label"].split())
        if not label:
            raise ValidationError("Indiquez le libellé de l'étape.")
        return label

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", ORDER_FIRST)
        if self.add_prefix("slot") not in self.data:
            # Page ouverte avant la mise en ligne du moment (D-071) : il ne change pas.
            kept = self.kept_moment
            cleaned.update(slot=kept.slot, start_time=kept.start_time, end_time=kept.end_time)
            return cleaned
        if not any(name in self.errors for name in MOMENT_FIELDS):
            moment = (cleaned.get("slot", ""), cleaned.get("start_time"), cleaned.get("end_time"))
            for name, message in slot_errors(*moment, noun="moment").items():
                self.add_error(name, message)
        return cleaned


class InvoiceForm(forms.Form):
    """Référence de facture bexio d'un chantier terminé (FR-061) ; vide : effacée."""

    invoice_reference = forms.CharField(
        label="Référence de la facture (bexio)", required=False, max_length=MAX_REFERENCE
    )


class AnnounceForm(forms.Form):
    """Fin annoncée d'une de ses étapes par un sous-traitant (lot F11, FR-025) : de aujourd'hui
    à 366 jours, remarque facultative de 200 caractères au plus."""

    fin = forms.DateField(label="Fin prévue de vos travaux", widget=DATE_INPUT)
    remarque = forms.CharField(
        label="Remarque (facultative)",
        required=False,
        max_length=MAX_ANNOUNCE_NOTE,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean_fin(self):
        end = self.cleaned_data["fin"]
        services.check_announced_end(end, timezone.localdate())
        return end


class StepChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return obj.label


class PhotosMixin:
    """Photos de l'appareil photo (une à la fois) ou de la galerie (plusieurs), comme celles
    d'une intervention (D-038) : contrôlées ici d'après leur contenu et leur en-tête, jamais
    décodées avant l'enregistrement (``files.add_photos``, D-065)."""

    PHOTOS_REQUIRED = False

    def _clean_photos(self, cleaned) -> None:
        uploads = [("camera", cleaned["camera"])] if cleaned.get("camera") else []
        uploads += [("gallery", uploaded) for uploaded in cleaned.get("gallery") or []]
        cleaned["uploads"] = [uploaded for _, uploaded in uploads]
        if not uploads:
            if self.PHOTOS_REQUIRED and not self.errors:
                raise ValidationError("Choisissez au moins une photo.")
            return
        if len(uploads) > MAX_FILES:
            raise ValidationError(TOO_MANY)
        for name, uploaded in uploads:
            try:
                photo_chain.check(uploaded)
            except ValidationError as error:
                self.add_error(name, error)


def _camera(label):
    return forms.FileField(
        label=label,
        required=False,
        widget=forms.FileInput(
            attrs={"accept": PHOTO_TYPES, "capture": "environment", "data-reduce": ""}
        ),
    )


def _gallery(label):
    return MultipleFileField(
        label=label,
        required=False,
        widget=MultipleFileInput(attrs={"accept": PHOTO_TYPES, "data-reduce": ""}),
    )


def steps_for(worksite, user=None):
    """Étapes proposées pour une photo ou une observation : toutes, ou pour un sous-traitant
    celles dont il est dans l'équipe (lot F11, FR-023) ; une autre est refusée à l'envoi."""
    steps = worksite.steps.active().in_order()
    if user is not None and user.is_subcontractor:
        steps = steps.filter(team=user)
    return steps


def _step_field():
    return StepChoiceField(
        label="Étape", required=False, queryset=None, empty_label="Le chantier (sans étape)"
    )


class PhotoForm(PhotosMixin, forms.Form):
    """Photos d'un chantier ou d'une étape au choix (FR-014) : plusieurs à la fois."""

    PHOTOS_REQUIRED = True

    step = _step_field()
    camera = _camera("Prendre une photo")
    gallery = _gallery("Choisir des photos")

    def __init__(self, *args, worksite, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = steps_for(worksite, user)

    def clean(self):
        cleaned = super().clean()
        self._clean_photos(cleaned)
        return cleaned


class ObservationForm(PhotosMixin, forms.Form):
    """Observation écrite ou dictée, avec des photos facultatives (FR-015) ; jamais notifiée."""

    step = _step_field()
    text = forms.CharField(
        label="Observation / Remarque",
        max_length=MAX_OBSERVATION,
        widget=forms.Textarea(attrs={"rows": 5}),
        error_messages={"required": "Écrivez l'observation."},
        help_text="Le micro du clavier du téléphone permet de la dicter.",
    )
    camera = _camera("Prendre une photo (facultatif)")
    gallery = _gallery("Choisir des photos (facultatif)")

    def __init__(self, *args, worksite, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = steps_for(worksite, user)

    def clean_text(self) -> str:
        text = self.cleaned_data["text"].strip()
        if not text:
            raise ValidationError("Écrivez l'observation.")
        return text

    def clean(self):
        cleaned = super().clean()
        self._clean_photos(cleaned)
        return cleaned


class ExtraWorkForm(PhotosMixin, forms.Form):
    """Travail supplémentaire écrit ou dicté (spec 020, FR-001), comme une observation : étape
    et photos facultatives. Jamais d'état ni de montant : le bureau le classe à part."""

    step = _step_field()
    text = forms.CharField(
        label="Description du travail",
        max_length=MAX_OBSERVATION,
        widget=forms.Textarea(attrs={"rows": 5}),
        error_messages={"required": "Décrivez le travail."},
        help_text="Le micro du clavier du téléphone permet de la dicter.",
    )
    camera = _camera("Prendre une photo (facultatif)")
    gallery = _gallery("Choisir des photos (facultatif)")

    def __init__(self, *args, worksite, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = worksite.steps.active().in_order()

    def clean_text(self) -> str:
        text = self.cleaned_data["text"].strip()
        if not text:
            raise ValidationError("Décrivez le travail.")
        return text

    def clean(self):
        cleaned = super().clean()
        self._clean_photos(cleaned)
        return cleaned


class LabourCostForm(forms.Form):
    """Coût horaire moyen (spec 020, FR-017, D-334) : de CHF 0,01 à CHF 999,99 de l'heure, le
    même pour tous les intervenants ; réglé par la Direction."""

    hourly_rate = AmountField(
        label="Coût horaire moyen (CHF de l'heure)",
        max_value=Decimal("999.99"),
        help_text="Salaire et charges d'une heure de travail, en moyenne. Par exemple 65.00.",
        error_messages={"max_value": "Le coût horaire ne dépasse pas CHF 999,99 de l'heure."},
    )


FIRST_DEPOSIT_DAY = date(2000, 1, 1)


class DepositForm(forms.Form):
    """Acompte d'un chantier (spec 020, FR-012, D-332) : montant en saisie suisse, date
    (aujourd'hui proposé, ni après aujourd'hui ni avant 2000), référence bexio facultative."""

    amount = AmountField(label="Montant (CHF)")
    day = forms.DateField(
        label="Date",
        widget=DATE_INPUT,
        error_messages={"required": "Indiquez la date de l'acompte.", "invalid": "Date invalide."},
    )
    # Espaces de bord retirés par le champ lui-même (data-model.md).
    reference = forms.CharField(
        label="Référence bexio (facultative)",
        required=False,
        max_length=MAX_REFERENCE,
        help_text="Par exemple le numéro de la facture d'acompte dans bexio.",
    )

    def __init__(self, *args, today: date, **kwargs):
        kwargs.setdefault("initial", {"day": today})
        super().__init__(*args, **kwargs)
        self.today = today

    def clean_day(self) -> date:
        day = self.cleaned_data["day"]
        if day > self.today:
            raise ValidationError("La date d'un acompte ne peut pas être après aujourd'hui.")
        if day < FIRST_DEPOSIT_DAY:
            raise ValidationError("La date d'un acompte ne peut pas être avant le 01.01.2000.")
        return day


class DocumentForm(forms.Form):
    """Plan ou document ajouté par le bureau (FR-040) : jamais « avec prix » et visible."""

    kind = forms.ChoiceField(
        label="Classer dans",
        choices=DocumentKind.choices,
        initial=DocumentKind.DOCUMENT,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
    )
    label = forms.CharField(
        label="Libellé (facultatif)",
        required=False,
        max_length=MAX_LABEL,
        help_text="À défaut, le nom du fichier.",
    )
    has_prices = forms.BooleanField(label="Contient des prix", required=False)
    team_visible = forms.BooleanField(
        label="Visible par l'équipe",
        required=False,
        help_text="Les intervenants du chantier le voient au téléphone.",
    )

    def clean_label(self) -> str:
        return " ".join(self.cleaned_data.get("label", "").split())

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("has_prices") and cleaned.get("team_visible"):
            self.add_error("team_visible", PRICES_HIDDEN)
        return cleaned


class DocumentAddForm(DocumentForm):
    file = forms.FileField(
        label="Fichier (PDF ou image)",
        error_messages={"required": "Choisissez le fichier."},
        widget=forms.ClearableFileInput(
            attrs={"accept": "application/pdf,image/jpeg,image/png,image/webp"}
        ),
    )

    field_order = ["file", "kind", "label", "has_prices", "team_visible"]


def team_names(users) -> str:
    """« Lou Lavabo, Tom Terrain » : une équipe dans l'ordre alphabétique."""
    return ", ".join(person.display_name for person in sorted(users, key=name_order))


def search_filter(text: str, *, with_client: bool) -> Q:
    """Recherche de la liste (FR-001), mot à mot : nom, numéro, rue, localité, et le client
    pour le bureau ; le terrain ne lit pas le client, il ne cherche pas par lui (D-221).
    Accents et majuscules ignorés (lot F8, R7) : la règle du groupe « Chantiers » de la
    recherche globale, qui mène à cette liste."""
    query = Q()
    for word in text.split():
        found = (
            containing("name", word)
            | containing("number", word)
            | containing("building__street", word)
            | containing("building__city", word)
        )
        if with_client:
            found |= containing("requester__name", word)
        query &= found
    return query
