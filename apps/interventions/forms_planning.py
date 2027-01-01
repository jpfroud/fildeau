"""Formulaires du planning : « Planifier » (US3, D-032) et la saisie d'une absence (US3 de 002)."""

import re
import uuid
from datetime import date, time

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.accounts.models import here_q

from . import agenda, creation, extensions, planning
from .absences import NOT_A_WORKER
from .access import worker_note
from .appointments import Appointment, AppointmentSlot
from .counted import parse_counted
from .forms_billing import INCOMPLETE, counted_field
from .models import ABSENCE_PERIODS, AbsenceReason, Status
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

    Une seule liste pour « Planifier », la partie « Rendez-vous » de « Nouvelle intervention »,
    la journée de chacun (spéc. 023, D-464, revue technique R4) et la saisie d'une absence.
    """
    users = get_user_model().objects.filter(
        (here_q() & Q(is_field_worker=True)) | Q(pk__in=assigned)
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
        # Une phrase qui dit quoi faire (relecture du Safari d'iPhone, R-21).
        help_text="Laissez vide si rien n'est fixé.",
    )
    end_date = forms.DateField(
        label="Dernier jour",
        required=False,
        widget=_date_input(),
        # Une ligne dans la demi-largeur du téléphone (D-468).
        help_text="Vide : un seul jour.",
    )
    # « Moment », comme pour une absence ou un congé : un seul mot pour la même question
    # (relecture du Safari d'iPhone, R-22).
    slot = forms.ChoiceField(
        label="Moment",
        required=False,
        choices=AppointmentSlot.choices,
        # Deux colonnes au téléphone (spéc. 023, D-468) : quatre choix en deux rangées.
        widget=forms.RadioSelect(attrs={"class": "radios two-columns"}),
        help_text="Le même moment chaque jour.",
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
        if cleaned.get("slot") != AppointmentSlot.HEURE:
            # Heures cachées par « Toute la journée », « Matin » ou « Après-midi » (recette R25-6,
            # D-627) : ignorées, jamais refusées ; comme le rendez-vous simple (forms_meetings).
            times = (None, None)
            cleaned["start_time"] = cleaned["end_time"] = None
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

    # L'intervention qu'on déplace : pas un autre travail de ses intervenants (recette R27-1).
    moved = None

    def chosen_workers(self) -> list:
        return sorted(self.cleaned_data["workers"], key=name_order)

    def shown_day(self) -> date | None:
        """Le premier jour dont la liste montre la journée de chacun (D-460) : celui envoyé, sinon
        celui affiché à l'ouverture ; aucun s'il est vide ou faux."""
        if self.is_bound:
            return agenda.parse_day(self.data.get("start_date"))
        value = self.initial.get("start_date")
        return value if isinstance(value, date) else None

    def closed_words(self) -> str:
        """Un jour fermé choisi s'annonce en jaune, au-dessus des intervenants (D-828)."""
        day = self.shown_day()
        return agenda.closed_words(day) if day else ""

    def worker_rows(self) -> list[tuple]:
        """Chaque case d'intervenant avec sa journée du premier jour (vide : le nom seul) ; une
        lecture par source, quel que soit le nombre d'intervenants (spéc. 023, US2)."""
        day = self.shown_day()
        lines = (
            agenda.worker_lines(day, leaving=self.moved)
            if day and day.year in planning.YEARS
            else {}
        )
        return [
            (choice, lines.get(int(str(choice.data["value"])), [])) for choice in self["workers"]
        ]


class PlanForm(AppointmentFields):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, intervention, **kwargs):
        self.moved = intervention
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
                if worker.still_here() and worker.is_field_worker
            ]
        )
        # Rendez-vous d'un jour : « Dernier jour » laissé vide, pour qu'un nouveau premier jour
        # suffise à le déplacer, plus tôt comme plus tard (QA de L6, ISSUE-001, D-058).
        single_day = appointment.end_date == appointment.start_date
        # « Reprogrammer » (recette R12-2, D-760) : les jours vides, l'ancien rendez-vous écrit
        # au-dessus ; un jour passé est refusé (``clean``).
        self.reschedule = intervention.status == Status.A_POURSUIVRE
        self.previous = appointment.label(year=False) if self.reschedule else ""
        kwargs.setdefault(
            "initial",
            {
                "start_date": None if self.reschedule else appointment.start_date,
                "end_date": None if single_day or self.reschedule else appointment.end_date,
                "slot": appointment.slot,
                "start_time": appointment.start_time,
                "end_time": appointment.end_time,
                "workers": assigned or proposed,
                "version": intervention.version,
            },
        )
        super().__init__(*args, assigned=assigned, **kwargs)

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        if self.reschedule and start is not None and start < planning.today():
            self.add_error("start_date", PAST_DAY)
        return cleaned


PAST_DAY = "Cette date est passée."

# Paramètres d'adresse de « Nouvelle intervention » (spéc. 023, FR-013) : noms figés, contrat
# avec le lot L4b (le planning ouvre la page avec eux).
PREFILL_DAY, PREFILL_WORKER, PREFILL_SLOT, PREFILL_START, PREFILL_END = (
    "jour",
    "personne",
    "moment",
    "debut",
    "fin",
)
# Au plus tant de personnes lues : une adresse fabriquée ne fait pas une requête démesurée.
PREFILL_MAX_WORKERS = 20


