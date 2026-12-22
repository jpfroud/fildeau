"""Formulaires du bureau de L4 : statut et facturation, corrections (D-044 à D-048).

Chacun porte la version de l'intervention affichée à l'ouverture de l'écran (D-048) ; les
règles métier sont revérifiées par ``billing`` et ``corrections``.
"""

from django import forms
from django.contrib.auth import get_user_model

from . import billing
from .access import worker_note
from .counted import parse_counted
from .fieldwork import MAX_REPORT
from .forms_field import HoursForm, MaterialFields

INCOMPLETE = "Ce formulaire est incomplet : rechargez la page, puis recommencez."


class VersionForm(forms.Form):
    """Version de l'intervention vue à l'ouverture de l'écran (FR-047, D-048)."""

    version = forms.IntegerField(
        min_value=1,
        widget=forms.HiddenInput,
        error_messages={"required": INCOMPLETE, "invalid": INCOMPLETE, "min_value": INCOMPLETE},
    )


class StatusChangeForm(VersionForm):
    """Une action de « État et facturation », avec la référence ou le motif qu'elle demande."""

    reference = forms.CharField(
        label="Référence de la facture bexio",
        required=False,
        max_length=100,
        help_text="1 à 40 caractères : lettres, chiffres, espaces et - / . _ #.",
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )
    reason = forms.CharField(
        label="Motif",
        required=False,
        max_length=2 * billing.MAX_REASON,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=f"{billing.MAX_REASON} caractères au plus.",
    )

    def __init__(self, transition, *args, **kwargs):
        kwargs.setdefault("prefix", transition.action)
        super().__init__(*args, **kwargs)
        self.transition = transition
        if transition.needs != billing.REFERENCE_NEEDED:
            del self.fields["reference"]
        if transition.needs != billing.REASON_NEEDED:
            del self.fields["reason"]

    def clean_reference(self) -> str:
        return billing.clean_reference(self.cleaned_data["reference"])

    def clean_reason(self) -> str:
        return billing.clean_reason(self.cleaned_data["reason"])

    def typed(self) -> str:
        """La référence ou le motif saisis, pour les rappeler si rien n'est enregistré."""
        for name in ("reference", "reason"):
            if name in self.fields:
                return str(self.data.get(self.add_prefix(name), "")).strip()
        return ""


class WorkerChoice(forms.ModelChoiceField):
    def label_from_instance(self, worker):
        note = worker_note(worker)
        return f"{worker.display_name} ({note})" if note else worker.display_name


class OfficeHoursForm(VersionForm, HoursForm):
    """Heures ajoutées par le bureau pour un intervenant de l'intervention (D-047)."""

    worker = WorkerChoice(
        label="Intervenant",
        queryset=get_user_model().objects.none(),
        widget=forms.RadioSelect(attrs={"class": "pick-list"}),
        empty_label=None,
        error_messages={
            "required": "Choisissez l'intervenant.",
            "invalid_choice": "Choisissez un intervenant de cette intervention.",
        },
    )

    def __init__(self, *args, workers, **kwargs):
        super().__init__(*args, **kwargs)
        ids = [worker.pk for worker in workers]
        self.fields["worker"].queryset = (
            get_user_model()
            .objects.filter(pk__in=ids)
            .order_by("last_name", "first_name", "username")
        )
        # Un seul intervenant possible : coché d'office (relecture du Safari d'iPhone, R-24).
        if len(ids) == 1:
            self.fields["worker"].initial = ids[0]


class OfficeHoursCorrectionForm(VersionForm, HoursForm):
    """Jour et heures d'une ligne corrigée ; l'intervenant ne change pas (D-047)."""


class OfficeMaterialForm(VersionForm, MaterialFields):
    """Ligne de matériel ajoutée ou corrigée par le bureau (D-047)."""


class OfficeReportForm(VersionForm):
    text = forms.CharField(
        label="Compte rendu",
        required=False,
        max_length=MAX_REPORT,
        strip=False,
        widget=forms.Textarea(attrs={"rows": 12}),
    )


def counted_field() -> forms.CharField:
    """Durée comptée, déplacement compris (D-262) : la fiche et « Nouvelle intervention »."""
    return forms.CharField(
        label="Durée comptée",
        required=False,
        max_length=12,
        help_text=(
            "Déplacement compris, par exemple 2 h 30, 2:30 ou 2,5. Laissez vide pour facturer "
            "les heures saisies."
        ),
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
    )


class CountedForm(VersionForm):
    """Durée comptée d'un dépannage, déplacement compris (lot F6, FR-018, D-262)."""

    counted = counted_field()

    def clean_counted(self) -> int | None:
        return parse_counted(self.cleaned_data["counted"])
