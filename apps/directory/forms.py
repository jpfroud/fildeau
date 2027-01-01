"""Formulaires des fiches du répertoire (FR-023, FR-053, D-024)."""

import re
from datetime import timedelta

from django import forms
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from apps.core.confirm import confirmed
from apps.core.seen import SeenMixin
from apps.core.templatetags.texts import de

from . import normalize, pickers, services
from .models import Building, Location, LocationKind, Person, Requester, RequesterKind

POSTAL_CODE = "Le NPA compte 4 chiffres (5 en France)."
COMPANY_NOTES = 1000
GONE_PERSON = "Cette personne n'est plus dans le répertoire : recherchez-la à nouveau."


def clean_postal_code(value: str) -> str:
    value = re.sub(r"\s", "", value or "")
    if not re.fullmatch(r"[0-9]{4,5}", value):
        raise forms.ValidationError(POSTAL_CODE)
    return value


class PhoneField(forms.CharField):
    """Le champ de téléphone de tous les formulaires : la règle de ``normalize.phone`` (R56-10,
    D-732), avant le contrôle de la longueur, et le clavier du téléphone (P43-9)."""

    widget = forms.TelInput

    def to_python(self, value):
        return normalize.phone(super().to_python(value))


class NamedMixin:
    """Un nom se retrouve par ses lettres et ses chiffres : « ? » n'en est pas un (D-901) ;
    dans tous les alphabets (D-893)."""

    def clean_name(self):
        name = self.cleaned_data["name"]
        if not normalize.name_key(name):
            raise forms.ValidationError("Indiquez le nom.")
        return name


class RequesterForm(NamedMixin, SeenMixin, forms.ModelForm):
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


