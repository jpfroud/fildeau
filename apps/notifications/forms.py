"""Formulaires des notifications et des urgences (spec 004) : envoi, réponse, délai, appareil."""

from dataclasses import dataclass
from datetime import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.core.seen import SeenMixin
from apps.interventions import workday
from apps.interventions.models import duration_label
from apps.staff import photos, presence
from apps.staff.employees import employee_of

from .models import (
    DEFAULT_DURATION,
    DURATIONS,
    MAX_ALERT_DELAY,
    MAX_MESSAGE,
    MIN_ALERT_DELAY,
    Device,
    Mode,
)
from .urgent import TEAM_STATUSES, away_now, round_down

WORKER_NEEDED = "Choisissez l'intervenant qui reçoit l'urgence."
# Les deux moitiés du contrôle segmenté (D-204) ; la page dit ce que fait chacune.
MODE_LABELS = {
    Mode.DESIGNATED: "Un intervenant choisi",
    Mode.TEAM: "Proposer à l'équipe",
}


@dataclass(frozen=True)
class WorkerRow:
    """Une rangée du choix de l'intervenant, comme une rangée de « Employés » (s1-16, D-204)."""

    user: object
    state: presence.Presence
    photo_url: str
    subtitle: str
    away: bool
    checked: bool
    input_id: str
    # N-G1 (D-484, FR-015) : sa journée en mots courts, s'il reçoit les notifications sur au
    # moins un appareil et son numéro pour l'appeler.
    day: tuple[str, ...] = ()
    receives: bool = True
    phone: str = ""


class WorkerField(forms.ModelChoiceField):
    """Choix de l'intervenant ; « absent maintenant » s'il l'est."""

    def __init__(self, *args, away=frozenset(), **kwargs):
        self.away = away
        super().__init__(*args, **kwargs)

    def label_from_instance(self, worker):
        note = " (absent maintenant)" if worker.pk in self.away else ""
        return f"{worker.display_name}{note}"


TEAM_REFUSED = (
    "Déjà planifiée, elle ne se propose pas à l'équipe : choisissez la personne qui la fera."
)


