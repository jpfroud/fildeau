"""Formulaires des groupes (contracts/routes.md) : nom, membres, message."""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Case, IntegerField, Value, When

from apps.core.seen import SeenMixin
from apps.core.uploads import MEGABYTE, TOO_LARGE_FILE
from apps.core.video import EXTENSIONS as VIDEO_TYPES
from apps.core.video import MAX_TOTAL_SIZE, TOO_LARGE, TOO_LARGE_VIDEO, VIDEO_MAX_SIZE
from apps.interventions.forms import ACCEPTED_FILES, MultipleFileField, MultipleFileInput
from apps.interventions.models import MAX_ATTACHMENT_SIZE

from .models import MAX_NAME, MAX_TEXT
from .services import clean_name
from .templatetags.chat import group_title

# Fichiers d'un message : ceux de la V1 et les vidéos MP4 et MOV (lot L7, D-510).
VIDEO_CHOICES = [*VIDEO_TYPES, *(ext for kind in VIDEO_TYPES.values() for ext in kind)]
ACCEPTED = ",".join([ACCEPTED_FILES, *VIDEO_CHOICES])
FILES_HINT = "Photo ou PDF (20 Mo au plus), vidéo MP4 ou MOV (50 Mo au plus) ; 200 Mo par envoi."


def size_limits() -> dict[str, str]:
    """Limites et messages des tailles, rendus dans le champ des fichiers : la page refuse avant
    l'envoi, avec les mots du serveur, qui garde tous ses contrôles (revue R10, D-516)."""
    return {
        "data-max-file": str(MAX_ATTACHMENT_SIZE),
        "data-max-video": str(VIDEO_MAX_SIZE),
        "data-max-total": str(MAX_TOTAL_SIZE),
        "data-video-types": ",".join(VIDEO_CHOICES),
        "data-too-large-file": TOO_LARGE_FILE.format(
            name="{name}", limit=f"{MAX_ATTACHMENT_SIZE // MEGABYTE} Mo"
        ),
        "data-too-large-video": TOO_LARGE_VIDEO,
        "data-too-large-total": TOO_LARGE,
    }


def active_accounts(*, other_than=()):
    """Comptes actifs du personnel, par rôle (Direction, Bureau, Techniciens) puis dans l'ordre
    des noms (D-824) ; jamais un sous-traitant : les étapes de ses chantiers décident de ses
    groupes (lot F11)."""
    rank = Case(
        When(role="direction", then=Value(0)),
        When(role="bureau", then=Value(1)),
        default=Value(2),
        output_field=IntegerField(),
    )
    return (
        get_user_model()
        .objects.staff()
        .filter(is_active=True)
        .exclude(pk__in=list(other_than))
        .order_by(rank, "last_name", "first_name", "username")
    )


NAME_REQUIRED = "Donnez un nom au groupe."


class MembersField(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple(attrs={"class": "chat-pick"})

    def label_from_instance(self, user):
        return f"{user.display_name} · {user.get_role_display()}"


class GroupForm(forms.Form):
    """Nouveau groupe (FR-001) : son auteur en est toujours membre, sans case à cocher."""

    name = forms.CharField(
        label="Nom du groupe",
        max_length=MAX_NAME,
        error_messages={"required": NAME_REQUIRED},
        help_text=(  # espaces insécables : un guillemet ne reste pas seul en fin de ligne
            "60 caractères au plus, par exemple «\u00a0Chantier Rive\u00a0» ou "
            "«\u00a0Secrétariat\u00a0»."
        ),
    )
    members = MembersField(
        label="Membres",
        queryset=get_user_model().objects.none(),
        required=False,
        help_text="Vous faites partie du groupe. Les personnes choisies sont prévenues.",
    )

    def __init__(self, *args, author, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["members"].queryset = active_accounts(other_than=[author.pk])

    def clean_name(self):
        return clean_name(self.cleaned_data["name"])


class RenameForm(SeenMixin, forms.Form):
    """Nom d'un groupe, montré avec sa valeur : le deuxième qui le corrige est averti (D-710)."""

    name = forms.CharField(
        label="Nom du groupe", max_length=MAX_NAME, error_messages={"required": NAME_REQUIRED}
    )

    def clean_name(self):
        return clean_name(self.cleaned_data["name"])


class AddMembersForm(forms.Form):
    members = MembersField(
        label="Personnes à ajouter",
        queryset=get_user_model().objects.none(),
        help_text="Les personnes ajoutées sont prévenues et voient les messages déjà écrits.",
    )

    def __init__(self, *args, group, **kwargs):
        super().__init__(*args, **kwargs)
        present = list(group.memberships.values_list("user_id", flat=True))
        self.fields["members"].queryset = active_accounts(other_than=present)


class MessageForm(forms.Form):
    """Zone d'écriture : texte, fichiers (photos préparées au téléphone, ``data-reduce`` ;
    tailles contrôlées avant l'envoi, D-516) et jeton d'envoi de la page (research.md R7)."""

    text = forms.CharField(
        label="Message",
        required=False,
        strip=False,
        widget=forms.Textarea(
            attrs={"rows": 1, "maxlength": MAX_TEXT, "placeholder": "Écrire un message…"}
        ),
    )
    files = MultipleFileField(
        label="Joindre",
        required=False,
        help_text=FILES_HINT,
        widget=MultipleFileInput(attrs={"accept": ACCEPTED, "data-reduce": "", **size_limits()}),
    )
    token = forms.UUIDField(widget=forms.HiddenInput)
    apres = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, group_name: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        if group_name:
            self.fields["text"].widget.attrs["placeholder"] = write_to(group_name)


def write_to(name: str) -> str:
    """« Écrire à Résidence du Préau » : le champ dit à quel groupe part le message (G2, D-433),
    sans le numéro d'un chantier (R40-1, D-705) ; trop long pour une ligne, le style le coupe."""
    return f"Écrire à {group_title(name)}"
