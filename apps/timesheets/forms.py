"""Formulaires des heures (lot F6, spec 015) : heures supplémentaires notées (US4), demandes
de correction et réponses (US5).

Les règles sont revérifiées par les services (``overtime``, ``corrections``) : le formulaire ne
fait que lire la saisie.
"""

from django import forms

from apps.core.durations import DurationField
from apps.core.submissions import OnceForm
from apps.core.templatetags.texts import unbroken
from apps.worksites.models import Worksite

from . import overtime
from .models import MAX_MESSAGE, MAX_NOTE


class SiteChoice(forms.ModelChoiceField):
    """Un chantier : son numéro et son nom, jamais le client ni le devis (D-221)."""

    def label_from_instance(self, obj) -> str:
        return f"{obj.number} · {obj.name}"


class OvertimeForm(OnceForm):
    """Heures supplémentaires d'un jour : durée, chantier facultatif, remarque (FR-025)."""

    optional_fields = ("worksite", "note")

    day = forms.DateField(
        label="Jour", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    duration = DurationField(
        label="Durée",
        help_text=unbroken("De 5 min à 12 h, par 5 minutes."),
        error_messages={"required": "Indiquez la durée."},
    )
    worksite = SiteChoice(
        label="Chantier",
        required=False,
        queryset=Worksite.objects.none(),
        empty_label="Aucun",
        help_text="Un chantier où vous travaillez ce jour-là.",
        error_messages={"invalid_choice": "Ce chantier n'est pas prévu ce jour-là."},
    )
    note = forms.CharField(
        label="Remarque",
        required=False,
        max_length=MAX_NOTE,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    def __init__(self, *args, sites=(), own: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        if not own:  # le bureau note pour quelqu'un d'autre
            self.fields["worksite"].help_text = "Un chantier où la personne travaille ce jour-là."
        self.fields["worksite"].queryset = Worksite.objects.filter(
            pk__in=[site.pk for site in sites]
        ).order_by("number")

    def clean_duration(self) -> int:
        return overtime.parse_duration(self.cleaned_data["duration"])

    def values(self) -> dict:
        data = self.cleaned_data
        return {
            "day": data["day"],
            "minutes": data["duration"],
            "worksite": data["worksite"],
            "note": data["note"],
        }


class CorrectionForm(forms.Form):
    """Demande de correction d'un de ses jours (FR-028) : rappel, aucune raison de santé."""

    day = forms.DateField(
        label="Jour", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    message = forms.CharField(
        label="Ce qu'il faut corriger",
        max_length=MAX_MESSAGE,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text=unbroken(
            f"{MAX_MESSAGE} caractères au plus. N'écrivez jamais de raison de santé : "
            "« absent » suffit."
        ),
    )


class AnswerForm(forms.Form):
    """Réponse de la Direction (FR-029) : facultative, elle traite la demande."""

    optional_fields = ("answer",)

    answer = forms.CharField(
        label="Réponse",
        required=False,
        max_length=MAX_MESSAGE,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text=f"{MAX_MESSAGE} caractères au plus.",
    )
