"""Réglages de l'entreprise : nom et logo (FR-052, D-006, D-014).

Une seule ligne (identifiant 1), créée au premier enregistrement, jamais à la lecture. Chaque
modification est journalisée. Un nouveau logo est écrit sous un nom généré ; l'ancien fichier
n'est effacé qu'après la validation de la transaction.
"""

from django import forms
from django.core.files.storage import default_storage
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from .audit import record
from .decoding import BUSY, UNREADABLE, decoding_turn, reduced
from .logo import LONGEST_SIDE, MAX_PIXELS, MAX_SIDE
from .models import SiteSettings
from .seen import SeenMixin
from .uploads import (
    IMAGES,
    MEGABYTE,
    CheckedFile,
    check_file,
    generated_name,
    save_upload,
    size_attrs,
)

# La colonne admet 100 lettres ; au-delà de 80, le nom ne tient plus en trois lignes dans le menu.
MAX_NAME = 80
MAX_LOGO_SIZE = 2 * MEGABYTE
LOGO_TOO_LARGE = "{found}{most} au plus\u00a0: réduisez l'image, puis recommencez."
LOGO_DAMAGED = "Cette image est abîmée\u00a0: choisissez-en une autre."
LOGO_BUSY = (
    "Le logo n'a pas pu être vérifié\u00a0: le serveur traite des photos en ce moment. "
    "Réessayez dans une minute."
)
LOGO_FOLDER = "reglages"


def current_settings() -> SiteSettings | None:
    return SiteSettings.objects.filter(pk=1).first()


class SiteSettingsForm(SeenMixin, forms.Form):
    company_name = forms.CharField(
        label="Nom de l'entreprise",
        max_length=MAX_NAME,
        help_text=f"{MAX_NAME} lettres au plus.",
    )
    logo = forms.FileField(
        label="Logo",
        required=False,
        help_text=(
            "Image PNG, JPEG ou WebP, 2\u00a0Mo au plus. Fond transparent ou non, il se lit à "
            "l'écran et dans le PDF."
        ),
        # La tuile parle d'une image, pas d'une photo (« Aucune image choisie »).
        widget=forms.FileInput(
            attrs={"accept": ",".join(sorted(IMAGES.values())), "data-file-noun": "image"}
            | size_attrs(MAX_LOGO_SIZE, images_only=True)
        ),
    )
    remove_logo = forms.BooleanField(label="Retirer le logo actuel", required=False)

    def _marks(self) -> dict[str, str]:
        """« Retirer le logo actuel » retire celui que la page montrait, jamais un autre (D-661)."""
        marks = super()._marks()
        return marks | {"remove_logo": marks["logo"]}

    def clean_company_name(self):
        return " ".join(self.cleaned_data["company_name"].split())

    def clean_logo(self):
        """L'image envoyée ; rien si aucune n'est jointe (Django rendrait le logo enregistré)."""
        return self.files.get(self.add_prefix("logo"))

    def clean(self):
        cleaned = super().clean()
        if logo := cleaned.get("logo"):
            try:
                cleaned["checked_logo"] = checked_logo(logo)
            except forms.ValidationError as error:
                self.add_error("logo", error)
        return cleaned


def _points(number: int) -> str:
    return f"{number:,}".replace(",", "\u00a0")


def _refuse_large(width: int, height: int) -> None:
    """« 12 000 points de large, 4 000 au plus » (D-057, R57-6)."""
    side, points = ("large", width) if width >= height else ("haut", height)
    if points > MAX_SIDE:
        found = f"{_points(points)}\u00a0points de\u00a0{side}, "
        raise forms.ValidationError(LOGO_TOO_LARGE.format(found=found, most=_points(MAX_SIDE)))


def _decode(uploaded) -> None:
    """Lit l'image entière avant de la garder : un fichier coupé pendant l'envoi s'enregistrait, et
    le rapport PDF sortait ensuite sans logo, sans un mot (R57-5). Ses dimensions, lues dans
    l'en-tête, sont vérifiées avant tout décodage. Ce qui n'est pas une image admise passe ici :
    ``check_file`` dit pourquoi."""
    uploaded.seek(0)
    try:
        with Image.open(uploaded, formats=list(IMAGES)) as image:
            _refuse_large(image.width, image.height)
        with decoding_turn("logo"):
            uploaded.seek(0)
            reduced(uploaded, longest=LONGEST_SIDE, transparent=True, max_pixels=MAX_PIXELS)
    except UnidentifiedImageError:
        return
    except Image.DecompressionBombError:  # refusée par Pillow, qui ne dit pas sa largeur
        most = f"{_points(MAX_SIDE)}\u00a0points de côté"
        raise forms.ValidationError(LOGO_TOO_LARGE.format(found="", most=most)) from None
    except UNREADABLE:
        raise forms.ValidationError(LOGO_DAMAGED) from None
    except forms.ValidationError as error:
        if getattr(error, "code", None) == BUSY:
            raise forms.ValidationError(LOGO_BUSY, code=BUSY) from None
        raise
    finally:
        uploaded.seek(0)


def checked_logo(uploaded) -> CheckedFile:
    """Logo admis, ou ValidationError en français simple. Un fichier trop lourd n'est pas décodé."""
    if (uploaded.size or 0) <= MAX_LOGO_SIZE:
        _decode(uploaded)
    return check_file(uploaded, max_size=MAX_LOGO_SIZE, images_only=True, strip_details=True)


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
