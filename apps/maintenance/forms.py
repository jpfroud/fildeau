"""Saisie d'un entretien (US1, US3 ; FR-001 à FR-004, FR-019 ; revue technique R13).

- Lieu : un lieu du répertoire, choisi depuis sa fiche (``?lieu=``) ou par la recherche de la
  page ; jamais créé ici.
- Demandeur : choisi dans les propositions, ou saisi, comme la saisie d'une demande de la V1
  (repris s'il est connu, sinon créé à l'enregistrement, D-023) ; la régie de l'immeuble est
  proposée d'avance.
- Rythme, prochaine échéance (aujourd'hui ou plus tard quand elle change), fin, délai,
  intervenants habituels (comptes actifs du terrain).

Chaque erreur est écrite en français simple, à côté de son champ, jamais une erreur de la base.
"""

from datetime import date

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.directory import normalize, pickers
from apps.directory import services as directory
from apps.directory.models import Location, Requester, RequesterKind
from apps.interventions.models import MAX_SUBJECT
from apps.interventions.planning import name_order
from apps.interventions.text import squeeze

from . import schedule
from .models import DEFAULT_LEAD_DAYS, MAX_EVERY, MAX_LEAD_DAYS, Unit

KIND_CHOICES = [("", "Choisir…"), *RequesterKind.choices]
REQUESTER_DETAILS = ("name", "kind", "phone", "email")
GONE = "Ce demandeur n'est plus dans le répertoire : recherchez-le à nouveau."
# Clés lues par l'aperçu du rythme, et seulement elles (revue technique R15).
PREVIEW_FIELDS = ("every", "unit", "next_due", "ends_on", "lead_days")


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class WorkerField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, worker):
        return worker.display_name


class RuleForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.select_related("building"),
        widget=forms.HiddenInput,
        error_messages={
            "required": "Choisissez le lieu de l'entretien.",
            "invalid_choice": "Ce lieu n'est plus dans le répertoire : choisissez-en un autre.",
        },
    )
    requester_id = forms.IntegerField(required=False, min_value=1)
    requester_name = forms.CharField(required=False, max_length=200)
    requester_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    requester_phone = forms.CharField(required=False, max_length=50)
    requester_email = forms.EmailField(required=False)
    subject = forms.CharField(
        label="Objet",
        max_length=200,
        help_text=f"{MAX_SUBJECT} caractères au plus : il devient l'objet de chaque demande.",
        error_messages={"required": "Indiquez l'objet de l'entretien."},
    )
    description = forms.CharField(
        label="Description",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Reprise dans chaque demande créée.",
        error_messages={"required": "Décrivez l'entretien."},
    )
    every = forms.IntegerField(
        label="Tous les",
        min_value=1,
        max_value=MAX_EVERY,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
        error_messages={
            "required": "Indiquez le rythme.",
            "invalid": "Indiquez un nombre entier.",
            "min_value": f"Indiquez un nombre de 1 à {MAX_EVERY}.",
            "max_value": f"Indiquez un nombre de 1 à {MAX_EVERY}.",
        },
    )
    unit = forms.ChoiceField(
        label="Unité",
        choices=Unit.choices,
        error_messages={"required": "Choisissez l'unité.", "invalid_choice": "Choisissez l'unité."},
    )
    next_due = forms.DateField(
        label="Prochaine échéance",
        widget=_date_input(),
        error_messages={
            "required": "Indiquez la prochaine échéance.",
            "invalid": "Indiquez une date, par exemple 31.08.2027.",
        },
    )
    ends_on = forms.DateField(
        label="Fin",
        required=False,
        widget=_date_input(),
        help_text="Facultative : aucune échéance après cette date.",
        error_messages={"invalid": "Indiquez une date, par exemple 31.12.2030."},
    )
    lead_days = forms.IntegerField(
        label="Délai d'avance (jours)",
        min_value=0,
        max_value=MAX_LEAD_DAYS,
        initial=DEFAULT_LEAD_DAYS,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
        help_text="La demande est créée ce nombre de jours avant l'échéance.",
        error_messages={
            "required": "Indiquez le délai d'avance.",
            "invalid": "Indiquez un nombre entier.",
            "min_value": f"Indiquez un délai de 0 à {MAX_LEAD_DAYS} jours.",
            "max_value": f"Indiquez un délai de 0 à {MAX_LEAD_DAYS} jours.",
        },
    )
    usual_workers = WorkerField(
        label="Intervenants habituels",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "radios"}),
        help_text="Facultatifs : cochés d'avance quand le bureau planifie la demande.",
        error_messages={"invalid_choice": "Choisissez des intervenants actifs du terrain."},
    )
    version = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, rule=None, today: date | None = None, **kwargs):
        self.rule = rule
        self.today = today or timezone.localdate()
        super().__init__(*args, **kwargs)
        workers = get_user_model().objects.filter(is_active=True, is_field_worker=True)
        self.fields["usual_workers"].queryset = workers.order_by(
            "last_name", "first_name", "username"
        )

    @classmethod
    def initial_for(cls, rule, *, next_due: date | None) -> dict:
        """Valeurs d'un entretien à modifier : la prochaine échéance calculée, jamais le départ
        de la série tel quel (data-model.md, transitions)."""
        return {
            "location": rule.location_id,
            "requester_id": rule.requester_id,
            "subject": rule.subject,
            "description": rule.description,
            "every": rule.every,
            "unit": rule.unit,
            "next_due": next_due,
            "ends_on": rule.ends_on,
            "lead_days": rule.lead_days,
            "usual_workers": sorted(
                (worker.pk for worker in rule.usual_workers.all() if worker.is_active),
            ),
            "version": rule.version,
        }

    # Contrôles -----------------------------------------------------------------------------

    def clean_subject(self) -> str:
        subject = squeeze(self.cleaned_data.get("subject"))
        if not subject:
            raise ValidationError("Indiquez l'objet de l'entretien.")
        if len(subject) > MAX_SUBJECT:
            raise ValidationError(f"L'objet fait {MAX_SUBJECT} caractères au plus.")
        return subject

    def clean_description(self) -> str:
        description = self.cleaned_data.get("description", "").strip()
        if not description:
            raise ValidationError("Décrivez l'entretien.")
        return description

    def _rhythm_changed(self, cleaned) -> bool:
        if self.rule is None:
            return True
        initial = self.initial
        return (
            cleaned.get("every") != initial.get("every")
            or cleaned.get("unit") != initial.get("unit")
            or cleaned.get("next_due") != initial.get("next_due")
        )

    def clean(self):
        cleaned = super().clean()
        self._clean_requester(cleaned)
        next_due = cleaned.get("next_due")
        if next_due is None:
            return cleaned
        changed = self._rhythm_changed(cleaned)
        if changed and next_due < self.today:
            self.add_error(
                "next_due",
                "La prochaine échéance est aujourd'hui ou plus tard : les échéances passées ne "
                "sont pas rattrapées.",
            )
            return cleaned
        ends_on = cleaned.get("ends_on")
        # Fin comparée à la prochaine échéance effective, nouvelle comprise (revue technique
        # R13) : jamais l'erreur de la contrainte en base.
        if ends_on is not None and ends_on < next_due:
            self.add_error(
                "ends_on",
                f"La fin est le {next_due:%d.%m.%Y} ou plus tard (prochaine échéance).",
            )
        if self.rule is not None and ends_on is not None and not changed:
            if ends_on < self.rule.first_due:
                self.add_error(
                    "ends_on", f"La fin est le {self.rule.first_due:%d.%m.%Y} ou plus tard."
                )
        return cleaned

    def _typed(self, name: str) -> bool:
        return bool(str(self.data.get(name, "")).strip())

    def _clean_requester(self, cleaned) -> None:
        """Comme la saisie d'une demande (D-023) : choisi, sinon saisi (nom et type)."""
        pk = cleaned.get("requester_id")
        cleaned["requester"] = Requester.objects.filter(pk=pk).first() if pk else None
        if pk and cleaned["requester"] is None:
            self.add_error("requester_id", GONE)
            return
        if cleaned["requester"] or self._typed("requester_id"):
            return
        name = cleaned.get("requester_name", "")
        if not normalize.text(name):
            self.add_error("requester_name", "Indiquez le demandeur.")
            return
        kind = cleaned.get("requester_kind")
        if not kind:
            self.add_error("requester_kind", "Choisissez le type de demandeur.")
        elif directory.namesakes(kind, name) > 1:
            self.add_error("requester_name", directory.NAMESAKES)

    def requester(self, *, actor):
        """Demandeur choisi, repris ou créé à l'enregistrement (D-023)."""
        data = self.cleaned_data
        if data["requester"] is not None:
            return data["requester"]
        return directory.find_or_create_requester(
            kind=data["requester_kind"],
            name=data["requester_name"],
            phone=data["requester_phone"],
            email=data["requester_email"],
            actor=actor,
        )[0]

    def chosen_workers(self) -> list:
        return sorted(self.cleaned_data["usual_workers"], key=name_order)

    # Affichage -----------------------------------------------------------------------------

    def _submitted(self, name: str) -> str:
        if self.is_bound:
            value = self.data.get(name, "")
        else:
            value = self.initial.get(name, self.fields[name].initial)
        return "" if value is None else str(value)

    def requester_picker(self):
        pk = pickers.parse_id(self._submitted("requester_id"))
        errors = {}
        if self.is_bound:
            errors = {
                "id": self.errors.get("requester_id", []),
                **{name: self.errors.get(f"requester_{name}", []) for name in REQUESTER_DETAILS},
            }
        return pickers.requester_picker(
            "requester",
            selected=Requester.objects.filter(pk=pk).first() if pk else None,
            values={name: self._submitted(f"requester_{name}") for name in REQUESTER_DETAILS},
            errors=errors,
        )


def preview_values(query) -> dict | None:
    """Les cinq valeurs de l'aperçu (revue technique R15) ; ``None`` si l'une manque ou est
    fausse : l'aperçu dit alors simplement ce qu'il attend."""
    form = forms.Form(query)
    form.fields.update(
        {name: RuleForm.base_fields[name] for name in PREVIEW_FIELDS},
    )
    if not form.is_valid():
        return None
    values = {name: form.cleaned_data[name] for name in PREVIEW_FIELDS}
    if values["lead_days"] is None:
        values["lead_days"] = DEFAULT_LEAD_DAYS
    return values


def describe(cleaned) -> str:
    return schedule.describe(cleaned["every"], cleaned["unit"])
