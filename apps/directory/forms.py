"""Formulaires des fiches du répertoire (FR-023, FR-053, D-024)."""

import re

from django import forms

from apps.core.seen import SeenMixin

from . import normalize, pickers, services
from .models import Building, Location, LocationKind, Person, Requester, RequesterKind

POSTAL_CODE = "Le NPA compte 4 chiffres (5 en France)."
COMPANY_NOTES = 1000
GONE_PERSON = "Cette personne n'est plus dans le répertoire : recherchez-la à nouveau."


def clean_postal_code(value: str) -> str:
    value = re.sub(r"\s", "", value or "")
    if not re.fullmatch(r"\d{4,5}", value):
        raise forms.ValidationError(POSTAL_CODE)
    return value


class PhoneField(forms.CharField):
    """Le champ de téléphone de tous les formulaires : la règle de ``normalize.phone`` (R56-10,
    D-732), avant le contrôle de la longueur."""

    def to_python(self, value):
        return normalize.phone(super().to_python(value))


class RequesterForm(SeenMixin, forms.ModelForm):
    optional_fields = ("phone", "email", "address", "notes")

    class Meta:
        model = Requester
        fields = ["kind", "name", "phone", "email", "address", "notes"]
        field_classes = {"phone": PhoneField}
        # « Remarques », comme la fiche d'une entreprise (relecture iPad R-128, D-539).
        labels = {
            "kind": "Type",
            "name": "Nom ou raison sociale",
            "address": "Adresse",
            "notes": "Remarques",
        }
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        error_messages = {
            "kind": {"required": "Choisissez le type de demandeur."},
            "name": {"required": "Indiquez le nom."},
        }


