"""Formulaire d'un rendez-vous simple (spécification 025, FR-001 à FR-005, D-528).

Les règles du créneau sont celles de « Planifier » (``Appointment.validate``) ; le service les
revérifie dans sa transaction (``meetings``). Une « Offre à rendre » n'a qu'un jour, sans moment,
heures ni personnes : ces champs se cachent quand elle est choisie (feuille commune, ``:has()``)
et ce qui y resterait n'est pas gardé (D-525).
"""

from django import forms
from django.core.exceptions import ValidationError

from apps.core.submissions import OnceForm

from . import meetings
from .access import worker_note
from .appointments import Appointment, AppointmentSlot
from .models import MAX_MEETING_NOTE, MAX_MEETING_PLACE, MAX_MEETING_TITLE, MeetingKind

# Moments proposés (FR-001) : ceux de « Planifier », « Heures précises » compris.
SLOT_CHOICES = AppointmentSlot.choices


class PersonChoiceField(forms.ModelMultipleChoiceField):
    """« Tom Terrain » ; une personne du bureau ou de la Direction porte sa note (« bureau »)."""

    def label_from_instance(self, person):
        note = worker_note(person)
        return f"{person.display_name} ({note})" if note else person.display_name


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _time_input():
    return forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class MeetingForm(OnceForm):
    # Jeton d'envoi (D-040, D-562) : un double appui sur « Enregistrer » ne note qu'un rendez-vous.
    title = forms.CharField(
        label="Titre",
        max_length=MAX_MEETING_TITLE,
        strip=True,
        error_messages={"required": "Donnez un titre au rendez-vous."},
    )
    kind = forms.ChoiceField(
        label="Sorte",
        choices=MeetingKind.choices,
        initial=MeetingKind.VISITE,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Une offre à rendre n'a qu'un jour, sans moment ni personne.",
    )
    start_date = forms.DateField(
        label="Premier jour",
        widget=_date_input(),
        error_messages={"required": "Indiquez le premier jour du rendez-vous."},
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        help_text="Laissez vide pour un seul jour.",
    )
    slot = forms.ChoiceField(
        label="Moment",
        required=False,
        choices=SLOT_CHOICES,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text="Le même moment pour chaque jour du rendez-vous.",
    )
    start_time = forms.TimeField(label="Début", required=False, widget=_time_input())
    end_time = forms.TimeField(label="Fin", required=False, widget=_time_input())
    people = PersonChoiceField(
        label="Personnes",
        required=False,
        queryset=meetings.proposed_people(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
        help_text="Le terrain d'abord, puis le bureau et la Direction.",
    )
    place = forms.CharField(
        label="Lieu",
        required=False,
        max_length=MAX_MEETING_PLACE,
        strip=True,
        help_text="Facultatif : une adresse, un bureau, « au dépôt »…",
    )
    note = forms.CharField(
        label="Note",
        required=False,
        max_length=MAX_MEETING_NOTE,
        strip=True,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Facultative.",
    )
    version = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, meeting=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.meeting = meeting
        # Une personne désactivée reste sur ses rendez-vous : elle reste proposée et cochée (R3).
        kept = meeting.people.values_list("pk", flat=True) if meeting is not None else ()
        self.fields["people"].queryset = meetings.proposed_people(kept)
        self.fields["people"].error_messages["invalid_choice"] = meetings.NOT_PROPOSED
        self.fields["people"].error_messages["invalid_pk_value"] = meetings.NOT_PROPOSED

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data.get("kind") == MeetingKind.OFFRE:
            return data
        if not data.get("people"):
            self.add_error("people", meetings.NO_PEOPLE)
        end = data.get("end_date") or data.get("start_date")
        slot = data.get("slot") or ""
        times = (data.get("start_time"), data.get("end_time"))
        if slot != AppointmentSlot.HEURE:
            times = (None, None)
        try:
            Appointment(data.get("start_date"), end, slot, *times).validate()
        except ValidationError as error:
            for name, messages in error.message_dict.items():
                for message in messages:
                    self.add_error(name if name in self.fields else None, message)
        return data

    def values(self) -> dict:
        """Les champs du rendez-vous, pour ``meetings.create_meeting`` et ``update_meeting``."""
        data = self.cleaned_data
        return {
            "title": data["title"],
            "kind": data["kind"],
            "start_date": data["start_date"],
            "end_date": data.get("end_date"),
            "slot": data.get("slot") or "",
            "start_time": data.get("start_time"),
            "end_time": data.get("end_time"),
            "place": data.get("place") or "",
            "note": data.get("note") or "",
        }


def initial_of(meeting) -> dict:
    """Valeurs d'un rendez-vous pour « Modifier »."""
    return {
        "title": meeting.title,
        "kind": meeting.kind,
        "start_date": meeting.start_date,
        "end_date": meeting.end_date if meeting.end_date != meeting.start_date else None,
        "slot": meeting.slot,
        "start_time": meeting.start_time,
        "end_time": meeting.end_time,
        "people": list(meeting.people.values_list("pk", flat=True)),
        "place": meeting.place,
        "note": meeting.note,
        "version": meeting.version,
    }
