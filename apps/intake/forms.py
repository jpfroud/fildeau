"""Formulaires des bons reçus : dépôt, rattachement, classement sans suite (spec 009)."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.confirm import confirmed
from apps.core.seen import SeenMixin
from apps.core.uploads import check_file
from apps.interventions.attachments import MAX_FILES
from apps.interventions.forms import (
    ACCEPTED_FILES,
    FILE_ATTRS,
    AttachmentForm,
    MultipleFileField,
    MultipleFileInput,
)
from apps.interventions.models import MAX_ATTACHMENT_SIZE, Status

# Une ligne, même au téléphone (R-63, D-409) ; le nombre et les types sont dits au refus.
UPLOAD_HINT = "PDF ou photos, 20 Mo au plus par fichier."
# Windows nomme ainsi des photos JPEG du web (D-902) : ici seulement, comme pour un e-mail, le nom
# est corrigé ; les types des autres pages ne changent pas. Le contenu reste contrôlé.
JFIF = ".jfif"
ACCEPTED = f"{ACCEPTED_FILES},{JFIF}"


class UploadForm(forms.Form):
    """Dépôt d'un ou plusieurs bons (FR-001) : chaque fichier devient un bon à traiter."""

    bons = MultipleFileField(
        label="Choisir des fichiers",
        help_text=UPLOAD_HINT,
        error_messages={"required": "Choisissez au moins un fichier."},
        widget=MultipleFileInput(attrs={**FILE_ATTRS, "accept": ACCEPTED, "data-reduce": ""}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Une zone où glisser les bons, à la souris (liste t1 n° 13, D-595).
        self.fields["bons"].drop_hint = "Glissez les bons ici, ou cliquez pour les choisir."

    def clean_bons(self):
        files = self.cleaned_data["bons"]
        if not files:
            raise ValidationError("Choisissez au moins un fichier.")
        if len(files) > MAX_FILES:
            raise ValidationError(f"Déposez {MAX_FILES} fichiers au plus à la fois.")
        errors = []
        for uploaded in files:
            if uploaded.name.lower().endswith(JFIF):
                uploaded.name = f"{uploaded.name[: -len(JFIF)]}.jpg"
            try:
                check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE)
            except ValidationError as error:
                errors.extend(error.messages)
        if errors:
            raise ValidationError(errors)
        return files

    @property
    def sent_files(self) -> bool:
        return self.is_bound and bool(self.files)


class OtherDocumentsForm(AttachmentForm):
    """« Autres documents » du formulaire prérempli : le bon de travail est le bon reçu."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["work_order_file"]


KEEP, REPLACE = "garder", "remplacer"


class AttachForm(forms.Form):
    """« Rattacher à une demande » (FR-017) : la demande choisie et la référence du bon ; le contact
    lu sur le bon, si le bureau le veut (recette du 22.12.2026, R06-3, D-747)."""

    optional_fields = ("work_order_ref",)

    demande = forms.CharField(
        max_length=20, error_messages={"required": "Choisissez l'intervention."}
    )
    work_order_ref = forms.CharField(
        label="Référence du bon",
        required=False,
        max_length=100,
        help_text="Remplace la référence actuelle de l'intervention si vous en saisissez une.",
    )
    # Coché d'avance ; la page ne le montre que si le bon nomme quelqu'un.
    add_contact = forms.BooleanField(required=False, initial=True)
    # L'intervention a déjà un autre contact : la question, pour cette intervention seulement.
    contact_choice = forms.ChoiceField(
        required=False, choices=[(KEEP, "Garder"), (REPLACE, "Remplacer")]
    )
    contact_for = forms.CharField(required=False, max_length=20)

    def closed_agreed(self, intervention) -> bool:
        """Une intervention annulée ou facturée ne reçoit un bon qu'après confirmation (D-901)."""
        if intervention.status not in (Status.ANNULEE, Status.FACTUREE):
            return True
        state = intervention.get_status_display().lower()
        return confirmed(
            self,
            "closed",
            why=f"L'intervention {intervention.number} est {state}.",
            label=f"Rattacher le bon quand même à {intervention.number}, {state}",
            subject=intervention.number,
        )

    def contact_answer(self, number: str) -> str:
        """Réponse donnée pour cette intervention ; vide : la question reste à poser."""
        data = self.cleaned_data
        return data["contact_choice"] if data["contact_for"] == number else ""


class DismissForm(forms.Form):
    """« Classer sans suite » (FR-018) : le motif est obligatoire."""

    reason = forms.CharField(
        label="Motif",
        max_length=200,
        help_text="Par exemple : bon en double, publicité, demande déjà saisie à la main.",
        error_messages={"required": "Indiquez le motif."},
    )


def _contact_day(label: str) -> forms.DateField:
    return forms.DateField(
        label=label,
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"invalid": "Indiquez une date valide."},
    )


class ContactForm(SeenMixin, forms.Form):
    """« Contact avec le client » (D-870) : deux cases, chacune avec sa date, et une note.

    La page propose le jour même dans une date vide, cachée tant que sa case n'est pas cochée (CSS
    seul) : cocher suffit, sans script. Décocher efface la date, quoi que la page renvoie."""

    optional_fields = ("contact_note",)
    LINES = (("no_answer", "no_answer_on"), ("message_left", "message_left_on"))

    no_answer = forms.BooleanField(label="Contact sans réponse le", required=False)
    no_answer_on = _contact_day("Date du contact sans réponse")
    message_left = forms.BooleanField(label="Message laissé le", required=False)
    message_left_on = _contact_day("Date du message laissé")
    contact_note = forms.CharField(
        label="Note",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Sur le client ou l'intervention. Le technicien ne la voit pas.",
    )

    def __init__(self, *args, order, **kwargs):
        kwargs["initial"] = {
            "no_answer": order.no_answer_on is not None,
            "no_answer_on": order.no_answer_on,
            "message_left": order.message_left_on is not None,
            "message_left_on": order.message_left_on,
            "contact_note": order.contact_note,
        }
        super().__init__(*args, **kwargs)
        self.today = timezone.localdate()
        for _, name in self.LINES:
            attrs = self.fields[name].widget.attrs
            attrs["max"] = self.today.isoformat()
            # Proposé, pas enregistré : hors de ``initial``, à quoi l'empreinte se compare.
            if not self.is_bound and self.initial[name] is None:
                attrs["value"] = self.today.isoformat()

    @property
    def lines(self) -> list[tuple]:
        return [(self[box], self[day]) for box, day in self.LINES]

    def clean(self):
        cleaned = super().clean()
        for box, name in self.LINES:
            if not cleaned.get(box):
                self.errors.pop(name, None)
                cleaned[name] = None
            elif name in self.errors:
                continue
            elif cleaned.get(name) is None:
                self.add_error(name, "Indiquez la date, ou décochez la case.")
            elif cleaned[name] > self.today:
                self.add_error(name, "La date ne peut pas être à venir.")
            elif cleaned[name].year < 2000:
                self.add_error(name, "Indiquez une date valide.")
        return cleaned
