"""Saisie et correction d'une demande sur un seul écran (FR-021, FR-024, CA-1).

Chaque élément du répertoire est soit choisi dans les propositions (identifiant), soit saisi :
il est alors repris s'il est déjà connu, ou créé à l'enregistrement (D-023 à D-025).
"""

from dataclasses import dataclass

from django import forms
from django.core.exceptions import ValidationError

from apps.core.uploads import size_attrs
from apps.directory import addresses, normalize, pickers
from apps.directory import services as directory
from apps.directory.forms import PhoneField, clean_postal_code
from apps.directory.models import Building, Location, LocationKind, Person, Requester, RequesterKind

from . import attachments
from .models import MAX_ATTACHMENT_SIZE, MAX_SUBJECT, AttachmentKind, ContactRole, Priority
from .text import squeeze

KIND_CHOICES = [("", "Choisir…"), *RequesterKind.choices]
GONE = "{} n'est plus dans le répertoire : recherchez-le à nouveau."
REQUESTER_DETAILS = ("name", "kind", "phone", "email")
BUILDING_FIELDS = ("street", "number", "postal_code", "city")


class DirectoryChoices:
    """Demandeur et immeuble du répertoire, choisis (identifiant) ou saisis (repris ou créés).

    Partagé par la saisie d'une demande et la fiche d'un chantier (lot F5, ``worksites``) :
    mêmes champs envoyés (``apps/directory/pickers.py``), mêmes contrôles, mêmes sélecteurs.
    """

    # Messages du demandeur principal ; la fiche d'un chantier parle de « client ».
    REQUESTER_MISSING = "Indiquez le demandeur."
    REQUESTER_KIND_MISSING = "Choisissez le type de demandeur."

    def _typed(self, name: str) -> bool:
        return bool(str(self.data.get(name, "")).strip())

    def _existing(self, queryset, name: str, what: str):
        pk = self.cleaned_data.get(name)
        if not pk:
            return None
        found = queryset.filter(pk=pk).first()
        if found is None:
            self.add_error(name, GONE.format(what))
        return found

    def _clean_requester(self, prefix: str, *, required: bool) -> None:
        data = self.cleaned_data
        data[prefix] = self._existing(Requester.objects, f"{prefix}_id", "Ce demandeur")
        if data[prefix] or self._typed(f"{prefix}_id"):
            return
        name = data.get(f"{prefix}_name", "")
        if not normalize.text(name):
            data[f"{prefix}_name"] = ""
            if required:
                self.add_error(f"{prefix}_name", self.REQUESTER_MISSING)
                # Tout ce qui manque est dit du premier coup, le type aussi (R25-13, R31-3, D-664).
                if not data.get(f"{prefix}_kind"):
                    self.add_error(f"{prefix}_kind", self.REQUESTER_KIND_MISSING)
            return
        kind = data.get(f"{prefix}_kind")
        if not kind:
            self.add_error(
                f"{prefix}_kind",
                self.REQUESTER_KIND_MISSING
                if prefix == "requester"
                else "Choisissez le type du destinataire de la facture.",
            )
        elif directory.namesakes(kind, name) > 1:
            self.add_error(f"{prefix}_name", directory.NAMESAKES)

    def _clean_new_building(self) -> None:
        data = self.cleaned_data
        for name, message in (
            ("street", "Indiquez la rue."),
            ("postal_code", "Indiquez le NPA."),
            ("city", "Indiquez la localité."),
        ):
            if not normalize.text(data.get(name)):
                self.add_error(name, message)
        if data.get("postal_code"):
            try:
                data["postal_code"] = clean_postal_code(data["postal_code"])
            except ValidationError as error:
                self.add_error("postal_code", error)

    def _submitted(self, name: str) -> str:
        if self.is_bound:
            value = self.data.get(name, "")
        else:
            value = self.initial.get(name, self.fields[name].initial)
        return "" if value is None else str(value)

    def _chosen(self, queryset, name: str):
        pk = pickers.parse_id(self._submitted(name))
        return queryset.filter(pk=pk).first() if pk else None

    def _picker_errors(self, **names) -> dict:
        if not self.is_bound:
            return {}
        return {short: self.errors.get(name, []) for short, name in names.items()}

    def _requester_picker(self, prefix: str):
        return pickers.requester_picker(
            prefix,
            selected=self._chosen(Requester.objects, f"{prefix}_id"),
            values={name: self._submitted(f"{prefix}_{name}") for name in REQUESTER_DETAILS},
            errors=self._picker_errors(
                id=f"{prefix}_id", **{name: f"{prefix}_{name}" for name in REQUESTER_DETAILS}
            ),
        )

    def _building_picker(self, building):
        return pickers.building_picker(
            selected=building,
            values={name: self._submitted(name) for name in BUILDING_FIELDS},
            errors=self._picker_errors(
                id="building_id", **{name: name for name in BUILDING_FIELDS}
            ),
        )