class DispatchForm(forms.Form):
    """Envoi d'une urgence (FR-015 à FR-017) : à un intervenant, ou proposée à l'équipe."""

    optional_fields = ("message",)

    mode = forms.ChoiceField(
        label="Envoyer à",
        choices=list(MODE_LABELS.items()),
        widget=forms.RadioSelect(attrs={"class": "urg-mode-input"}),
        initial=Mode.DESIGNATED,
    )
    worker = WorkerField(
        label="Intervenant",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.RadioSelect,
        empty_label=None,
        error_messages={"invalid_choice": WORKER_NEEDED},
    )
    start = forms.TimeField(
        label="Heure de début, aujourd'hui",
        required=False,
        widget=forms.TimeInput(attrs={"type": "time", "step": 300}, format="%H:%M"),
        # R-34 (relecture sur iPhone) : un exemple plutôt que « inférieures » ; le champ se cache
        # quand l'urgence est proposée à l'équipe, « pour un envoi à un intervenant » est de trop.
        help_text="Arrondie aux 5 minutes\u00a0: 10:07 devient 10:05.",
    )
    duration = forms.TypedChoiceField(
        label="Durée estimée",
        coerce=int,
        choices=[(minutes, duration_label(minutes)) for minutes in DURATIONS],
        initial=DEFAULT_DURATION,
    )
    message = forms.CharField(
        label="Message",
        required=False,
        max_length=MAX_MESSAGE,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": MAX_MESSAGE}),
        help_text=(
            "Court\u00a0: il s'affiche sur la fiche de l'urgence, jamais sur l'écran verrouillé."
        ),
    )
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, intervention, now: datetime, **kwargs):
        start = round_down(now.time())
        kwargs.setdefault(
            "initial",
            {
                "mode": Mode.DESIGNATED,
                "start": f"{start // 60:02d}:{start % 60:02d}",
                "duration": DEFAULT_DURATION,
                "version": intervention.version,
            },
        )
        super().__init__(*args, **kwargs)
        self.now = now
        self.today = now.date()
        # Déjà planifiée : une seule personne, jamais l'équipe (spec 004, FR-014 ; recette R28-9,
        # D-631) ; l'écran le dit en une phrase, et un envoi « équipe » forgé est refusé ici.
        self.team_allowed = intervention.status in TEAM_STATUSES
        if not self.team_allowed:
            mode = self.fields["mode"]
            mode.choices = [(Mode.DESIGNATED, MODE_LABELS[Mode.DESIGNATED])]
            mode.error_messages["invalid_choice"] = TEAM_REFUSED
        away = away_now(now)
        people = get_user_model().objects.filter(is_active=True, is_field_worker=True)
        field = self.fields["worker"]
        field.queryset = people.select_related("employee").order_by(
            "last_name", "first_name", "username"
        )
        field.away = frozenset(person.pk for person in field.queryset if person.pk in away)

    def worker_rows(self) -> list[WorkerRow]:
        """Rangées du choix (D-204) : photo ou initiales, nom, fonction, pastille de la liste
        « Employés » à ce moment (même source, ``presence`` ; B-G12), « absent maintenant » s'il
        l'est ; un nombre de lectures fixe, quel que soit le nombre d'intervenants."""
        field = self.fields["worker"]
        bound = self["worker"]
        people = list(field.queryset)
        states = presence.presences(people, self.today, at=self.now)
        days = workday.day_texts(people, self.today)
        receiving = set(Device.objects.filter(user__in=people).values_list("user_id", flat=True))
        chosen = str(bound.value() or "")
        rows = []
        for index, person in enumerate(people):
            employee = employee_of(person)
            rows.append(
                WorkerRow(
                    user=person,
                    state=states[person.pk],
                    photo_url=photos.url(employee),
                    subtitle=employee.job_title or person.get_role_display(),
                    away=person.pk in field.away,
                    checked=str(person.pk) == chosen,
                    input_id=f"{bound.auto_id}_{index}",
                    day=tuple(days[person.pk]),
                    receives=person.pk in receiving,
                    phone=employee.work_phone or person.phone,
                )
            )
        return rows

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("mode") == Mode.DESIGNATED:
            if not cleaned.get("worker"):
                self.add_error("worker", WORKER_NEEDED)
            if cleaned.get("start") is None and "start" not in self.errors:
                self.add_error("start", "Indiquez l'heure de début.")
        return cleaned


class AnswerForm(forms.Form):
    """Réponse de l'intervenant désigné (FR-019) : une fois."""

    optional_fields = ("reason",)

    answer = forms.ChoiceField(
        choices=[("ok", "J'ai pris connaissance"), ("non", "Je ne peux pas")]
    )
    reason = forms.CharField(
        label="Pourquoi",
        required=False,
        max_length=MAX_MESSAGE,
        widget=forms.TextInput(attrs={"maxlength": MAX_MESSAGE}),
    )


class AlertDelayForm(SeenMixin, forms.Form):
    """Délai d'alerte au bureau (FR-021, D-219), réglé par la Direction."""

    alert_delay = forms.IntegerField(
        label="Délai avant l'alerte au bureau (minutes)",
        min_value=MIN_ALERT_DELAY,
        max_value=MAX_ALERT_DELAY,
        help_text=(
            f"Entre {MIN_ALERT_DELAY} et {MAX_ALERT_DELAY} minutes. Il vaut pour les urgences "
            "envoyées ensuite\u00a0; celles déjà envoyées gardent leur délai."
        ),
        error_messages={
            "min_value": f"Choisissez au moins {MIN_ALERT_DELAY} minutes.",
            "max_value": f"Choisissez au plus {MAX_ALERT_DELAY} minutes.",
            "required": "Indiquez un délai en minutes.",
            "invalid": "Indiquez un délai en minutes.",
        },
    )


class SubscribeForm(forms.Form):
    """Abonnement envoyé par le navigateur (``devices.js``) : contrôlé par ``services``."""

    endpoint = forms.CharField(max_length=1000)
    p256dh = forms.CharField(max_length=100)
    auth = forms.CharField(max_length=40)

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            raise ValidationError("Abonnement refusé.")
        return cleaned
