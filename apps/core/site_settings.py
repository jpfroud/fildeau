"""Réglages de l'entreprise : nom et logo (FR-052, D-006, D-014).

Une seule ligne (identifiant 1), créée au premier enregistrement, jamais à la lecture. Chaque
modification est journalisée. Un nouveau logo est écrit sous un nom généré ; l'ancien fichier
n'est effacé qu'après la validation de la transaction.
"""

from django import forms
from django.core.files.storage import default_storage
from django.db import transaction

from .audit import record
from .models import SiteSettings
from .uploads import IMAGES, MEGABYTE, check_file, generated_name

MAX_LOGO_SIZE = 2 * MEGABYTE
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
        help_text="Image PNG, JPEG ou WebP ; 2 Mo au plus.",
        widget=forms.FileInput(attrs={"accept": ",".join(sorted(IMAGES.values()))}),
    )
    remove_logo = forms.BooleanField(label="Retirer le logo actuel", required=False)

    def clean_company_name(self):
        return " ".join(self.cleaned_data["company_name"].split())

    def clean(self):
        cleaned = super().clean()
        if logo := cleaned.get("logo"):
            try:
                cleaned["checked_logo"] = check_file(logo, max_size=MAX_LOGO_SIZE, images_only=True)
            except forms.ValidationError as error:
                self.add_error("logo", error)
        return cleaned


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
            logo = data["logo"]
            logo.seek(0)
            new_logo = default_storage.save(generated_name(LOGO_FOLDER, data["checked_logo"]), logo)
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
