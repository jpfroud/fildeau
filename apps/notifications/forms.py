"""Formulaires des notifications et des urgences (spec 004) : envoi, réponse, délai, appareil."""

from datetime import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.interventions.models import duration_label

from .models import (
    DEFAULT_DURATION,
    DURATIONS,
    MAX_ALERT_DELAY,
    MAX_MESSAGE,
    MIN_ALERT_DELAY,
    Mode,
)
from .urgent import available_workers, round_down

WORKER_NEEDED = "Choisissez l'intervenant qui reçoit l'urgence."
MODE_LABELS = {
    Mode.DESIGNATED: "Un intervenant choisi",
    Mode.TEAM: "Proposer à l'équipe : le premier qui répond la prend",
}


class WorkerField(forms.ModelChoiceField):
    """Choix en rangées (maquette du bureau) ; « absent maintenant » s'il l'est."""

    def __init__(self, *args, away=frozenset(), **kwargs):
        self.away = away
        super().__init__(*args, **kwargs)

    def label_from_instance(self, worker):
        note = " (absent maintenant)" if worker.pk in self.away else ""
        return f"{worker.display_name}{note}"


class DispatchForm(forms.Form):
    """Envoi d'une urgence (FR-015 à FR-017) : à un intervenant, ou proposée à l'équipe."""

    mode = forms.ChoiceField(
        label="Envoyer à",
        choices=list(MODE_LABELS.items()),
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        initial=Mode.DESIGNATED,
    )
    worker = WorkerField(
        label="Intervenant",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.RadioSelect(attrs={"class": "radios urg-workers"}),
        empty_label=None,
        error_messages={"invalid_choice": WORKER_NEEDED},
    )
    start = forms.TimeField(
        label="Heure de début, aujourd'hui",
        required=False,
        widget=forms.TimeInput(attrs={"type": "time", "step": 300}, format="%H:%M"),
        help_text="Arrondie aux 5 minutes inférieures ; pour un envoi à un intervenant.",
    )
    duration = forms.TypedChoiceField(
        label="Durée estimée",
        coerce=int,
        choices=[(minutes, duration_label(minutes)) for minutes in DURATIONS],
        initial=DEFAULT_DURATION,
    )
    message = forms.CharField(
        label="Message (facultatif)",
        required=False,
        max_length=MAX_MESSAGE,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": MAX_MESSAGE}),
        help_text="Court : il s'affiche sur la fiche de l'urgence, jamais sur l'écran verrouillé.",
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
        available = {person.pk for person in available_workers(now)}
        people = get_user_model().objects.filter(is_active=True, is_field_worker=True)
        field = self.fields["worker"]
        field.queryset = people.order_by("last_name", "first_name", "username")
        field.away = frozenset(person.pk for person in field.queryset if person.pk not in available)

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

    answer = forms.ChoiceField(
        choices=[("ok", "J'ai pris connaissance"), ("non", "Je ne peux pas")]
    )
    reason = forms.CharField(
        label="Pourquoi (facultatif)",
        required=False,
        max_length=MAX_MESSAGE,
        widget=forms.TextInput(attrs={"maxlength": MAX_MESSAGE}),
    )


class AlertDelayForm(forms.Form):
    """Délai d'alerte au bureau (FR-021, D-219), réglé par la Direction."""

    alert_delay = forms.IntegerField(
        label="Délai avant l'alerte au bureau (minutes)",
        min_value=MIN_ALERT_DELAY,
        max_value=MAX_ALERT_DELAY,
        help_text=(
            f"Entre {MIN_ALERT_DELAY} et {MAX_ALERT_DELAY} minutes. Il vaut pour les urgences "
            "envoyées ensuite ; celles déjà envoyées gardent leur délai."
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