def _role_field(label: str) -> forms.ChoiceField:
    return forms.ChoiceField(
        label=label,
        required=False,
        choices=ContactRole.choices,
        # Trois mots courts, à la suite même au téléphone (spéc. 023, D-468).
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
    )


@dataclass(frozen=True)
class WrittenContact:
    """Un contact sur place après le premier, tel que le formulaire l'a reçu (D-872)."""

    person: Person | None
    name: str
    phone: str
    role: str


def _more_contact_fields() -> dict:
    fields: dict = {}
    for number, prefix in enumerate(pickers.MORE_CONTACTS, start=2):
        fields |= {
            f"{prefix}_id": forms.IntegerField(required=False, min_value=1),
            f"{prefix}_name": forms.CharField(required=False, max_length=200),
            f"{prefix}_phone": PhoneField(required=False, max_length=50),
            f"{prefix}_role": _role_field(f"Rôle du contact {number}"),
            f"{prefix}_remove": forms.BooleanField(required=False),
        }
    return fields


# Les contacts suivants (D-872) : mêmes champs que le premier, sous leur propre préfixe.
MoreContacts = type("MoreContacts", (forms.Form,), _more_contact_fields())
SAME_CONTACT = (
    "Cette personne est déjà dans les contacts sur place. Si c'est quelqu'un d'autre du même nom, "
    "ajoutez son prénom."
)