def _already(text: str, kind: str, same):
    """Un doublon : ce qui existe déjà, avec le lien vers sa fiche (R09-13)."""
    url = reverse(f"directory:{kind}", args=[same.pk])
    return format_html('{} : <a href="{}">{}</a>.', text, url, getattr(same, "place", "") or same)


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
        widgets = {"postal_code": forms.TextInput(attrs={"inputmode": "numeric"})}
        error_messages = {
            "street": {"required": "Indiquez la rue."},
            "postal_code": {"required": "Indiquez le NPA."},
            "city": {"required": "Indiquez la localité."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        agency = self.fields["managing_agency"]
        # La régie enregistrée reste proposée, même si sa fiche a changé de type depuis (D-901).
        kept = Q(kind=RequesterKind.REGIE) | Q(pk=self.instance.managing_agency_id)
        agency.queryset = Requester.objects.filter(kept).order_by("name_key")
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
            key = services.settle_address(*parts)
            known = Building.objects.filter(normalized_key=key).exclude(pk=self.instance.pk)
            if same := known.first():
                raise forms.ValidationError(
                    _already("Cette adresse existe déjà dans le répertoire", "building", same)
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
            same := Location.objects.filter(
                **services.settle_floor(
                    self.instance.building_id,
                    self.instance.kind,
                    cleaned.get("floor", ""),
                    cleaned.get("designation", ""),
                )
            )
            .exclude(pk=self.instance.pk)
            .first()
        ):
            raise forms.ValidationError(
                _already("Ce lieu existe déjà dans cet immeuble", "location", same)
            )
        return cleaned


class PersonForm(NamedMixin, SeenMixin, forms.ModelForm):
    optional_fields = ("phone", "email", "notes")

    class Meta:
        model = Person
        fields = ["name", "phone", "email", "notes"]
        field_classes = {"phone": PhoneField}
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}
        error_messages = {"name": {"required": "Indiquez le nom."}}


def _date_input() -> forms.DateInput:
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


# Au-delà, une date d'occupant est sans doute une faute de frappe (« 0026 », « 2072 »).
LONG_AGO, FAR_AHEAD = timedelta(days=100 * 365), timedelta(days=2 * 365)


def _ask_far_dates(form, *names: str) -> None:
    """Une entrée ou une sortie très éloignée se confirme avant d'être enregistrée (D-902)."""
    today = timezone.localdate()
    days = [form.cleaned_data.get(name) for name in names]
    far = [day for day in days if day and not today - LONG_AGO <= day <= today + FAR_AHEAD]
    if far and not form.errors:
        shown = " et ".join(f"{day:%d.%m.}{day.year:04}" for day in far)
        confirmed(
            form,
            "far_date",
            why=f"Date très éloignée : {shown}. Vérifiez l'année.",
            label=f"Oui, c'est bien le {shown}",
            subject=" ".join(day.isoformat() for day in far),
        )


class OccupantForm(forms.Form):
    """Nouvel occupant d'un logement : celui qui habite là ce jour-là sort à sa date d'entrée.

    La personne se choisit ou s'écrit comme le contact d'une intervention (R09-5). Une entrée avant
    celle du dernier occupant demande de corriger aussi la sienne, sur la même page (R09-4) : celle
    d'une personne venue d'un bon est le jour du bon, pas le jour où elle a emménagé."""

    # Une page ouverte avant la mise en ligne envoie encore ces noms (D-071).
    FORMER_NAMES = {"person": "contact_id", "name": "contact_name", "phone": "contact_phone"}

    contact_id = forms.CharField(required=False)
    contact_name = forms.CharField(required=False, max_length=200)
    contact_phone = PhoneField(required=False, max_length=50)
    start_date = forms.DateField(
        label="Date d'entrée",
        widget=_date_input(),
        error_messages={"required": "Indiquez la date d'entrée."},
    )
    previous_start = forms.DateField(required=False, widget=_date_input())

    def __init__(self, data=None, *args, location, **kwargs):
        self.location = location
        # Le dernier entré, quand sa date est à corriger : son champ se montre.
        self.previous = None
        if data is not None and "contact_id" not in data and "contact_name" not in data:
            data = data.copy()
            for former, name in self.FORMER_NAMES.items():
                data[name] = data.get(former, "")
        super().__init__(data, *args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        pk = pickers.parse_id(cleaned.get("contact_id"))
        cleaned["person"] = Person.objects.filter(pk=pk).first() if pk else None
        if pk and cleaned["person"] is None:
            self.add_error("contact_id", GONE_PERSON)
        elif not pk and not normalize.text(cleaned.get("contact_name")):
            self.add_error("contact_name", "Indiquez le nom du nouvel occupant.")
        if start_date := cleaned.get("start_date"):
            self._clean_order(cleaned, start_date)
        _ask_far_dates(self, "start_date", "previous_start")
        return cleaned

    def _clean_order(self, cleaned, start_date) -> None:
        last = services.last_entered(self.location)
        if last is None or start_date >= last.start_date:
            return
        if cleaned["person"] == last.person:
            self.add_error("start_date", entered_before(last))
            return
        self.previous = last
        shown = self["previous_start"]
        shown.label = f"Date d'entrée {de(last.person.name)}"
        moved = cleaned.get("previous_start")
        if moved is None:
            # Sa date d'aujourd'hui, à corriger ; un refus de saisie garde le sien.
            shown.field.widget.attrs["value"] = f"{last.start_date:%Y-%m-%d}"
            if "previous_start" not in self.errors:
                self.add_error(
                    "start_date", f"{_since(last)} : corrigez aussi sa date d'entrée, ci-dessous."
                )
        elif moved > start_date:
            self.add_error(
                "previous_start",
                f"Au plus tard le {start_date:%d.%m.%Y}, l'entrée du nouvel occupant.",
            )
        else:
            for text in occupancy_errors(last, moved, last.end_date).values():
                self.add_error("previous_start", text)

    def picker(self) -> pickers.Picker:
        """Sélecteur de la personne : celle qui est choisie, ou ce qui vient d'être écrit."""
        pk = pickers.parse_id(self["contact_id"].value())
        names = {"id": "contact_id", "name": "contact_name", "phone": "contact_phone"}
        return pickers.contact_picker(
            selected=Person.objects.filter(pk=pk).first() if pk else None,
            values={short: self[f"contact_{short}"].value() or "" for short in ("name", "phone")},
            errors={
                short: self.errors[name] for short, name in names.items() if name in self.errors
            },
        )


def _since(occupancy) -> str:
    """« Mme Modèle habite là depuis le 10.01.2026 » ; « habitait », si elle en est partie."""
    there = services.current_occupancy(occupancy.location) == occupancy
    verb = "habite" if there else "habitait"
    return f"{occupancy.person.name} {verb} là depuis le {occupancy.start_date:%d.%m.%Y}"


def _dates_link(occupancy):
    """« Corriger ses dates » : la page des dates de cet occupant."""
    url = reverse("directory:occupancy_update", args=[occupancy.pk])
    return format_html('<a href="{}">Corriger ses dates</a>', url)


def leaving_already(occupancy):
    """Refus d'une entrée de qui habite déjà là, son départ noté : ce départ se corrige (D-901)."""
    return format_html(
        "{}, avec un départ noté le {}. {}",
        _since(occupancy),
        f"{occupancy.end_date:%d.%m.%Y}",
        _dates_link(occupancy),
    )


def entered_before(occupancy):
    """Refus d'une entrée avant celle de cet occupant : où corriger la sienne d'abord (R09-4)."""
    return format_html("{}. {}", _since(occupancy), _dates_link(occupancy))


def occupancy_errors(occupancy, start_date, end_date) -> dict:
    """Ce qui empêche ces dates : une sortie avant l'entrée, l'occupant d'avant recouvert, ou celui
    d'après déjà entré ; chaque refus mène aux dates à corriger d'abord (R09-4)."""
    before, after = services.neighbours(occupancy)
    if before and start_date < before.start_date:
        return {"start_date": entered_before(before)}
    if end_date and end_date < start_date:
        return {"end_date": "La sortie ne peut pas précéder l'entrée."}
    if after and (start_date > after.start_date or end_date is None or end_date > after.start_date):
        late = "start_date" if start_date > after.start_date else "end_date"
        return {
            late: format_html(
                "{} y entre le {} : indiquez ce jour-là au plus tard. {}",
                after.person.name,
                f"{after.start_date:%d.%m.%Y}",
                _dates_link(after),
            )
        }
    return {}


class OccupancyForm(SeenMixin, forms.Form):
    """Dates d'un occupant corrigées, ou son départ noté (R09-4, D-782)."""

    optional_fields = ("end_date",)

    start_date = forms.DateField(
        label="Entrée",
        widget=_date_input(),
        error_messages={"required": "Indiquez la date d'entrée."},
    )
    end_date = forms.DateField(
        label="Sortie",
        required=False,
        widget=_date_input(),
        help_text="Vide tant que la personne habite là.",
    )

    def __init__(self, *args, occupancy, **kwargs):
        self.occupancy = occupancy
        saved = {"start_date": occupancy.start_date, "end_date": occupancy.end_date}
        super().__init__(*args, initial=saved, **kwargs)

    def clean(self):
        cleaned = super().clean()
        if (start_date := cleaned.get("start_date")) and "end_date" not in self.errors:
            errors = occupancy_errors(self.occupancy, start_date, cleaned.get("end_date"))
            for name, text in errors.items():
                self.add_error(name, text)
        # Une date déjà enregistrée ne se redemande pas.
        _ask_far_dates(self, *(n for n in ("start_date", "end_date") if n in self.changed_data))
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
