"""Réglages de l'entreprise : nom et logo (FR-052, D-006, D-014).

Une seule ligne (identifiant 1), créée au premier enregistrement, jamais à la lecture. Chaque
modification est journalisée. Un nouveau logo est écrit sous un nom généré ; l'ancien fichier
n'est effacé qu'après la validation de la transaction.
"""

from django import forms
from django.core.files.storage import default_storage
from django.db import transaction
from PIL import Image

from .audit import record
from .models import SiteSettings
from .uploads import IMAGES, MEGABYTE, check_file, generated_name, save_upload

MAX_LOGO_SIZE = 2 * MEGABYTE
# Assez pour l'impression (4 000 × 4 000, par exemple), sans excès de mémoire quand le rapport
# PDF le décode (D-057) ; un logo plus grand est refusé dès l'envoi, avec un message.
MAX_LOGO_PIXELS = 16_000_000
LOGO_TOO_LARGE = (
    "Logo trop grand : 16 millions de points au plus (par exemple 4 000 × 4 000). "
    "Réduisez l'image, puis envoyez-la de nouveau."
)
LOGO_FOLDER = "reglages"


def current_settings() -> SiteSettings | None:
    return SiteSettings.objects.filter(pk=1).first()


class SiteSettingsForm(forms.Form):
    company_name = forms.CharField(
        label="Nom de l'entreprise",
        max_length=100,
        help_text="Affiché en tête des pages, après la connexion.",
    )
    logo = forms.FileField(
        label="Logo",
        required=False,
        help_text="Image PNG, JPEG ou WebP ; 2 Mo et 16 millions de points au plus.",
        # La tuile parle d'une image, pas d'une photo (« Aucune image choisie »).
        widget=forms.FileInput(
            attrs={"accept": ",".join(sorted(IMAGES.values())), "data-file-noun": "image"}
        ),
    )
    remove_logo = forms.BooleanField(label="Retirer le logo actuel", required=False)

    def clean_company_name(self):
        return " ".join(self.cleaned_data["company_name"].split())

    def clean(self):
        cleaned = super().clean()
        if logo := cleaned.get("logo"):
            try:
                checked = check_file(logo, max_size=MAX_LOGO_SIZE, images_only=True)
                if _pixels(logo) > MAX_LOGO_PIXELS:
                    raise forms.ValidationError(LOGO_TOO_LARGE)
                cleaned["checked_logo"] = checked
            except forms.ValidationError as error:
                self.add_error("logo", error)
        return cleaned


def _pixels(uploaded) -> int:
    """Nombre de points annoncé par l'en-tête d'une image déjà reconnue (jamais décodée)."""
    uploaded.seek(0)
    try:
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            return image.width * image.height
    finally:
        uploaded.seek(0)


def _journal(field: str, old_value: str, new_value: str, *, actor) -> None:
    record(
        "settings.update",
        actor=actor,
        object_type="settings",
        object_id=1,
        field=field,
        old_value=old_value,
        new_value=new_value,
    )


@transaction.atomic
def save_settings(data: dict, *, actor) -> bool:
    """Enregistre le nom et le logo ; vrai si quelque chose a changé."""
    SiteSettings.objects.get_or_create(pk=1, defaults={"company_name": ""})
    current = SiteSettings.objects.select_for_update().get(pk=1)
    changed = []
    if current.company_name != data["company_name"]:
        _journal("company_name", current.company_name, data["company_name"], actor=actor)
        current.company_name = data["company_name"]
        changed.append("company_name")

    old_logo = current.logo.name if current.logo else ""
    new_logo = ""
    try:
        if data.get("logo"):
            new_logo = save_upload(generated_name(LOGO_FOLDER, data["checked_logo"]), data["logo"])
            current.logo = new_logo
            _journal("logo", "", "remplacé" if old_logo else "ajouté", actor=actor)
            changed.append("logo")
        elif data.get("remove_logo") and old_logo:
            current.logo = ""
            _journal("logo", "", "retiré", actor=actor)
            changed.append("logo")
        if changed:
            current.save(update_fields=changed)
    except Exception:
        if new_logo:
            default_storage.delete(new_logo)
        raise
    if old_logo and "logo" in changed:
        transaction.on_commit(lambda: default_storage.delete(old_logo))
    return bool(changed)