class RequestForm(DirectoryChoices, MoreContacts):
    optional_fields = ("subject", "work_order_ref")
    requester_id = forms.IntegerField(required=False, min_value=1)
    requester_name = forms.CharField(required=False, max_length=200)
    requester_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    requester_phone = PhoneField(required=False, max_length=50)
    requester_email = forms.EmailField(required=False)
    building_id = forms.IntegerField(required=False, min_value=1)
    street = forms.CharField(required=False, max_length=200)
    number = forms.CharField(required=False, max_length=20)
    postal_code = forms.CharField(required=False, max_length=10)
    city = forms.CharField(required=False, max_length=100)
    location_id = forms.IntegerField(required=False, min_value=1)
    location_kind = forms.ChoiceField(required=False, choices=LocationKind.choices)
    floor = forms.CharField(required=False, max_length=50)
    designation = forms.CharField(required=False, max_length=100)
    # « C'est le demandeur » (R05-5, R05-6, D-735) : le contact est la personne de « Demandeur ».
    contact_is_requester = forms.BooleanField(required=False)
    contact_id = forms.IntegerField(required=False, min_value=1)
    contact_name = forms.CharField(required=False, max_length=200)
    contact_phone = PhoneField(required=False, max_length=50)
    contact_role = _role_field("Rôle du contact")
    # Concierge de l'immeuble (spéc. 023, FR-025, D-616) : même sélecteur que le contact.
    concierge_id = forms.IntegerField(required=False, min_value=1)
    concierge_name = forms.CharField(required=False, max_length=200)
    concierge_phone = PhoneField(required=False, max_length=50)
    # Objet facultatif (F1, D-190, FR-001) : le titre de l'intervention partout.
    subject = forms.CharField(
        label="Objet",
        required=False,
        strip=False,
        widget=forms.TextInput(attrs={"maxlength": MAX_SUBJECT}),
        # Une ligne dans la colonne de droite (SC-008, D-792).
        help_text="Un titre, comme « Fuite sous l'évier ». Vide : le début de la description.",
    )
    description = forms.CharField(
        label="Description de la demande",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 4}),
        error_messages={"required": "Décrivez la demande."},
    )
    priority = forms.ChoiceField(
        label="Priorité",
        choices=Priority.choices,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
    )
    work_order_ref = forms.CharField(
        label="Référence du bon",
        required=False,
        max_length=100,
        help_text="Elle peut être complétée plus tard.",
    )

    invoice_id = forms.IntegerField(required=False, min_value=1)
    invoice_name = forms.CharField(required=False, max_length=200)
    invoice_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    invoice_phone = PhoneField(required=False, max_length=50)
    invoice_email = forms.EmailField(required=False)

    def clean_subject(self) -> str:
        """Espaces réduits, vide s'il n'y a que des espaces ; 80 caractères au plus (FR-001)."""
        subject = squeeze(self.cleaned_data.get("subject"))
        if len(subject) > MAX_SUBJECT:
            raise ValidationError(f"L'objet fait {MAX_SUBJECT} caractères au plus.")
        return subject

    INITIAL = {
        "location_kind": LocationKind.LOGEMENT,
        "contact_role": ContactRole.OCCUPANT,
        # Un contact de plus n'habite pas là d'office : le bureau le dit (D-872).
        **{f"{prefix}_role": ContactRole.AUTRE for prefix in pickers.MORE_CONTACTS},
        "priority": Priority.NORMAL,
    }

    def clean(self):
        cleaned = super().clean()
        self._clean_requester("requester", required=True)
        self._clean_place()
        self._clean_contact()
        self._clean_more_contacts()
        self._clean_concierge()
        self._clean_requester("invoice", required=False)
        return cleaned

    # Contrôles -----------------------------------------------------------------------------

    def _clean_place(self) -> None:
        data = self.cleaned_data
        building = self._existing(Building.objects, "building_id", "Cet immeuble")
        location = self._existing(
            Location.objects.select_related("building"), "location_id", "Ce lieu"
        )
        if location and building and location.building_id != building.pk:
            self.add_error("location_id", "Ce lieu n'appartient pas à l'immeuble choisi.")
        if location and not building and not self._typed("building_id"):
            building = location.building
        data["building"], data["location"] = building, location
        if not building and not self._typed("building_id"):
            self._clean_new_building()
        if not location and not self._typed("location_id"):
            self._clean_new_location()

    def _clean_new_location(self) -> None:
        """Étage et logement sont facultatifs : une maison n'en a pas, un bon ne les dit pas
        toujours ; vides, le lieu est l'adresse seule (constat R05-2, D-737)."""
        data = self.cleaned_data
        kind = data.get("location_kind") or LocationKind.LOGEMENT
        data["location_kind"] = kind
        if kind == LocationKind.PARTIE_COMMUNE and not normalize.designation_key(
            data.get("designation")
        ):
            self.add_error("designation", "Indiquez l'emplacement de la partie commune.")

    def _clean_contact(self) -> None:
        data = self.cleaned_data
        if data.get("contact_is_requester"):
            # La case cache le contact choisi ou écrit : il ne compte plus, ses erreurs non plus.
            # Une personne choisie ne sert qu'à reconnaître le demandeur (``requester_on_site``).
            for name in ("contact_id", "contact_name", "contact_phone"):
                self.errors.pop(name, None)
            data["contact"] = Person.objects.filter(pk=data.get("contact_id")).first()
            data["contact_name"] = data["contact_phone"] = ""
            return
        data["contact"] = self._existing(Person.objects, "contact_id", "Ce contact")
        if not normalize.text(data.get("contact_name")):
            data["contact_name"] = ""

    def _first_contact(self) -> tuple[Person | None, str]:
        """La personne choisie pour le premier contact, et le nom écrit ou celui du demandeur."""
        data = self.cleaned_data
        if not data.get("contact_is_requester"):
            return data["contact"], data["contact_name"]
        requester, person = data.get("requester"), data["contact"]
        name = requester.name if requester else data.get("requester_name", "")
        # La fiche déjà choisie, au même nom : ``requester_on_site`` la reprendra.
        same = person is not None and person.name_key == normalize.name_key(name)
        return (person if same else None), name

    def _clean_more_contacts(self) -> None:
        data = self.cleaned_data
        found, before = [], [self._first_contact()]
        for prefix in pickers.MORE_CONTACTS:
            if data.get(f"{prefix}_remove"):
                # Retiré : ce que la case cache ne compte plus, ses erreurs non plus.
                for name in ("id", "name", "phone", "role"):
                    self.errors.pop(f"{prefix}_{name}", None)
                continue
            person = self._existing(Person.objects, f"{prefix}_id", "Ce contact")
            name = data.get(f"{prefix}_name", "")
            if not normalize.text(name):
                name = ""
            phone = data.get(f"{prefix}_phone", "")
            if person is None and not name:
                if phone:
                    self.add_error(f"{prefix}_name", "Indiquez le nom de ce contact.")
                continue
            if any(self._same_contact((person, name), other) for other in before):
                self.add_error(f"{prefix}_id" if person else f"{prefix}_name", SAME_CONTACT)
            before.append((person, name))
            role = data.get(f"{prefix}_role") or ContactRole.AUTRE
            found.append(WrittenContact(person, name, phone, role))
        data["more_contacts"] = found

    @staticmethod
    def _same_contact(one, other) -> bool:
        """Deux personnes choisies : la même fiche. Un nom écrit : le même nom, car le répertoire
        reprendrait la même fiche (D-023) et perdrait l'autre numéro."""
        (person, name), (former, former_name) = one, other
        if person and former:
            return person.pk == former.pk
        key = normalize.name_key(person.name if person else name)
        return bool(key) and key == normalize.name_key(former.name if former else former_name)

    def _clean_concierge(self) -> None:
        data = self.cleaned_data
        data["concierge"] = self._existing(Person.objects, "concierge_id", "Ce concierge")
        if not normalize.text(data.get("concierge_name")):
            data["concierge_name"] = ""

    # Sélecteurs ----------------------------------------------------------------------------

    def _contact_picker(self, prefix: str):
        return pickers.person_picker(
            prefix,
            selected=self._chosen(Person.objects, f"{prefix}_id"),
            values={name: self._submitted(f"{prefix}_{name}") for name in ("name", "phone")},
            errors=self._picker_errors(
                **{name: f"{prefix}_{name}" for name in ("id", "name", "phone")}
            ),
        )

    def _more_pickers(self) -> list[dict]:
        """Les contacts suivants, l'un dans l'autre : ouverts jusqu'au dernier rempli, le prochain
        derrière « Ajouter un contact » (D-872)."""
        rows = [
            {
                "number": number,
                "picker": self._contact_picker(prefix),
                "role": self[f"{prefix}_role"],
                "remove": self[f"{prefix}_remove"],
            }
            for number, prefix in enumerate(pickers.MORE_CONTACTS, start=2)
        ]
        is_open = False
        for row in reversed(rows):
            is_open = is_open or row["picker"].filled
            row["open"] = is_open
        return rows

    def pickers(self) -> dict:
        """État des sélecteurs pour l'affichage : choisis, saisis, avec leurs erreurs."""
        building = self._chosen(
            Building.objects.select_related("managing_agency", "concierge"), "building_id"
        )
        location = self._chosen(Location.objects.select_related("building"), "location_id")
        if location and building and location.building_id != building.pk:
            location = None
        requester = self._requester_picker("requester")
        contact = self._contact_picker("contact")
        return {
            "requester": requester,
            # La régie de l'immeuble, proposée tant que « Demandeur » est vide (R09-7, D-740).
            "agency": pickers.building_agency(building, requester=requester.who),
            "invoice": self._requester_picker("invoice"),
            "building": self._building_picker(building),
            # L'adresse du client, proposée tant qu'aucun immeuble n'est choisi (R56-1, D-731).
            "own_address": addresses.own_address(
                requester.selected if building is None else None, place=self._typed_place()
            ),
            "location": pickers.location_picker(
                written=True,
                building=building,
                selected=location,
                values={
                    "kind": self._submitted("location_kind"),
                    "floor": self._submitted("floor"),
                    "designation": self._submitted("designation"),
                },
                errors=self._picker_errors(
                    id="location_id", kind="location_kind", floor="floor", designation="designation"
                ),
            ),
            "same": pickers.SamePerson(self._same_person(requester, contact), requester.who),
            "contact": contact,
            "more_contacts": self._more_pickers(),
            "concierge": pickers.person_picker(
                "concierge",
                selected=self._concierge(building),
                values={
                    "name": self._submitted("concierge_name"),
                    "phone": self._submitted("concierge_phone"),
                },
                errors=self._picker_errors(
                    id="concierge_id", name="concierge_name", phone="concierge_phone"
                ),
            ),
        }

    def _same_person(self, requester, contact) -> bool:
        """« C'est le demandeur » : cochée d'avance pour un particulier, sauf si un contact est déjà
        écrit (un bon) ; ensuite, telle que la personne l'a laissée (D-735)."""
        ticked = self["contact_is_requester"].value()
        if ticked is None:
            return requester.who_kind == RequesterKind.PARTICULIER and not contact.filled
        return bool(ticked)

    def _typed_place(self) -> str:
        """Clé de l'adresse écrite dans les champs, pour ne pas proposer la même."""
        return normalize.building_key(*(self._submitted(name) for name in BUILDING_FIELDS))

    def _concierge(self, building):
        """Concierge choisi ; à l'ouverture, celui de l'immeuble, sauf si un bon en nomme un
        (FR-025, SC-009 : noté une fois, montré ensuite sans nouvelle saisie)."""
        chosen = self._chosen(Person.objects, "concierge_id")
        if chosen or self.is_bound or self._submitted("concierge_name") or building is None:
            return chosen
        return building.concierge


