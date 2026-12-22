"""Formulaires des groupes (contracts/routes.md) : nom, membres, message."""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Case, IntegerField, Value, When
from django.utils.text import Truncator

from apps.interventions.forms import (
    ACCEPTED_FILES,
    FILES_HINT,
    MultipleFileField,
    MultipleFileInput,
)

from .models import MAX_NAME, MAX_TEXT
from .services import clean_name

# Caractères du nom du groupe dans le champ d'écriture (G2) : deux lignes au plus à 320 px.
PLACEHOLDER_NAME = 24


def active_accounts(*, other_than=()):
    """Comptes actifs du personnel, par rôle (Direction, Bureau, Techniciens) puis par nom ;
    jamais un sous-traitant : les étapes de ses chantiers décident de ses groupes (lot F11)."""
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
        .order_by(rank, "first_name", "last_name", "username")
    )


class MembersField(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple(attrs={"class": "chat-pick"})

    def label_from_instance(self, user):
        return f"{user.display_name} · {user.get_role_display()}"


class GroupForm(forms.Form):
    """Nouveau groupe (FR-001) : son auteur en est toujours membre, sans case à cocher."""

    name = forms.CharField(
        label="Nom du groupe",
        max_length=MAX_NAME,
        help_text="60 caractères au plus, par exemple « Chantier Rive » ou « Secrétariat ».",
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


class RenameForm(forms.Form):
    name = forms.CharField(label="Nouveau nom", max_length=MAX_NAME)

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
    """Zone d'écriture : texte, fichiers (préparés au téléphone, ``data-reduce``) et jeton
    d'envoi de la page (research.md R7)."""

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
        widget=MultipleFileInput(attrs={"accept": ACCEPTED_FILES, "data-reduce": ""}),
    )
    token = forms.UUIDField(widget=forms.HiddenInput)
    apres = forms.IntegerField(required=False, min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, group_name: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        if group_name:
            self.fields["text"].widget.attrs["placeholder"] = write_to(group_name)


def write_to(name: str) -> str:
    """« Écrire à « Équipe Parc »… » : le champ dit à quel groupe part le message (G2, D-433) ;
    un nom long est coupé, son « … » suffit."""
    short = Truncator(name).chars(PLACEHOLDER_NAME)
    return f"Écrire à « {name} »…" if short == name else f"Écrire à « {short} »"
