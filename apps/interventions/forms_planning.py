"""Formulaire « Planifier » : rendez-vous et intervenants d'une demande (US3, D-032)."""

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from .access import worker_note
from .appointments import Appointment, AppointmentSlot
from .planning import name_order

APPOINTMENT_FIELDS = ("start_date", "end_date", "slot", "start_time", "end_time")


class WorkerChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, worker):
        note = worker_note(worker)
        return f"{worker.display_name} ({note})" if note else worker.display_name


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _time_input():
    return forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class PlanForm(forms.Form):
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
        help_text="Vide : un seul jour.",
    )
    slot = forms.ChoiceField(
        label="Créneau",
        required=False,
        choices=AppointmentSlot.choices,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Il vaut pour chaque jour du rendez-vous.",
    )
    start_time = forms.TimeField(label="Heure de début", required=False, widget=_time_input())
    end_time = forms.TimeField(label="Heure de fin", required=False, widget=_time_input())
    workers = WorkerChoiceField(
        label="Intervenants",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "radios"}),
    )
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, intervention, **kwargs):
        appointment = Appointment.of(intervention)
        assigned = list(intervention.assignments.values_list("worker", flat=True))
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
                "workers": assigned,
                "version": intervention.version,
            },
        )
        super().__init__(*args, **kwargs)
        # Les intervenants actifs du terrain, plus ceux déjà affectés (même désactivés).
        users = get_user_model().objects.filter(
            Q(is_active=True, is_field_worker=True) | Q(pk__in=assigned)
        )
        self.fields["workers"].queryset = users.order_by("last_name", "first_name", "username")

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