def _clock(value: str) -> time | None:
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        return None


def prefill(query) -> dict:
    """Valeurs initiales de la partie « Rendez-vous » tirées de l'adresse (FR-013) : la première
    valeur juste d'un paramètre répété compte (toutes pour ``personne``) ; une valeur fausse est
    ignorée sans message. La partie est toujours ouverte (D-467) : rien d'autre à rendre.
    N'écrit jamais rien ; ne recopie jamais une valeur reçue sans l'avoir reconnue (TM-097)."""
    initial: dict = {}
    days = (agenda.parse_day(value) for value in query.getlist(PREFILL_DAY))
    if day := next((day for day in days if day), None):
        initial["start_date"] = day
    asked = {
        int(value)
        for value in query.getlist(PREFILL_WORKER)[:PREFILL_MAX_WORKERS]
        if re.fullmatch(r"[0-9]{1,9}", value)
    }
    if asked and (found := list(field_workers().filter(pk__in=asked).values_list("pk", flat=True))):
        initial["workers"] = found
    slots = (value for value in query.getlist(PREFILL_SLOT) if value in AppointmentSlot.values)
    if slot := next(slots, None):
        initial["slot"] = slot
        if slot == AppointmentSlot.HEURE:
            for name, key in ((PREFILL_START, "start_time"), (PREFILL_END, "end_time")):
                clocks = (_clock(value) for value in query.getlist(name))
                if clock := next((clock for clock in clocks if clock), None):
                    initial[key] = clock
    return initial


COUNTED_HELP = "Déplacement compris. Vide : on facture les heures saisies."


class NewAppointmentForm(AppointmentFields):
    """Partie « Rendez-vous » de « Nouvelle intervention » (spéc. 023, FR-001 à FR-003, FR-012,
    FR-013), toujours ouverte (D-467) : les champs de « Planifier », la durée comptée, « Travail
    déjà fait » et le jeton d'envoi, neuf à chaque affichage (D-463). Tout est facultatif : vide,
    l'intervention reste « À planifier » comme avant."""

    counted = counted_field()
    already_done = forms.BooleanField(
        label="Travail déjà fait",
        required=False,
        help_text=(
            "Elle est « Terminée », dans « À facturer » ; personne n'est prévenu. "
            "Ajoutez ensuite les heures à la semaine de l'intervenant."
        ),
    )
    token = forms.UUIDField(
        required=False, widget=forms.HiddenInput, error_messages={"invalid": INCOMPLETE}
    )

    def __init__(self, *args, **kwargs):
        kwargs["initial"] = {"token": uuid.uuid4(), **kwargs.get("initial", {})}
        super().__init__(*args, **kwargs)
        # L'aide de la carte dit déjà qu'un rendez-vous vide laisse l'intervention « À planifier ».
        self.fields["start_date"].help_text = ""
        # Deux lignes, à côté de « Travail déjà fait » (SC-008, D-792).
        self.fields["counted"].help_text = COUNTED_HELP

    def clean_counted(self) -> int | None:
        return parse_counted(self.cleaned_data["counted"])

    def clean_token(self):
        # Page ouverte avant la mise en ligne, sans jeton : un jeton neuf, pour ne jamais perdre
        # la saisie (D-071) ; seul cet envoi-là n'est pas protégé d'un double envoi.
        return self.cleaned_data["token"] or uuid.uuid4()

    def clean(self):
        cleaned = super().clean()
        appointment = cleaned.get("appointment")
        if cleaned.get("already_done") and appointment is not None:
            # Mêmes règles que le service (creation.check_done), chacune sous son champ.
            if not appointment or not cleaned.get("workers"):
                self.add_error("already_done", creation.DONE_NEEDS)
            elif appointment.end_date > planning.today():
                late = "end_date" if cleaned.get("end_date") else "start_date"
                self.add_error(late, creation.DONE_IN_FUTURE)
        return cleaned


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
        help_text="Vide : un seul jour.",
        error_messages={"invalid": "Indiquez le dernier jour."},
    )
    period = forms.ChoiceField(
        label="Moment",
        choices=ABSENCE_PERIODS,
        initial=AppointmentSlot.JOURNEE,
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
        help_text="Le même moment pour chaque jour de l'absence.",
        error_messages={
            "required": "Choisissez le moment.",
            "invalid_choice": "Choisissez le moment.",
        },
    )
    reason = forms.ChoiceField(
        label="Motif",
        # Mots courts, sur une ligne au téléphone ; l'aide dit la règle que les listes écrivent
        # dans le libellé (absences.CONGE_NOT_COUNTED, D-394).
        choices=AbsenceReason.choices,
        widget=forms.RadioSelect(attrs={"class": "radios inline"}),
        help_text=(
            "Jamais de motif de santé : « Autre » suffit. "
            "Un congé noté ici n'est pas déduit des vacances."
        ),
        error_messages={
            "required": "Choisissez un motif.",
            "invalid_choice": "Choisissez un motif.",
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["worker"].queryset = field_workers()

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
