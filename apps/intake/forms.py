"""Formulaires des bons reçus : dépôt, rattachement, classement sans suite (spec 009)."""

from django import forms
from django.core.exceptions import ValidationError

from apps.core.uploads import check_file
from apps.interventions.attachments import MAX_FILES
from apps.interventions.forms import AttachmentForm, MultipleFileField
from apps.interventions.models import MAX_ATTACHMENT_SIZE

UPLOAD_HINT = (
    "PDF ou photo JPEG, PNG ou WebP ; 20 Mo au plus par fichier, 10 fichiers au plus. "
    "Au téléphone, prenez le bon en photo ou choisissez-le dans la galerie."
)


class UploadForm(forms.Form):
    """Dépôt d'un ou plusieurs bons (FR-001) : chaque fichier devient un bon à traiter."""

    bons = MultipleFileField(
        label="Bons à déposer",
        help_text=UPLOAD_HINT,
        error_messages={"required": "Choisissez au moins un fichier."},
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


class AttachForm(forms.Form):
    """« Rattacher à une demande » (FR-017) : la demande choisie et la référence du bon."""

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


class DismissForm(forms.Form):
    """« Classer sans suite » (FR-018) : le motif est obligatoire."""

    reason = forms.CharField(
        label="Motif",
        max_length=200,
        help_text="Par exemple : bon en double, publicité, demande déjà saisie à la main.",
        error_messages={"required": "Indiquez le motif."},
    )
