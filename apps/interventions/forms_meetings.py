"""Formulaire d'un rendez-vous simple (spécification 025, FR-001 à FR-005, D-528).

Les règles du créneau sont celles de « Planifier » (``Appointment.validate``) ; le service les
revérifie dans sa transaction (``meetings``). Une « Offre à rendre » n'a qu'un jour, sans moment,
heures ni personnes : ces champs se cachent quand elle est choisie (feuille commune, ``:has()``)
et ce qui y resterait n'est pas gardé (D-525).
"""

from datetime import date, time

from django import forms
from django.core.exceptions import ValidationError

from apps.core.submissions import OnceForm

from . import agenda, meetings
from .access import worker_note
from .appointments import YEAR_TYPO, YEARS, Appointment, AppointmentSlot, slot_errors
from .models import MAX_MEETING_NOTE, MAX_MEETING_PLACE, MAX_MEETING_TITLE, MeetingKind

# Moments proposés (FR-001) : ceux de « Planifier », « Heures précises » compris.
SLOT_CHOICES = AppointmentSlot.choices
OFFER_DAY = "Indiquez le jour où l'offre est à rendre."


def one_hour_after(start: time) -> time:
    """La fin proposée d'un rendez-vous (recette R26-1, D-830) ; 23:59 au plus tard."""
    end = min(start.hour * 60 + start.minute + 60, 23 * 60 + 59)
    return time(end // 60, end % 60)


class PersonChoiceField(forms.ModelMultipleChoiceField):
    """« Tom Terrain » ; une personne du bureau ou de la Direction porte sa note (« bureau »)."""

    def label_from_instance(self, person):
        note = worker_note(person)
        return f"{person.display_name} ({note})" if note else person.display_name


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _time_input(**attrs):
    return forms.TimeInput(attrs={"type": "time", **attrs}, format="%H:%M")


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
    # La fin se propose une heure après le début (core/field.js) ; laissée vide, elle est la même.
    start_time = forms.TimeField(
        label="Début",
        required=False,
        widget=_time_input(**{"data-proposes-end": "id_end_time"}),
    )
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
        """Tout ce qui manque se dit la première fois, le titre comme le jour et le moment (recette
        R26-13, D-830) : un champ déjà refusé garde sa seule phrase."""
        data = super().clean()
        if data.get("kind") == MeetingKind.OFFRE:
            if "start_date" in self.errors and not self.data.get("start_date"):
                self.errors["start_date"] = self.error_class([OFFER_DAY])
            elif (day := data.get("start_date")) and day.year not in YEARS:
                self.add_error("start_date", YEAR_TYPO)
            return data
        if not data.get("people") and "people" not in self.errors:
            self.add_error("people", meetings.NO_PEOPLE)
        slot = data.get("slot") or ""
        start, end = data.get("start_time"), data.get("end_time")
        if slot != AppointmentSlot.HEURE:
            start = end = None
        elif start and end is None and "end_time" not in self.errors:
            end = data["end_time"] = one_hour_after(start)
        first = data.get("start_date")
        try:
            if first:
                last = data.get("end_date") or first
                Appointment(first, last, slot, start, end).validate()
            elif found := slot_errors(slot, start, end):
                raise ValidationError(found)
        except ValidationError as error:
            for name, texts in error.message_dict.items():
                if name in self.errors:
                    continue
                for text in texts:
                    self.add_error(name if name in self.fields else None, text)
        return data

    def shown_day(self) -> date | None:
        """Le premier jour dont la liste montre la journée de chacun, comme « Planifier »."""
        if self.is_bound:
            return agenda.parse_day(self.data.get("start_date"))
        value = self.initial.get("start_date")
        return value if isinstance(value, date) else None

    def closed_words(self) -> str:
        day = self.shown_day()
        return agenda.closed_words(day) if day else ""

    def people_rows(self) -> list[tuple]:
        """Chaque personne avec sa journée du premier jour, sans motif d'absence et sans ce
        rendez-vous-ci (recette R26-16, D-830)."""
        day = self.shown_day()
        lines = {}
        if day:
            everyone = self.fields["people"].queryset
            lines = agenda.worker_lines(day, extra=everyone, leaving=self.meeting)
        return [
            (choice, lines.get(int(str(choice.data["value"])), [])) for choice in self["people"]
        ]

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
