"""Notifications des heures (lot F6, spec 015, research.md R8, FR-029 ; lot L6, D-543, FR-041).

Inscrit au démarrage auprès de ``apps/timesheets/notify.py``, la seule porte des heures pour les
notifications (tests/test_boundaries.py, TIMESHEET_DOORS). Une demande de correction prévient
chaque compte actif de la Direction ; la réponse prévient la personne ; jamais l'auteur du geste
(FR-009). À la cloche, le prénom et l'initiale de la personne (pour la Direction) et le jour ;
jamais le message ni la réponse, qui se lisent sur la page. Appelé après la validation :
``services.notify`` crée les lignes dans sa propre transaction.

Les heures changées par le bureau et une semaine rouverte préviennent la personne, une fois par
jour (``services.notify_hours_changed``) ; la notification ouvre la semaine concernée.
"""

from apps.timesheets import notify as hours

from . import services
from .models import Kind


def on_hours_event(request, event: str, actor) -> None:
    day = f"{request.day:%d.%m.%Y}"
    if event == "request":
        services.notify(
            services.direction_accounts(),
            Kind.HOURS_REQUEST,
            actor=actor,
            facts=f" : {services.name_of(request.worker)}, {day}",
        )
    elif event == "answer":
        # Le toucher ouvre la semaine du jour corrigé (constat R42-4).
        services.notify(
            [request.worker],
            Kind.HOURS_ANSWER,
            actor=actor,
            hours_day=request.day,
            facts=f" : {day}",
        )


def on_hours_changed(change, actor) -> None:
    services.notify_hours_changed(change, actor)


def register() -> None:
    hours.register(on_hours_event)
    hours.register_changes(on_hours_changed)