class RequestUpdateForm(RequestForm):
    """Correction : la version vue à l'ouverture de l'écran est vérifiée (FR-047)."""

    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    @staticmethod
    def initial_for(intervention) -> dict:
        contacts = intervention.contacts
        first = contacts[0] if contacts else None
        initial = dict(RequestForm.INITIAL)
        for prefix, contact in zip(pickers.MORE_CONTACTS, contacts[1:], strict=False):
            initial |= {f"{prefix}_id": contact.person.pk, f"{prefix}_role": contact.role}
        return initial | {
            "requester_id": intervention.requester_id,
            "invoice_id": intervention.invoice_recipient_id,
            "building_id": intervention.location.building_id,
            "location_id": intervention.location_id,
            "location_kind": intervention.location.kind,
            # Jamais cochée d'avance ici : corriger autre chose n'ajoute pas un contact (D-735).
            "contact_is_requester": directory.is_requester(
                first.person if first else None, intervention.requester
            ),
            "contact_id": first.person.pk if first else None,
            "contact_role": (first.role if first else "") or ContactRole.OCCUPANT,
            "subject": intervention.subject,
            "description": intervention.description,
            "priority": intervention.priority,
            "work_order_ref": intervention.work_order_ref,
            "version": intervention.version,
        }


# Pièces jointes ----------------------------------------------------------------------------

