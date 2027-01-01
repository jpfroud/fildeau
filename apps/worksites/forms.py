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
from django.forms.utils import ErrorDict
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.core import office_files, video
from apps.core.dates import plausible
from apps.core.search import containing, full_text, matching, words
from apps.core.seen import SeenMixin
from apps.core.submissions import OnceForm
from apps.core.templatetags.texts import swiss_amount
from apps.core.uploads import size_attrs
from apps.directory.forms import PhoneField
from apps.directory.models import Building, Requester
from apps.interventions import attachments as attachment_chain
from apps.interventions import photos as photo_chain
from apps.interventions.appointments import AppointmentSlot, StepMoment, slot_errors
from apps.interventions.attachments import MAX_FILES
from apps.interventions.forms import (
    KIND_CHOICES,
    DirectoryChoices,
    MultipleFileField,
    MultipleFileInput,
)
from apps.interventions.forms_field import PHOTO_ATTRS
from apps.interventions.models import MAX_ATTACHMENT_SIZE
from apps.interventions.planning import name_order

from . import crew, services, shift
from .models import (
    MAX_AMOUNT,
    MAX_ANNOUNCE_NOTE,
    MAX_CONTACT,
    MAX_LABEL,
    MAX_NAME,
    MAX_OBSERVATION,
    MAX_PHONE,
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
# Téléphone du contact sur place (rang 12, D-487) : la règle des employés (apps/staff/forms.py).
PHONE = re.compile(r"[0-9 +().\-]*")
PHONE_ONLY = "Chiffres, espaces et « + ( ) - . » seulement."
TOO_MANY = f"Envoyez {MAX_FILES} photos au plus à la fois."
# Les mots de « Documents » (C-G11), sous « Contient des prix » comme là-bas.
PRICES_HIDDEN = (
    "Un document qui contient des prix reste au bureau : choisissez «\u00a0Bureau "
    "seulement\u00a0» ou décochez «\u00a0Contient des prix\u00a0»."
)
LABEL_FOR_ONE = (
    "Un titre se donne à un seul fichier : videz le titre, ou envoyez les fichiers un à un."
)


# Le même ordre partout, celui de la page « Employés » (R45-7, D-824) ; une liste déjà lue se range
# par ``planning.name_order``.
PEOPLE_ORDER = ("last_name", "first_name", "username")


def _people(queryset, keep=()):
    """Comptes proposés, plus ceux déjà choisis ; dans l'ordre des noms."""
    keep_ids = [person.pk for person in keep if person is not None]
    found = queryset | get_user_model().objects.filter(pk__in=keep_ids)
    return found.distinct().order_by(*PEOPLE_ORDER)


def field_workers(keep=()):
    """Intervenants actifs du terrain (équipes), plus les membres déjà choisis."""
    active = get_user_model().objects.reachable().filter(is_field_worker=True)
    return _people(active, keep)


def step_people(keep=()):
    """Équipe d'une étape (lot F11, FR-026) : les techniciens actifs, puis les sous-traitants
    dont l'accès court ; un membre déjà choisi reste proposé, même après la fin de son accès."""
    users = get_user_model().objects
    offered = users.reachable().filter(Q(is_field_worker=True) | Q(role=Role.SOUS_TRAITANT))
    keep_ids = [person.pk for person in keep if person is not None]
    found = (offered | users.filter(pk__in=keep_ids)).distinct()
    subcontractor_last = Case(When(role=Role.SOUS_TRAITANT, then=1), default=0)
    return (
        found.select_related("company")
        .annotate(subcontractor_last=subcontractor_last)
        .order_by("subcontractor_last", *PEOPLE_ORDER)
    )


class AmountField(forms.Field):
    """Montant en francs saisi à la suisse (spec 020, research.md R4, TM-083).

    Champ texte (``inputmode="decimal"``) : un ``type="number"`` refuserait « 12'500 » dans le
    navigateur (revue, constat 2.2). Lu ici, sur le serveur : « 12'500.50 », « 12 500,50 »,
    « 12’500 » ; refusés : point et virgule mêlés, plus de deux décimales, hors des bornes que
    chaque champ donne. Un montant enregistré se réaffiche à la suisse (« 48'763.20 », D-391)
    et se relit tel quel.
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
            return swiss_amount(value)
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


# Une personne dont le compte est désactivé reste nommée, avec ces mots, là où le bureau choisit
# le responsable et les équipes, et dans « Client et équipe » (lot des employés, « Encore à son
# nom » ; comme le conducteur d'un véhicule).
INACTIVE = "compte désactivé"


def person_name(user) -> str:
    """« Lou Lavabo », ou « Lou Lavabo (compte désactivé) »."""
    here = user.is_active and not user.has_left
    return user.display_name if here else f"{user.display_name} ({INACTIVE})"


class PeopleField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj) -> str:
        if obj.is_subcontractor and obj.company_id:
            return f"{person_name(obj)} — {obj.company.name}"
        return person_name(obj)


class PhotoChoice(forms.RadioSelect):
    """Photo affichée d'un chantier (B-G17, D-369) : une vignette par photo, à choisir, au lieu
    d'un menu de noms de fichiers ; « La plus récente » d'abord. Le nom du fichier reste pour les
    lecteurs d'écran."""

    option_template_name = "worksites/widgets/photo_option.html"

    def __init__(self, *args, number="", **kwargs):
        super().__init__(*args, **kwargs)
        self.number = number

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        photo = getattr(value, "instance", None)
        option["thumb"] = (
            reverse("worksites:photo_thumb", args=[self.number, photo.pk]) if photo else ""
        )
        return option


class PersonField(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return person_name(obj)


class WorksiteForm(SeenMixin, DirectoryChoices, forms.Form):
    """Fiche d'un chantier (FR-002) : création et modification par le bureau. À la modification,
    la page porte l'empreinte de ce qu'elle montre (D-661, D-671) : un devis corrigé entre-temps
    par quelqu'un d'autre n'est jamais remis à son ancienne valeur."""

    optional_fields = (
        *("contact_name", "contact_phone", "quote_reference", "quote_amount", "hours_budget"),
        *("manager", "team", "cover_upload"),
    )

    REQUESTER_MISSING = "Indiquez le client."
    REQUESTER_KIND_MISSING = "Choisissez le type de client."

    name = forms.CharField(
        label="Nom du chantier",
        max_length=MAX_NAME,
        error_messages={"required": "Indiquez le nom du chantier."},
        help_text="Par exemple « Immeuble Les Tilleuls – colonnes ».",
    )
    # Libellés des légendes de la page : le message d'une page dépassée nomme ce qui a changé.
    requester_id = forms.IntegerField(label="Client", required=False, min_value=1)
    requester_name = forms.CharField(required=False, max_length=200)
    requester_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    requester_phone = PhoneField(required=False, max_length=50)
    requester_email = forms.EmailField(required=False)
    building_id = forms.IntegerField(label="Lieu", required=False, min_value=1)
    street = forms.CharField(required=False, max_length=200)
    number = forms.CharField(required=False, max_length=20)
    postal_code = forms.CharField(required=False, max_length=10)
    city = forms.CharField(required=False, max_length=100)
    # Contact sur place (lot L5, rang 12, D-487) : facultatif, lu par toute l'équipe.
    contact_name = forms.CharField(
        label="Contact sur place",
        required=False,
        max_length=MAX_CONTACT,
        help_text="Concierge ou responsable sur place. Visible par l'équipe du chantier, "
        "sous-traitants compris : ni prix ni nom de régie.",
    )
    # « Téléphone » seul, à côté de « Contact sur place » : les deux champs restent alignés.
    contact_phone = PhoneField(
        label="Téléphone",
        required=False,
        max_length=MAX_PHONE,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "off"}),
        help_text="L'équipe l'appelle depuis la fiche, d'un toucher.",
    )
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
        label="Budget d'heures",
        required=False,
        min_value=1,
        max_value=99999,
        # La comparaison est dans la carte « Heures » (relecture iPad R-124, D-539).
        help_text="En heures entières. La carte « Heures » du chantier le compare aux heures "
        "faites.",
        error_messages={
            "invalid": "Écrivez un nombre d'heures entier, par exemple 80.",
            "min_value": "Le budget d'heures est d'au moins 1 heure.",
            "max_value": "Le budget d'heures ne dépasse pas 99 999 heures.",
        },
    )
    manager = PersonField(
        label="Responsable",
        required=False,
        queryset=get_user_model().objects.none(),
        empty_label="Aucun",
    )
    team = PeopleField(
        label="Équipe par défaut",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
        help_text="Proposée à chaque nouvelle étape ; vous pouvez la changer.",  # R-45
    )
    # Tuile de la maquette s1-09 (D-367) : « Photo du chantier » à la création, « Ajouter une
    # autre photo » ensuite, sous les vignettes de « Photo affichée » (B-G17).
    cover_upload = forms.FileField(
        label="Photo du chantier",
        required=False,
        widget=forms.FileInput(attrs=dict(PHOTO_ATTRS)),
        help_text="JPEG, PNG ou WebP, 20 Mo au plus.",
    )

    def __init__(self, *args, worksite=None, **kwargs):
        self.worksite = worksite
        super().__init__(*args, **kwargs)
        current_team = list(worksite.team.all()) if worksite else []
        manager = worksite.manager if worksite else None
        # Responsable : un compte du personnel, jamais un sous-traitant (FR-026).
        active = get_user_model().objects.staff().reachable()
        self.fields["manager"].queryset = _people(active, [manager])
        self.fields["team"].queryset = field_workers(current_team)
        if worksite is not None:
            photos = worksite.photos.filter(removed_at__isnull=True).order_by("-uploaded_at")
            self.fields["cover"] = forms.ModelChoiceField(
                label="Photo affichée",
                required=False,
                blank=True,
                queryset=photos,
                empty_label="La plus récente",
                widget=PhotoChoice(attrs={"class": "photo-pick"}, number=worksite.number),
            )
            self.fields["cover_upload"].label = "Ajouter une autre photo"
            self.order_fields([*self.fields])

    # Valeurs de départ de « Nouveau chantier » (spec 022, R1, R10) : nom de l'adresse → champ.
    START = {
        "nom": "name",
        "devis": "quote_reference",
        "montant": "quote_amount",
        "client": "requester_id",
        "client_nom": "requester_name",  # client d'un devis bexio pas encore au répertoire (R21-5)
    }

    @classmethod
    def start_values(cls, query) -> dict:
        """Valeurs de départ lues dans l'adresse : chacune passe par son champ, une valeur
        invalide est ignorée ; rien n'est enregistré (la page reste un formulaire vide)."""
        fields = cls().fields
        found = {}
        for key, name in cls.START.items():
            raw = str(query.get(key, "")).strip()
            if not raw:
                continue
            try:
                value = fields[name].clean(raw)
            except ValidationError:
                continue
            if isinstance(value, str):
                value = " ".join(value.split())
            if name == "requester_id" and not Requester.objects.filter(pk=value).exists():
                continue
            found[name] = value
        return found

    @staticmethod
    def initial_for(worksite) -> dict:
        return {
            "name": worksite.name,
            "requester_id": worksite.requester_id,
            "building_id": worksite.building_id,
            "contact_name": worksite.contact_name,
            "contact_phone": worksite.contact_phone,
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

    def clean_contact_name(self) -> str:
        return " ".join(self.cleaned_data["contact_name"].split())

    def clean_contact_phone(self) -> str:
        """La règle du téléphone des employés (lot F4) : le lien « Appeler » reste un numéro."""
        phone = " ".join(self.cleaned_data["contact_phone"].split())
        if not PHONE.fullmatch(phone):
            raise ValidationError(PHONE_ONLY)
        return phone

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


class NewWorksiteForm(OnceForm, WorksiteForm):
    """« Nouveau chantier » : envoyé deux fois, un seul chantier (D-906)."""


# Liste des noms proposés au libellé d'une étape (lot L5, D-413).
SUGGESTIONS_ID = "ws-usual-steps"
# Aide du libellé d'une étape (spéc. 024, D-095) : gardée quand la liste des étapes habituelles
# s'y ajoute (lot L5, D-413). Une phrase avec son sujet, « nom » d'une personne (revue GStack,
# passe 3).
TEAM_READS = (
    "L'équipe lit le nom de l'étape, aussi dans ses messages : n'y mettez ni nom de personne "
    "ni adresse."
)


class StepForm(SeenMixin, forms.Form):
    """Étape datée avec son équipe (FR-005) et son moment (spec 024) ; l'équipe par défaut est
    proposée à l'ajout. ``initial_for`` : l'étape telle qu'elle est enregistrée, à l'envoi aussi
    (D-661)."""

    optional_fields = ("team",)

    label = forms.CharField(
        label="Nom de l'étape",  # comme « Nouveau chantier » (R-51)
        max_length=MAX_LABEL,
        error_messages={"required": "Indiquez le nom de l'étape."},
        help_text=f"Par exemple « Dépose des appareils sanitaires ». {TEAM_READS}",
    )
    start_date = forms.DateField(
        label="Début",
        validators=[plausible],
        widget=DATE_INPUT,
        error_messages={
            "required": "Indiquez la date de début.",
            "invalid": "Date de début invalide.",
        },
    )
    end_date = forms.DateField(
        label="Fin",
        validators=[plausible],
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
        # Guillemets insécables : « ne reste jamais seul en fin de ligne sous un champ étroit.
        help_text="Seulement avec «\u00a0Heures précises\u00a0».",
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
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
    )

    def __init__(
        self, *args, keep=(), moment=None, started=False, suggestions=(), step=None, **kwargs
    ):
        """``moment`` : celui de l'étape modifiée, gardé si l'envoi ne le porte pas (page ouverte
        avant la mise en ligne du moment, D-071) ; ``started`` : l'étape a commencé (FR-002) ;
        ``suggestions`` : les étapes habituelles pas encore sur le chantier (lot L5, D-413) ;
        ``step`` : l'étape modifiée, qui ne compte pas dans ce que chacun a déjà (D-684)."""
        super().__init__(*args, **kwargs)
        self.step = step
        self.fields["team"].queryset = step_people(keep)
        self.kept_moment = moment or StepMoment()
        if started:
            self.fields["slot"].help_text = f"{MOMENT_HELP} {STARTED_HELP}"
        # Étapes habituelles pas encore sur ce chantier (lot L5, D-485, D-413) : proposées dans
        # la liste du champ et nommées dans son aide (échappées : la liste se tape dans Paramètres).
        self.suggestions = list(suggestions)
        if self.suggestions:
            self.fields["label"].widget.attrs["list"] = SUGGESTIONS_ID
            # Un bouton par étape, sous le champ (relecture iOS R-139, D-539) : au téléphone, la
            # liste du champ ne se voit pas.
            self.fields["label"].help_text = (
                "Choisissez ci-dessous une étape habituelle pas encore créée, ou tapez un autre "
                "nom. " + TEAM_READS
            )

    def period(self) -> tuple[date, date] | None:
        """Les deux dates montrées, si elles font une période : ce que chacun a déjà pendant ces
        jours se lit sous son nom (R46-2, D-684)."""
        dates = []
        for name in ("start_date", "end_date"):
            try:
                dates.append(self.fields[name].to_python(self[name].value()))
            except ValidationError:
                return None
        return tuple(dates) if crew.readable(*dates) else None

    def team_groups(self) -> list[tuple[str, list[tuple]]]:
        """La liste de l'équipe, chaque case avec ce que la personne a déjà entre les deux dates :
        les employés, puis les sous-traitants avec leur entreprise (R39-2). Lectures en nombre
        fixe, quel que soit le nombre de personnes."""
        people = {person.pk: person for person in self.fields["team"].queryset}
        period = self.period()
        lines = crew.plans(people.values(), *period, besides=self.step) if period else {}
        groups: dict[str, list[tuple]] = {"": [], "Sous-traitants": []}
        for choice in self["team"]:
            person = people[int(str(choice.data["value"]))]
            shown = list(lines.get(person.pk, []))
            if person.is_subcontractor and period and person.access_ends_on < period[1]:
                shown.insert(0, f"Accès jusqu'au {person.access_ends_on:%d.%m.%Y}")
            group = groups["Sous-traitants" if person.is_subcontractor else ""]
            group.append((choice, shown))
        return [(title, rows) for title, rows in groups.items() if rows]

    @staticmethod
    def initial_for(step) -> dict:
        return {
            "label": step.label,
            "start_date": step.start_date,
            "end_date": step.end_date,
            "slot": step.slot,
            "start_time": step.start_time,
            "end_time": step.end_time,
            "team": [person.pk for person in step.team.all()],
        }

    def clean_label(self) -> str:
        label = " ".join(self.cleaned_data["label"].split())
        if not label:
            raise ValidationError("Indiquez le nom de l'étape.")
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


class ShiftForm(forms.Form):
    """« Décaler la suite » (R32-1, D-801) : l'étape à déplacer et son nouveau début ; les
    suivantes suivent. ``vu`` : l'aperçu que la page a montré, seul enregistré."""

    etape = forms.TypedChoiceField(
        label="Étape à déplacer",
        coerce=int,
        error_messages={
            "required": "Choisissez une étape de la liste.",
            "invalid_choice": "Choisissez une étape de la liste.",
        },
        help_text="Les étapes suivantes se décalent d'autant de jours de travail.",
    )
    debut = forms.DateField(
        label="Nouveau début",
        validators=[plausible],
        widget=DATE_INPUT,
        error_messages={"required": "Indiquez le nouveau début.", "invalid": "Date invalide."},
    )
    vu = forms.CharField(required=False)

    def __init__(self, *args, steps, **kwargs):
        """``steps`` : celles qui ne sont pas terminées, avec leur rang (``shift.waiting``)."""
        super().__init__(*args, **kwargs)
        self.steps = {step.pk: step for _, step in steps}
        # Son début actuel entre parenthèses, court : la liste fermée se lit entière au téléphone.
        self.fields["etape"].choices = [
            (step.pk, f"{rank}. {step.label} ({step.start_date:%d.%m})") for rank, step in steps
        ]

    def clean(self):
        cleaned = super().clean()
        step, start = self.steps.get(cleaned.get("etape")), cleaned.get("debut")
        if step and start and abs((start - step.start_date).days) > shift.MAX_SHIFT:
            self.add_error("debut", "Choisissez une date à moins d'un an du début actuel.")
        return cleaned


class NewStepForm(OnceForm, StepForm):
    """« Nouvelle étape » : envoyée deux fois, une seule étape (D-906)."""


class PlannedStepForm(forms.Form):
    """Une étape habituelle de « Nouveau chantier » (lot L5, rang 10, D-485, D-413) : une rangée,
    son nom et ses dates. Avec ses deux dates, elle est créée avec le chantier ; sans date, elle
    ne l'est pas, sans erreur, et reste proposée sur la fiche (le bureau crée souvent un chantier
    avant d'en connaître les dates) ; une seule date : erreur sous celle qui manque. Son moment
    (spec 024, T017) : une liste, « Toute la journée » d'abord choisi, et les deux heures, avec
    les règles du créneau d'un rendez-vous, contrôlés seulement quand l'étape a ses dates."""

    label = forms.CharField(label="Nom de l'étape", required=False, max_length=MAX_LABEL)
    start_date = forms.DateField(
        label="Début",
        validators=[plausible],
        required=False,
        widget=DATE_INPUT,
        error_messages={"invalid": "Date de début invalide."},
    )
    end_date = forms.DateField(
        label="Fin",
        validators=[plausible],
        required=False,
        widget=DATE_INPUT,
        error_messages={"invalid": "Date de fin invalide."},
    )
    slot = forms.ChoiceField(
        label="Moment",
        required=False,
        choices=AppointmentSlot.choices,
        initial=AppointmentSlot.JOURNEE.value,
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

    def __init__(self, *args, number=1, **kwargs):
        super().__init__(*args, **kwargs)
        self.number = number
        # Nom lu par les lecteurs d'écran : la ligne, en plus du mot affiché (WCAG 2.5.3).
        for name, text in (
            ("label", "Nom"),
            ("start_date", "Début"),
            ("end_date", "Fin"),
            ("slot", "Moment"),
            ("start_time", "Heure de début"),
            ("end_time", "Heure de fin"),
        ):
            self.fields[name].widget.attrs["aria-label"] = f"{text} de l'étape {number}"

    def _typed(self, name: str) -> bool:
        """Quelque chose est tapé dans ce champ de la rangée (même une date invalide)."""
        return bool(str(self.data.get(self.add_prefix(name), "")).strip())

    def full_clean(self):
        super().full_clean()
        if self.is_bound and not (self._typed("start_date") or self._typed("end_date")):
            # Sans date : l'étape n'est pas créée et rien n'est contrôlé, pas même son nom.
            self._errors = ErrorDict()
            self.cleaned_data = {"dated": False}

    def clean(self):
        cleaned = super().clean()
        cleaned["dated"] = True
        cleaned["label"] = " ".join((cleaned.get("label") or "").split())
        if not cleaned["label"]:
            self.add_error("label", "Indiquez le nom de l'étape, ou effacez ses dates.")
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if not start and "start_date" not in self.errors:
            self.add_error("start_date", "Indiquez la date de début, ou effacez la date de fin.")
        if not end and "end_date" not in self.errors:
            self.add_error("end_date", "Indiquez la date de fin, ou effacez la date de début.")
        if start and end and end < start:
            self.add_error("end_date", ORDER_FIRST)
        if self.add_prefix("slot") not in self.data:
            # Page ouverte avant la mise en ligne du moment (D-071) : toute la journée.
            cleaned.update(slot=AppointmentSlot.JOURNEE.value, start_time=None, end_time=None)
        elif not any(name in self.errors for name in MOMENT_FIELDS):
            moment = (cleaned.get("slot", ""), cleaned.get("start_time"), cleaned.get("end_time"))
            for name, message in slot_errors(*moment, noun="moment").items():
                self.add_error(name, message)
        return cleaned


class BasePlannedSteps(forms.BaseFormSet):
    """Lignes d'étapes de « Nouveau chantier » : les étapes habituelles, 10 au plus."""

    default_error_messages = {
        **forms.BaseFormSet.default_error_messages,
        "too_many_forms": "10 étapes au plus à la création : ajoutez les autres sur la fiche.",
    }

    def get_form_kwargs(self, index):
        return {**super().get_form_kwargs(index), "number": index + 1}

    def dated(self) -> list[dict]:
        """Étapes qui ont leurs dates, dans l'ordre de la page (la fiche les range ensuite par
        dates)."""
        return [form.cleaned_data for form in self.forms if form.cleaned_data.get("dated")]


PlannedSteps = forms.formset_factory(
    PlannedStepForm,
    formset=BasePlannedSteps,
    extra=0,
    max_num=10,
    absolute_max=10,
    validate_max=True,
)
PLANNED_PREFIX = "etapes"


def planned_steps(data=None, labels=()):
    """Lignes d'étapes : leurs noms sans dates pour la page, lues de l'envoi sinon. Un envoi sans
    ses lignes (page ouverte avant la mise en ligne, D-071) n'en a aucune ; la case « chosen »
    d'une page plus ancienne est ignorée : seules les dates comptent."""
    if data is None:
        initial = [{"label": label} for label in labels]
        return PlannedSteps(prefix=PLANNED_PREFIX, initial=initial)
    if f"{PLANNED_PREFIX}-TOTAL_FORMS" not in data:
        return PlannedSteps(prefix=PLANNED_PREFIX, initial=[])
    return PlannedSteps(data, prefix=PLANNED_PREFIX)


class UsualStepsForm(SeenMixin, forms.Form):
    """Étapes habituelles, une par ligne (lot L5, rang 10, D-485) ; le contrôle est celui du
    service (``usual.clean``)."""

    labels = forms.CharField(
        label="Étapes habituelles",
        required=False,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text=f"Une étape par ligne, dans l'ordre du chantier : 10 au plus. {TEAM_READS}",
    )


REFERENCE_NEEDED = "Écrivez la référence de la facture."


class InvoiceForm(SeenMixin, forms.Form):
    """Référence de facture bexio d'un chantier terminé (FR-061) ; vide : effacée."""

    invoice_reference = forms.CharField(
        label="Référence de la facture (bexio)", required=False, max_length=MAX_REFERENCE
    )

    @staticmethod
    def initial_for(worksite) -> dict:
        return {"invoice_reference": worksite.invoice_reference}

    def clean_invoice_reference(self) -> str:
        """Vide, elle efface la référence d'un chantier facturé ; sinon rien n'est à enregistrer,
        et c'est dit sous le champ (R38-3, D-677)."""
        reference = self.cleaned_data["invoice_reference"]
        if not reference and not self.initial.get("invoice_reference"):
            raise ValidationError(REFERENCE_NEEDED)
        return reference


class AnnounceForm(SeenMixin, forms.Form):
    """Fin annoncée d'une de ses étapes par un sous-traitant (lot F11, FR-025) : de aujourd'hui
    à 366 jours, remarque facultative de 200 caractères au plus."""

    optional_fields = ("remarque",)

    # Aides sous leur champ (R-52).
    fin = forms.DateField(
        label="Fin prévue de vos travaux", widget=DATE_INPUT, help_text="Dans l'année qui vient."
    )
    remarque = forms.CharField(
        label="Remarque",
        required=False,
        max_length=MAX_ANNOUNCE_NOTE,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="200 caractères au plus.",
    )

    def __init__(self, *args, step, **kwargs):
        super().__init__(*args, **kwargs)
        self.step = step
        if step.start_date > timezone.localdate():
            text = "À partir du {:%d.%m.%Y}, début de l'étape, et dans l'année qui vient."
            self.fields["fin"].help_text = text.format(step.start_date)

    def clean_fin(self):
        end = self.cleaned_data["fin"]
        services.check_announced_end(self.step, end, timezone.localdate())
        return end


class StepChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return obj.label


PHOTO_NEEDED = "Choisissez au moins une photo."
OBSERVATION_NEEDED = "Écrivez l'observation."
WORK_NEEDED = "Décrivez le travail."


class PhotosMixin:
    """Photos de l'appareil photo (une à la fois) ou de la galerie (plusieurs), comme celles
    d'une intervention (D-038) : contrôlées ici d'après leur contenu et leur en-tête, jamais
    décodées avant l'enregistrement (``files.add_photos``, D-065).

    La page montre les photos choisies avant l'envoi et les garde quand le serveur le refuse
    (core/photo_pick.js, D-682) : chaque refus est sous son champ, et ``refused_photos`` dit
    lesquelles (leur rang dans l'envoi, l'appareil photo avant la galerie)."""

    photo_needed = ""  # le message quand l'envoi doit avoir au moins une photo
    refused_photos: tuple[int, ...] = ()

    def _clean_photos(self, cleaned) -> None:
        uploads = [("camera", cleaned["camera"])] if cleaned.get("camera") else []
        uploads += [("gallery", uploaded) for uploaded in cleaned.get("gallery") or []]
        cleaned["uploads"] = [uploaded for _, uploaded in uploads]
        if not uploads:
            if self.photo_needed and not {"camera", "gallery"} & self.errors.keys():
                self.add_error("gallery", self.photo_needed)
            return
        if len(uploads) > MAX_FILES:
            self.add_error("gallery", TOO_MANY)
            return
        for rank, (name, uploaded) in enumerate(uploads, 1):
            try:
                photo_chain.check(uploaded)
            except ValidationError as error:
                self.refused_photos += (rank,)
                self.add_error(name, error)

    def refuse(self, error: ValidationError) -> None:
        """Refus dit à l'enregistrement : sous les photos quand l'une d'elles est en cause
        (``files.RefusedPhoto``), sinon en tête du formulaire."""
        rank = getattr(error, "rank", None)
        if rank is None:
            self.add_error(None, error)
            return
        self.refused_photos = (rank,)
        self.add_error("gallery", error)


# ``hx-preserve`` : quand la page revient avec un refus, HTMX y garde le champ et ses fichiers.
_PHOTOS = {**PHOTO_ATTRS, "hx-preserve": "true"}


def _camera(label):
    return forms.FileField(
        label=label,
        required=False,
        widget=forms.FileInput(attrs={**_PHOTOS, "capture": "environment"}),
    )


def _gallery(label):
    return MultipleFileField(
        label=label, required=False, widget=MultipleFileInput(attrs=dict(_PHOTOS))
    )


def steps_for(worksite, user=None):
    """Étapes proposées pour une photo ou une observation : toutes, ou pour un sous-traitant
    celles dont il est dans l'équipe (lot F11, FR-023) ; une autre est refusée à l'envoi."""
    steps = worksite.steps.active().in_order()
    if user is not None and user.is_subcontractor:
        steps = steps.filter(team=user)
    return steps


def current_step(worksite, user):
    """Étape où cette personne travaille : commencée, pas terminée, elle dans son équipe ; s'il y
    en a plusieurs, la dernière commencée ; sinon sa prochaine étape à faire, pour un document
    comme pour un travail supplémentaire (recette R33-13, D-833). Le bureau, d'aucune équipe :
    celle du chantier."""
    started = worksite.steps.active().filter(
        done_at__isnull=True, start_date__lte=timezone.localdate()
    )
    started = started.order_by("-start_date", "-end_date", "-pk")
    mine = started.filter(team=user).first()
    if mine or user.allows("office"):
        return mine or started.first()
    return steps_of(worksite, user).filter(done_at__isnull=True).first()


def steps_of(worksite, user):
    """Les étapes de son équipe, dans l'ordre du chantier."""
    return worksite.steps.active().in_order().filter(team=user)


def _step_field():
    return StepChoiceField(
        label="Étape", required=False, queryset=None, empty_label="Le chantier (sans étape)"
    )


class PhotoForm(PhotosMixin, OnceForm):
    """Photos d'un chantier ou d'une étape au choix (FR-014) : plusieurs à la fois."""

    photo_needed = PHOTO_NEEDED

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


class ObservationForm(PhotosMixin, OnceForm):
    """Observation écrite ou dictée, avec des photos facultatives (FR-015) ; jamais notifiée."""

    step = _step_field()
    text = forms.CharField(
        label="Votre observation",  # « Observation » partout (R-49)
        max_length=MAX_OBSERVATION,
        # ``data-needed`` : ce que la page dit déjà avant l'envoi (core/photo_pick.js).
        widget=forms.Textarea(attrs={"rows": 5, "data-needed": OBSERVATION_NEEDED}),
        error_messages={"required": OBSERVATION_NEEDED},
        help_text="Le micro du clavier permet de la dicter.",
    )
    camera = _camera("Prendre une photo")
    gallery = _gallery("Choisir des photos")

    def __init__(self, *args, worksite, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = steps_for(worksite, user)

    def clean_text(self) -> str:
        text = self.cleaned_data["text"].strip()
        if not text:
            raise ValidationError(OBSERVATION_NEEDED)
        return text

    def clean(self):
        cleaned = super().clean()
        self._clean_photos(cleaned)
        return cleaned


class ExtraWorkForm(PhotosMixin, OnceForm):
    """Travail supplémentaire écrit ou dicté (spec 020, FR-001), comme une observation : étape
    et photos facultatives. Jamais d'état ni de montant : le bureau le classe à part."""

    step = _step_field()
    text = forms.CharField(
        label="Description du travail",
        max_length=MAX_OBSERVATION,
        widget=forms.Textarea(attrs={"rows": 5, "data-needed": WORK_NEEDED}),
        error_messages={"required": WORK_NEEDED},
        help_text="Le micro du clavier permet de la dicter.",
    )
    camera = _camera("Prendre une photo")
    gallery = _gallery("Choisir des photos")

    def __init__(self, *args, worksite, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = worksite.steps.active().in_order()

    def clean_text(self) -> str:
        text = self.cleaned_data["text"].strip()
        if not text:
            raise ValidationError(WORK_NEEDED)
        return text

    def clean(self):
        cleaned = super().clean()
        self._clean_photos(cleaned)
        return cleaned


class ExtraStateForm(SeenMixin, forms.Form):
    """L'état d'un travail tel que le bureau l'a lu sur la fiche (D-671), « Compris dans la
    facture » compris (``extras.reading``) : classé entre-temps par quelqu'un d'autre, le travail
    n'est ni reclassé ni retiré sans le dire. Le geste demandé est contrôlé par la vue."""

    state = forms.CharField(required=False)


class LabourCostForm(SeenMixin, forms.Form):
    """Coût horaire moyen (spec 020, FR-017, D-334) : de CHF 0.01 à CHF 999.99 de l'heure, le
    même pour toute l'équipe ; réglé par la Direction. ``confirmed`` : le montant lu sur la question
    d'un changement (R37-3)."""

    not_seen = ("confirmed",)

    confirmed = forms.CharField(required=False, widget=forms.HiddenInput)
    hourly_rate = AmountField(
        label="Coût horaire moyen (CHF de l'heure)",
        max_value=Decimal("999.99"),
        help_text="Salaire et charges d'une heure de travail, en moyenne. Par exemple 65.00.",
        error_messages={"max_value": "Le coût horaire ne dépasse pas CHF 999.99 de l'heure."},
    )


FIRST_DEPOSIT_DAY = date(2000, 1, 1)


class DepositForm(SeenMixin, forms.Form):
    """Acompte d'un chantier (spec 020, FR-012, D-332) : montant en saisie suisse, date
    (aujourd'hui proposé, ni après aujourd'hui ni avant 2000), référence bexio facultative.

    La page montre ce qui est « Déjà versé » (``paid``, jamais envoyé) : un acompte noté ou retiré
    entre-temps se lit avant d'en ajouter un, pour ne pas le compter deux fois (D-671)."""

    optional_fields = ("reference",)
    not_seen = ("day",)  # le jour proposé change à minuit, sans que personne ne corrige rien

    paid = forms.CharField(label="Déjà versé", required=False, widget=forms.HiddenInput)

    amount = AmountField(label="Montant (CHF)")
    day = forms.DateField(
        label="Date",
        widget=DATE_INPUT,
        error_messages={"required": "Indiquez la date de l'acompte.", "invalid": "Date invalide."},
    )
    # Espaces de bord retirés par le champ lui-même (data-model.md).
    reference = forms.CharField(
        label="Référence bexio",
        required=False,
        max_length=MAX_REFERENCE,
        help_text="Par exemple le numéro de la facture d'acompte dans bexio.",
    )

    def __init__(self, *args, today: date, paid: Decimal = Decimal(0), **kwargs):
        kwargs.setdefault("initial", {"day": today, "paid": paid})
        super().__init__(*args, **kwargs)
        self.today = today

    def clean_day(self) -> date:
        day = self.cleaned_data["day"]
        if day > self.today:
            raise ValidationError("La date d'un acompte ne peut pas être après aujourd'hui.")
        if day < FIRST_DEPOSIT_DAY:
            raise ValidationError("La date d'un acompte ne peut pas être avant le 01.01.2000.")
        return day


# Qui voit un plan ou un document : les deux ronds de « Documents » (C-G11), mêmes valeurs, pour
# que field.js décoche « Montré à l'équipe » dès que « Contient des prix » est coché.
OFFICE_ONLY = "bureau"
TEAM = "equipe"
VISIBILITY = [(OFFICE_ONLY, "Bureau seulement"), (TEAM, "Montré à l'équipe")]
# Envoi de l'équipe d'une étape (D-488) ; le bureau ajoute les fichiers de la rubrique
# « Documents » (``office_files``, D-694). Sous la tuile : les formats en une ligne ; le nombre de
# fichiers et les autres limites sont dits par le message de refus (D-409).
TEAM_TYPES = "application/pdf,image/jpeg,image/png,image/webp"
TEAM_HINT = "PDF ou image, 20 Mo au plus."


class DocumentForm(SeenMixin, forms.Form):
    """Plan ou document du bureau (FR-040) : mêmes champs, mêmes mots et même ordre que
    « Ajouter un document » de la rubrique (C-G11) ; jamais « avec prix » et montré."""

    optional_fields = ("label",)

    is_plan = forms.BooleanField(label="C'est un plan", required=False)
    label = forms.CharField(
        label="Titre",  # une seule règle, « Titre » (R-65)
        required=False,
        max_length=MAX_LABEL,
        help_text="Sinon, le nom du fichier sert de titre.",
    )
    has_prices = forms.BooleanField(
        label="Contient des prix",
        required=False,
        help_text="Un document qui contient des prix reste au bureau.",
        widget=forms.CheckboxInput(attrs={"data-office-only": "visibility"}),
    )
    # « Montré à l'équipe », comme dans « Documents » (lot L5, C-G2).
    visibility = forms.ChoiceField(
        label="Visibilité",
        choices=VISIBILITY,
        initial=OFFICE_ONLY,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Montré à l'équipe : l'équipe du chantier le voit au téléphone.",
    )

    def __init__(self, *args, document=None, **kwargs):
        """``document`` : celui qu'on corrige ; la page n'offre que ce que son fichier permet,
        comme la rubrique (D-489, D-694)."""
        super().__init__(*args, **kwargs)
        if document is not None and (document.is_video or document.is_spreadsheet):
            del self.fields["is_plan"]
        if document is not None and document.is_spreadsheet:
            self.fields["visibility"].choices = VISIBILITY[:1]
            self.fields["visibility"].help_text = "Un tableur n'est jamais montré à l'équipe."

    @staticmethod
    def initial_for(document) -> dict:
        return {
            "is_plan": document.kind == DocumentKind.PLAN,
            "label": document.label,
            "has_prices": document.has_prices,
            "visibility": TEAM if document.team_visible else OFFICE_ONLY,
        }

    def clean_label(self) -> str:
        return " ".join(self.cleaned_data.get("label", "").split())

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("has_prices") and cleaned.get("visibility") == TEAM:
            self.add_error("has_prices", PRICES_HIDDEN)
        return cleaned

    def values(self) -> dict:
        """Les champs du document, dans les mots du modèle (service ``files``)."""
        data = self.cleaned_data
        return {
            "kind": DocumentKind.PLAN if data.get("is_plan") else DocumentKind.DOCUMENT,
            "label": data["label"],
            "has_prices": data["has_prices"],
            "team_visible": data["visibility"] == TEAM,
        }


class DocumentAddForm(DocumentForm):
    # La tuile dit « Choisir des fichiers », comme « Ajouter un document » de la rubrique (C-G11,
    # D-409).
    uploads = MultipleFileField(
        label="Choisir des fichiers",
        help_text=office_files.HINT,
        error_messages={"required": "Choisissez au moins un fichier."},
        widget=MultipleFileInput(
            attrs={
                "accept": office_files.ACCEPT,
                **video.size_attrs(office_files.DOCUMENT_MAX_SIZE),
            }
        ),
    )

    field_order = ["uploads", "is_plan", "label", "has_prices", "visibility"]

    def clean_uploads(self):
        uploads = self.cleaned_data.get("uploads") or []
        if not uploads:
            raise ValidationError("Choisissez au moins un fichier.")
        if len(uploads) > MAX_FILES:
            raise ValidationError(f"Envoyez {MAX_FILES} fichiers au plus à la fois.")
        return uploads

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("label") and len(cleaned.get("uploads") or []) > 1:
            self.add_error("label", LABEL_FOR_ONE)
        return cleaned


def team_steps(worksite, user):
    """Étapes non retirées de ce chantier dont la personne est dans l'équipe (rang 17)."""
    return worksite.steps.active().in_order().filter(team=user)


class TeamDocumentForm(OnceForm):
    """Document envoyé par l'équipe d'une étape (lot L5, rang 17, D-488, TM-102) : une de ses
    étapes, le fichier, un libellé facultatif. Ni classement, ni prix, ni visibilité : le
    serveur range « Documents », sans prix, montré à l'équipe (``files.add_team_document``)."""

    optional_fields = ("label",)

    step = StepChoiceField(
        label="Étape",
        queryset=None,
        empty_label=None,
        error_messages={
            "required": "Choisissez l'étape.",
            "invalid_choice": "Choisissez une de vos étapes.",
        },
    )
    file = forms.FileField(
        label="Choisir un fichier",
        help_text=TEAM_HINT,
        error_messages={"required": "Choisissez le fichier."},
        widget=forms.FileInput(
            attrs={"accept": TEAM_TYPES, "data-reduce": "", **size_attrs(MAX_ATTACHMENT_SIZE)}
        ),
    )
    label = forms.CharField(
        label="Titre",  # une seule règle, « Titre » (R-65)
        required=False,
        max_length=MAX_LABEL,
        help_text="Sinon, le nom du fichier sert de titre.",
    )

    def __init__(self, *args, worksite, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["step"].queryset = team_steps(worksite, user)

    def clean_file(self):
        """PDF ou image, 20 Mo au plus, type reconnu sur le contenu ; refait par le service : un
        refus s'écrit sous le champ."""
        uploaded = self.cleaned_data["file"]
        attachment_chain.check(uploaded)
        return uploaded

    def clean_label(self) -> str:
        return " ".join(self.cleaned_data.get("label", "").split())


def team_names(users) -> str:
    """« Lou Lavabo, Tom Terrain » : une équipe dans l'ordre des noms (D-824)."""
    return ", ".join(person_name(person) for person in sorted(users, key=name_order))


# Ce que lit la recherche d'un chantier (R36-1, R38-11, D-678) : un morceau de ces textes, ou le
# début du numéro de rue ou du NPA. Le client, le devis et la facture : au bureau seulement (D-221).
_SEARCHED = ("name", "number", "building__street", "building__city")
_SEARCHED_BY_THE_OFFICE = ("requester__name", "quote_reference", "invoice_reference")
_SEARCHED_FROM_THE_START = ("building__number", "building__postal_code")
_TYPED = re.compile(r"[^\s,;()\"'’«»]+")


def search_filter(text: str, *, office: bool) -> Q:
    """Recherche de la liste (FR-001), mot à mot, dans n'importe quel ordre : nom, numéro, rue et
    son numéro, NPA, localité ; pour le bureau, aussi le client, le numéro du devis et la
    référence de facture. Le terrain ne les lit pas : il ne trouve rien par eux (D-221). Accents
    et majuscules ignorés (lot F8, R7) : la règle du groupe « Chantiers » de la recherche globale,
    qui mène à cette liste, et des chantiers de « Tableaux »."""
    typed = _TYPED.findall(text)
    if not typed:
        return Q(pk__in=[])
    read = full_text(*_SEARCHED, *(_SEARCHED_BY_THE_OFFICE if office else ()))
    numbers = full_text(*_SEARCHED_FROM_THE_START)
    query = Q()
    for word in typed:
        query &= containing(read, word) | matching(numbers, words(word))
    return query
