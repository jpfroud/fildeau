"""Règles pures des chantiers : état, avancement, retard, segments et libellés (data-model.md).

Un seul juge (revue du plan, R4) : la liste, ses filtres, les compteurs, les blocs, la fiche,
le planning et les cartes du terrain lisent l'état et le retard ici. Rien n'est stocké : tout
se calcule des étapes actives d'un chantier et du jour (à Zurich). La prise des retards à
notifier (``late``) choisit ses étapes en SQL ; un test de parité la compare à
``step_state``.
"""

from dataclasses import dataclass
from datetime import date

from django.utils.text import capfirst

from apps.core.templatetags.texts import period_text
from apps.interventions.sites import CURRENT, DONE, LATE, TODO

# État d'un chantier (FR-004, D-224).
PREPARATION = "preparation"
RUNNING = "running"
FINISHED = "finished"
INVOICED = "invoiced"
CANCELLED = "cancelled"
STATES = (PREPARATION, RUNNING, FINISHED, INVOICED, CANCELLED)

OFFICE_LABELS = {
    PREPARATION: "En préparation",
    RUNNING: "En cours",
    FINISHED: "Terminé",
    INVOICED: "Facturé",
    CANCELLED: "Annulé",
}
# Le terrain ne lit jamais l'état de facturation (D-221) : un chantier facturé y est « Terminé ».
FIELD_LABELS = {**OFFICE_LABELS, INVOICED: OFFICE_LABELS[FINISHED]}

# État d'une étape (data-model.md, Step) : mêmes valeurs que les segments de la carte. « Annulée » :
# une étape non terminée d'un chantier annulé, sur sa fiche seulement (R35-5).
STEP_LABELS = {
    DONE: "Terminée",
    LATE: "En retard",
    CURRENT: "En cours",
    TODO: "À venir",
    CANCELLED: "Annulée",
}
LATE_LABEL = "En retard"
NO_DATES = "Dates à fixer"


def worksite_state(
    *,
    cancelled: bool,
    invoiced: bool,
    steps_total: int,
    steps_done: int,
    first_day: date | None,
    today: date,
) -> str:
    """Annulé ; sinon Terminé (Facturé avec sa référence) quand toutes ses étapes, au moins une,
    sont terminées ; sinon En cours si une étape est terminée ou a commencé ; sinon En
    préparation (FR-004)."""
    if cancelled:
        return CANCELLED
    if steps_total and steps_done == steps_total:
        return INVOICED if invoiced else FINISHED
    if steps_done or (first_day is not None and first_day <= today):
        return RUNNING
    return PREPARATION


def step_state(
    *, done: bool, start_date: date, end_date: date, today: date, cancelled: bool = False
) -> str:
    """Terminée ; sinon Annulée avec son chantier, où rien n'est plus en retard (R35-5) ; sinon
    En retard dès le lendemain de sa fin (D-223) ; sinon En cours si elle a commencé ; sinon À
    venir."""
    if done:
        return DONE
    if cancelled:
        return CANCELLED
    if end_date < today:
        return LATE
    if start_date <= today:
        return CURRENT
    return TODO


def progress(steps_done: int, steps_total: int) -> int:
    """Pourcentage entier des étapes terminées, arrondi vers le bas ; 0 sans étape (FR-007)."""
    return steps_done * 100 // steps_total if steps_total else 0


def dates_text(first_day: date | None, last_day: date | None) -> str:
    """« Du 14.12.2026 au 22.01.2027 », « Le 14.12.2026 » (D-393) ; sans étape : « Dates à
    fixer » (FR-003)."""
    if first_day is None or last_day is None:
        return NO_DATES
    return capfirst(period_text(first_day, last_day))


def step_dates(start_date: date, end_date: date) -> str:
    """« Du 14.12.2026 au 18.12.2026 » pour une étape ; un seul jour : « Le 14.12.2026 »."""
    return capfirst(period_text(start_date, end_date))