ACCEPTED_FILES = "application/pdf,image/jpeg,image/png,image/webp,.pdf,.jpg,.jpeg,.jfif,.png,.webp"
# Un fichier trop lourd est refusé dès le choix (D-845). La photo d'un bon est allégée avant
# l'envoi, comme sur le terrain ; pas les autres documents, où un plan doit rester net.
FILE_ATTRS = {"accept": ACCEPTED_FILES, **size_attrs(MAX_ATTACHMENT_SIZE)}
FILES_HINT = "PDF ou image JPEG, PNG ou WebP ; 20 Mo au plus par fichier."


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Plusieurs fichiers dans un seul champ ; liste vide si aucun."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs=dict(FILE_ATTRS)))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        items = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleFileField, self).clean(item, initial) for item in items if item]


# Qui voit les autres documents (D-643) : les deux ronds de « Documents » d'un chantier, mêmes
# valeurs, pour que core/field.js grise « Montré au technicien » quand « Contient des prix » est
# coché ; le serveur refait le contrôle.
OFFICE_ONLY = "bureau"
SHOWN = "equipe"
VISIBILITY = [(OFFICE_ONLY, "Bureau seulement"), (SHOWN, "Montré au technicien")]
PRICES_HIDDEN = (
    "Un document qui contient des prix reste au bureau : choisissez «\u00a0Bureau "
    "seulement\u00a0» ou décochez «\u00a0Contient des prix\u00a0»."
)


