"""Formulaires des heures (lot F6, spec 015) : heures supplémentaires notées (US4).

Les règles sont revérifiées par le service (``overtime.add``) sous la garde des semaines
validées : le formulaire ne fait que lire la saisie.
"""

from django import forms

from apps.worksites.models import Worksite

from . import overtime
from .models import MAX_NOTE


class SiteChoice(forms.ModelChoiceField):
    """Un chantier : son numéro et son nom, jamais le client ni le devis (D-221)."""

    def label_from_instance(self, obj) -> str:
        return f"{obj.number} · {obj.name}"


class OvertimeForm(forms.Form):
    """Heures supplémentaires d'un jour : durée, chantier facultatif, remarque (FR-025)."""

    day = forms.DateField(
        label="Jour", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    duration = forms.CharField(
        label="Durée",
        max_length=12,
        help_text="Par exemple 1 h 30, 1:30 ou 1,5 ; de 5 min à 12 h.",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
    )
    worksite = SiteChoice(
        label="Chantier",
        required=False,
        queryset=Worksite.objects.none(),
        empty_label="Aucun",
        help_text="Facultatif : un chantier dont une étape vous compte ce jour-là.",
    )
    note = forms.CharField(
        label="Remarque",
        required=False,
        max_length=MAX_NOTE,
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    def __init__(self, *args, sites=(), **kwargs):
        super().__init__(*args, **kwargs)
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
