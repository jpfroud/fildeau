"""Formulaires du planning : « Planifier » (US3, D-032) et la saisie d'une absence (US3 de 002)."""

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from . import extensions
from .absences import CONGE_NOT_COUNTED, NOT_A_WORKER
from .access import worker_note
from .appointments import Appointment, AppointmentSlot
from .models import ABSENCE_PERIODS, AbsenceReason
from .planning import YEARS, name_order

APPOINTMENT_FIELDS = ("start_date", "end_date", "slot", "start_time", "end_time")


class WorkerChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, worker):
        note = worker_note(worker)
        return f"{worker.display_name} ({note})" if note else worker.display_name


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _time_input():
    return forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


def field_workers(assigned=()):
    """Les intervenants actifs du terrain, plus ceux déjà affectés (même désactivés).

    Une seule liste pour « Planifier », la partie « Rendez-vous » de « Nouvelle intervention » et
    la journée de chacun (spéc. 023, D-464, revue technique R4).
    """
    users = get_user_model().objects.filter(
        Q(is_active=True, is_field_worker=True) | Q(pk__in=assigned)
    )
    return users.order_by("last_name", "first_name", "username")


class AppointmentFields(forms.Form):
    """Jours, créneau, heures et intervenants d'un rendez-vous, avec les contrôles de
    « Planifier » : communs à « Planifier » et à la partie « Rendez-vous » de « Nouvelle
    intervention » (spéc. 023, FR-002)."""

    start_date = forms.DateField(
        label="Premier jour",
        required=False,
        widget=_date_input(),
        help_text="Vide : la demande n'a pas de rendez-vous.",
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        help_text="Laissez vide pour un seul jour.",
    )
    slot = forms.ChoiceField(
        label="Créneau",
        required=False,
        choices=AppointmentSlot.choices,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Le même créneau pour chaque jour du rendez-vous.",
    )
    start_time = forms.TimeField(label="Début", required=False, widget=_time_input())
    end_time = forms.TimeField(label="Fin", required=False, widget=_time_input())
    workers = WorkerChoiceField(
        label="Intervenants",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
    )

    def __init__(self, *args, assigned=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["workers"].queryset = field_workers(assigned)

    def clean(self):
        cleaned = super().clean()
        if any(name in self.errors for name in APPOINTMENT_FIELDS):
            return cleaned
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        times = (cleaned.get("start_time"), cleaned.get("end_time"))
        if start is None and end is None and times == (None, None):
            # Premier jour effacé : le rendez-vous est retiré, le créneau choisi ne compte pas.
            cleaned["appointment"] = Appointment()
            return cleaned
        appointment = Appointment(start, end or start, cleaned.get("slot", ""), *times)
        try:
            appointment.validate()
        except ValidationError as error:
            self.add_error(None, error)
        else:
            cleaned["appointment"] = appointment
        return cleaned

    def chosen_workers(self) -> list:
        return sorted(self.cleaned_data["workers"], key=name_order)


class PlanForm(AppointmentFields):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, intervention, **kwargs):
        appointment = Appointment.of(intervention)
        assigned = list(intervention.assignments.values_list("worker", flat=True))
        # Aucun intervenant affecté : ceux que proposent les apps inscrites (intervenants
        # habituels d'un entretien périodique, research.md R6 de la spec 014), cochés d'avance ;
        # comptes actifs du terrain seulement.
        proposed = (
            []
            if assigned
            else [
                worker.pk
                for worker in extensions.suggested_workers(intervention)
                if worker.is_active and worker.is_field_worker
            ]
        )
        # Rendez-vous d'un jour : « Dernier jour » laissé vide, pour qu'un nouveau premier jour
        # suffise à le déplacer, plus tôt comme plus tard (QA de L6, ISSUE-001, D-058).
        single_day = appointment.end_date == appointment.start_date
        kwargs.setdefault(
            "initial",
            {
                "start_date": appointment.start_date,
                "end_date": None if single_day else appointment.end_date,
                "slot": appointment.slot,
                "start_time": appointment.start_time,
                "end_time": appointment.end_time,
                "workers": assigned or proposed,
                "version": intervention.version,
            },
        )
        super().__init__(*args, assigned=assigned, **kwargs)


# Une absence couvre 366 jours au plus : au-delà, on saisit la suite à part (FR-012).
MAX_ABSENCE_DAYS = 366


class FieldWorkerField(forms.ModelChoiceField):
    def label_from_instance(self, worker):
        return worker.display_name


class AbsenceForm(forms.Form):
    """Saisie d'une absence (FR-012, SC-006) : cinq champs, choix fermés, aucun champ libre."""

    worker = FieldWorkerField(
        label="Intervenant",
        queryset=get_user_model().objects.none(),
        empty_label="Choisir un intervenant",
        error_messages={"required": NOT_A_WORKER, "invalid_choice": NOT_A_WORKER},
    )
    start_date = forms.DateField(
        label="Premier jour",
        widget=_date_input(),
        error_messages={
            "required": "Indiquez le premier jour.",
            "invalid": "Indiquez le premier jour.",
        },
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        help_text="Laissez vide pour un seul jour.",
        error_messages={"invalid": "Indiquez le dernier jour."},
    )
    period = forms.ChoiceField(
        label="Moment",
        choices=ABSENCE_PERIODS,
        initial=AppointmentSlot.JOURNEE,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Le même moment pour chaque jour de l'absence.",
        error_messages={
            "required": "Choisissez le moment.",
            "invalid_choice": "Choisissez le moment.",
        },
    )
    reason = forms.ChoiceField(
        label="Motif",
        choices=[
            (value, CONGE_NOT_COUNTED if value == AbsenceReason.CONGE else label)
            for value, label in AbsenceReason.choices
        ],
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Jamais de motif de santé : « Autre » suffit.",
        error_messages={
            "required": "Choisissez un motif.",
            "invalid_choice": "Choisissez un motif.",
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["worker"].queryset = (
            get_user_model()
            .objects.filter(is_active=True, is_field_worker=True)
            .order_by("last_name", "first_name", "username")
        )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        if start is None or "end_date" in self.errors:
            return cleaned
        end = cleaned.get("end_date") or start
        if start.year not in YEARS:
            self.add_error("start_date", "Indiquez le premier jour.")
        elif end < start:
            self.add_error("end_date", "Le dernier jour ne peut pas précéder le premier.")
        elif (end - start).days >= MAX_ABSENCE_DAYS:
            self.add_error(
                "end_date",
                f"Une absence couvre {MAX_ABSENCE_DAYS} jours au plus : saisissez la suite à part.",
            )
        elif end.year not in YEARS:
            self.add_error("end_date", "Indiquez le dernier jour.")
        cleaned["end_date"] = end
        return cleaned