# Qui voit le fichier, en une phrase directe, sous chaque tuile : « Nouvelle intervention » et
# « Ajouter un fichier » de la fiche disent la même chose (D-468, D-643, constat R05-9).
BON_SEEN = "Caché au technicien ; vous pourrez le lui montrer."
DOCUMENTS_SEEN = "« Bureau seulement » d'avance ; vous pourrez les montrer au technicien."


class AttachmentForm(forms.Form):
    """Bon de travail et autres documents (FR-025, FR-026), reconnus d'après leur contenu.

    Rien n'est écrit sur le disque tant que tous les fichiers de l'envoi ne sont pas acceptés.
    """

    work_order_file = forms.FileField(
        label="Bon de travail",
        required=False,
        help_text=f"{FILES_HINT} {BON_SEEN}",
        widget=forms.FileInput(attrs={**FILE_ATTRS, "data-reduce": ""}),
    )
    documents = MultipleFileField(
        label="Autres documents",
        required=False,
        help_text=f"{FILES_HINT} {DOCUMENTS_SEEN}",
    )
    # « Contient des prix » et « Bureau seulement » d'avance, comme un document de chantier
    # (C-G11, D-643).
    has_prices = forms.BooleanField(
        label="Contient des prix",
        required=False,
        help_text="Un document qui contient des prix reste au bureau.",
        widget=forms.CheckboxInput(attrs={"data-office-only": "visibility"}),
    )
    visibility = forms.ChoiceField(
        label="Visibilité",
        choices=VISIBILITY,
        initial=OFFICE_ONLY,
        required=False,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Montré au technicien : le technicien affecté le voit au téléphone.",
    )

    # Sous chaque tuile de « Nouvelle intervention », qui voit le fichier ; les formats sont dits
    # une fois au-dessus des deux (D-468). Le bon et les autres documents restent au bureau tant
    # qu'il ne les montre pas (D-020, D-643).
    WHO_SEES = {
        "work_order_file": BON_SEEN,
        "documents": DOCUMENTS_SEEN,
    }

    def __init__(self, *args, require_file: bool = False, formats_above: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.require_file = require_file
        if formats_above:
            for name, text in self.WHO_SEES.items():
                self.fields[name].help_text = text

    def clean(self):
        cleaned = super().clean()
        uploads = []
        if work_order := cleaned.get("work_order_file"):
            uploads.append(("work_order_file", AttachmentKind.BON, work_order))
        uploads += [("documents", AttachmentKind.DOCUMENT, d) for d in cleaned.get("documents", [])]
        if len(uploads) > attachments.MAX_FILES:
            raise ValidationError(f"Envoyez {attachments.MAX_FILES} fichiers au plus à la fois.")
        if self.require_file and not uploads:
            raise ValidationError("Choisissez au moins un fichier.")
        checked = []
        for name, kind, uploaded in uploads:
            try:
                checked.append((kind, uploaded, attachments.check(uploaded)))
            except ValidationError as error:
                self.add_error(name, error)
        cleaned["files"] = checked
        shown = cleaned.get("visibility") == SHOWN
        if shown and cleaned.get("has_prices"):
            self.add_error("visibility", PRICES_HIDDEN)
        cleaned["shown"] = shown
        return cleaned

    @property
    def sent_files(self) -> bool:
        """Des fichiers ont été envoyés : le navigateur ne les garde pas si la page revient."""
        return self.is_bound and bool(self.files)


class LaterWorkOrderForm(AttachmentForm):
    """Ajout sur la fiche : le bon reçu plus tard et sa référence (FR-025, US2-7)."""

    optional_fields = ("work_order_ref",)

    work_order_ref = forms.CharField(
        label="Référence du bon",
        required=False,
        max_length=100,
        help_text="Remplace la référence actuelle si vous en saisissez une.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, require_file=True, **kwargs)
        self.order_fields(["work_order_file", "work_order_ref", "documents"])