def step_span(start_date: date, end_date: date) -> str:
    """« 16.11 – 24.11.2026 » : la période d'une étape sur une seule ligne, même au téléphone
    (détail de s1-10) ; deux années, à deux chiffres pour tenir sur la même ligne à 390 px :
    « 28.12.26 – 08.01.27 » ; un jour : « 14.12.2026 ».
    Espaces insécables autour du tiret ; ``step_dates`` reste la phrase des lecteurs d'écran."""
    if start_date == end_date:
        return f"{start_date:%d.%m.%Y}"
    if start_date.year != end_date.year:
        return f"{start_date:%d.%m.%y}\u00a0–\u00a0{end_date:%d.%m.%y}"
    return f"{start_date:%d.%m}\u00a0–\u00a0{end_date:%d.%m.%Y}"


@dataclass(frozen=True)
class Summary:
    """État d'un chantier lu d'une ligne de ``Worksite.objects.with_progress(today)``."""

    state: str
    progress: int
    late: bool
    steps_total: int
    steps_done: int
    first_day: date | None
    last_day: date | None
    next_end: date | None

    @property
    def office_label(self) -> str:
        return OFFICE_LABELS[self.state]

    @property
    def field_label(self) -> str:
        return FIELD_LABELS[self.state]

    @property
    def dates(self) -> str:
        return dates_text(self.first_day, self.last_day)

    @property
    def is_active(self) -> bool:
        """Ni terminé, ni facturé, ni annulé."""
        return self.state in (PREPARATION, RUNNING)


def summary(worksite, today: date) -> Summary:
    """Résumé d'un chantier annoté par ``with_progress(today)`` (une seule requête pour une
    liste) : le retard ne compte que sur un chantier en cours (ni annulé ni terminé)."""
    state = worksite_state(
        cancelled=worksite.cancelled_at is not None,
        invoiced=bool(worksite.invoice_reference),
        steps_total=worksite.steps_total,
        steps_done=worksite.steps_done,
        first_day=worksite.first_day,
        today=today,
    )
    return Summary(
        state=state,
        progress=progress(worksite.steps_done, worksite.steps_total),
        late=state == RUNNING and worksite.steps_late > 0,
        steps_total=worksite.steps_total,
        steps_done=worksite.steps_done,
        first_day=worksite.first_day,
        last_day=worksite.last_day,
        next_end=worksite.next_end,
    )


def ordered(steps) -> list:
    """Étapes actives dans l'ordre du chantier : début, fin, puis création (FR-005)."""
    return sorted(
        (step for step in steps if step.removed_at is None),
        key=lambda step: (step.start_date, step.end_date, step.pk),
    )


def segments(steps, today: date) -> tuple[str, ...]:
    """Un segment par étape active, dans l'ordre : son état (carte « Étape n sur N »)."""
    return tuple(
        step_state(
            done=step.done_at is not None,
            start_date=step.start_date,
            end_date=step.end_date,
            today=today,
        )
        for step in ordered(steps)
    )


def positions(steps) -> dict[int, tuple[int, int]]:
    """Rang et nombre des étapes actives : ``{pk: (n, N)}`` (« Étape n sur N »)."""
    found = ordered(steps)
    return {step.pk: (index, len(found)) for index, step in enumerate(found, start=1)}


# Filtres de la liste (``?etat=``, contracts/routes.md) : libellé et états retenus. Le terrain
# n'a pas « Annulés » : il ne voit jamais un chantier annulé (FR-010).
FILTERS = {
    "actifs": ("Actifs", frozenset({PREPARATION, RUNNING})),
    "en-cours": ("En cours", frozenset({RUNNING})),
    "preparation": ("En préparation", frozenset({PREPARATION})),
    "termines": ("Terminés", frozenset({FINISHED, INVOICED})),
    "annules": ("Annulés", frozenset({CANCELLED})),
    "tous": ("Tous", frozenset(STATES)),
}
DEFAULT_FILTER = "actifs"
OFFICE_FILTERS = tuple(FILTERS)
FIELD_FILTERS = tuple(name for name in FILTERS if name != "annules")