class BuildingForm(SeenMixin, forms.ModelForm):
    optional_fields = ("managing_agency",)
    # Concierge de l'immeuble (demande A10, D-617) : choisi ou écrit, comme le contact sur place.
    concierge_id = forms.CharField(required=False, label="Concierge")
    concierge_name = forms.CharField(required=False, max_length=200)
    concierge_phone = PhoneField(required=False, max_length=50)

    class Meta:
        model = Building
        fields = ["street", "number", "postal_code", "city", "managing_agency"]
        # « N° », comme dans « Nouvelle intervention » : « Numéro (facultatif) » passait sur deux
        # lignes au téléphone, et le champ descendait sous celui de la rue (constat R09-17).
        labels = {"number": "N°", "postal_code": "NPA", "managing_agency": "Régie"}
        error_messages = {
            "street": {"required": "Indiquez la rue."},
            "postal_code": {"required": "Indiquez le NPA."},
            "city": {"required": "Indiquez la localité."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        agency = self.fields["managing_agency"]
        agency.queryset = Requester.objects.filter(kind=RequesterKind.REGIE).order_by("name_key")
        agency.empty_label = "Aucune"
        # Le concierge enregistré entre dans l'empreinte (D-661) : deux personnes qui le changent,
        # la deuxième est avertie et rien d'elle n'est écrit.
        self.initial["concierge_id"] = str(self.instance.concierge_id or "")

    def clean_postal_code(self):
        return clean_postal_code(self.cleaned_data.get("postal_code"))

    def clean(self):
        cleaned = super().clean()
        parts = [cleaned.get(name, "") for name in ("street", "number", "postal_code", "city")]
        if all(parts[i] for i in (0, 2, 3)):
            key = normalize.building_key(*parts)
            if Building.objects.filter(normalized_key=key).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError(
                    "Cette adresse existe déjà dans le répertoire : corrigez plutôt cet immeuble."
                )
        self._clean_concierge(cleaned)
        return cleaned

    def _clean_concierge(self, cleaned) -> None:
        pk = pickers.parse_id(cleaned.get("concierge_id"))
        cleaned["concierge"] = Person.objects.filter(pk=pk).first() if pk else None
        if pk and cleaned["concierge"] is None:
            self.add_error("concierge_id", GONE_PERSON)
        if not normalize.text(cleaned.get("concierge_name")):
            cleaned["concierge_name"] = ""

    def concierge(self) -> dict:
        """Ce que ``services.set_concierge`` attend, une fois le formulaire valide."""
        data = self.cleaned_data
        return {
            "person": data["concierge"],
            "name": data["concierge_name"],
            "phone": data.get("concierge_phone", "").strip(),
        }

    def concierge_picker(self) -> pickers.Picker:
        """Sélecteur du concierge : l'enregistré, ou ce qui vient d'être envoyé et ses erreurs."""
        if not self.is_bound:
            return pickers.person_picker("concierge", selected=self.instance.concierge)
        pk = pickers.parse_id(self.data.get("concierge_id"))
        names = {"id": "concierge_id", "name": "concierge_name", "phone": "concierge_phone"}
        return pickers.person_picker(
            "concierge",
            selected=Person.objects.filter(pk=pk).first() if pk else None,
            values={short: self.data.get(f"concierge_{short}", "") for short in ("name", "phone")},
            errors={short: self.errors.get(name, []) for short, name in names.items()},
        )


class LocationForm(SeenMixin, forms.ModelForm):
    class Meta:
        model = Location
        fields = ["floor", "designation"]
        labels = {"designation": "N° ou nom du logement"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Le libellé court de la nature du lieu, comme dans « Nouvelle intervention » (D-468).
        if self.instance.kind == LocationKind.PARTIE_COMMUNE:
            self.fields["designation"].label = "Emplacement"

    def clean(self):
        cleaned = super().clean()
        floor_key = normalize.floor_key(cleaned.get("floor", ""))
        designation_key = normalize.designation_key(cleaned.get("designation", ""))
        if self.instance.kind == LocationKind.PARTIE_COMMUNE and not designation_key:
            self.add_error("designation", "Indiquez l'emplacement de la partie commune.")
        elif not floor_key and not designation_key:
            self.add_error("floor", "Indiquez l'étage ou le logement (n° ou désignation).")
        elif (
            Location.objects.filter(
                building=self.instance.building,
                kind=self.instance.kind,
                floor_key=floor_key,
                designation_key=designation_key,
            )
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("Ce lieu existe déjà dans cet immeuble.")
        return cleaned


class PersonForm(SeenMixin, forms.ModelForm):
    optional_fields = ("phone", "email", "notes")

    class Meta:
        model = Person
        fields = ["name", "phone", "email", "notes"]
        field_classes = {"phone": PhoneField}
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}
        error_messages = {"name": {"required": "Indiquez le nom."}}


class OccupantForm(forms.Form):
    """Nouvel occupant d'un logement : l'occupation en cours est close à sa date d'entrée."""

    optional_fields = ("phone",)

    person = forms.ModelChoiceField(
        queryset=Person.objects.all(), required=False, widget=forms.HiddenInput
    )
    name = forms.CharField(label="Nom", max_length=200, required=False)
    phone = PhoneField(label="Téléphone", max_length=50, required=False)
    start_date = forms.DateField(
        label="Date d'entrée",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"required": "Indiquez la date d'entrée."},
    )

    def __init__(self, *args, location, **kwargs):
        self.location = location
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("person") and not normalize.text(cleaned.get("name")):
            self.add_error("name", "Indiquez le nom du nouvel occupant.")
        if start_date := cleaned.get("start_date"):
            try:
                services.check_new_occupant(self.location, start_date)
            except forms.ValidationError as error:
                self.add_error("start_date", error)
        return cleaned


class CompanyForm(SeenMixin, forms.Form):
    """Fiche d'une entreprise (lot F11, FR-006) ; enregistrée par ``Company.update_from``, qui
    refuse le nom d'une autre entreprise (même clé, D-305)."""

    optional_fields = ("metier", "telephone", "email", "adresse", "remarques")

    FIELDS = {
        "nom": "name",
        "metier": "trade",
        "telephone": "phone",
        "email": "email",
        "adresse": "address",
        "remarques": "notes",
    }

    nom = forms.CharField(label="Nom", max_length=120)
    metier = forms.CharField(label="Métier", max_length=80, required=False)
    telephone = PhoneField(label="Téléphone", max_length=30, required=False)
    # 254 : la colonne de l'entreprise (le validateur de Django admet 320 caractères).
    email = forms.EmailField(label="E-mail", max_length=254, required=False)
    # Sur plusieurs lignes, comme l'adresse d'un client ou d'une régie (relecture iPad R-128).
    adresse = forms.CharField(
        label="Adresse",
        max_length=200,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    remarques = forms.CharField(
        label="Remarques",
        max_length=COMPANY_NOTES,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    @classmethod
    def initial_for(cls, company) -> dict:
        return {name: getattr(company, field) for name, field in cls.FIELDS.items()}

    def values(self) -> dict:
        return {field: self.cleaned_data[name] for name, field in self.FIELDS.items()}

    def add_model_errors(self, error) -> None:
        """Erreurs de ``update_from`` (champs du modèle) rendues sous les champs du formulaire."""
        fields = {field: name for name, field in self.FIELDS.items()}
        for field, messages in error.message_dict.items():
            for message in messages:
                self.add_error(fields.get(field), message)
