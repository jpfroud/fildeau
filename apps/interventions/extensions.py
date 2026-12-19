"""Points d'extension du planning pour les apps du dessus (spec 004, D-214).

Les notifications et les urgences (app ``notifications``, dernière couche) ont besoin du
planning, mais le planning ne les importe pas (tests/test_boundaries.py) : elles s'inscrivent
ici au démarrage, comme les jours fermés (``closures``) et la garde des congés (``absences``).

- ``planning_changed`` : appelé dans la transaction de chaque enregistrement du planning (cœur
  commun de ``services``, statuts de ``billing.apply``), avec l'état avant et après. Un
  auditeur qui lève fait échouer l'enregistrement : pas de planning sans sa notification.
  ``cause`` dit qu'une urgence est à l'origine du changement (``URGENT``, revue technique R6).
- ``urgent_states`` : état de l'urgence ouverte de chaque intervention (tableau de bord,
  planning, fiches ; FR-023), une lecture par page.
- ``detail_boxes`` : encadrés inscrits sur la fiche du bureau ou du technicien (urgence et
  bouton « Envoyer en urgence ») : les gabarits du planning ne nomment aucune route du dessus.

Sans auditeur ni lecteur inscrit, le planning garde exactement ses règles d'avant (R11).
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from .appointments import Appointment

URGENT = "urgent"


@dataclass(frozen=True)
class PlanningSnapshot:
    """Ce que les notifications comparent : statut, rendez-vous et intervenants affectés."""

    status: str
    appointment: Appointment
    workers: frozenset = field(default_factory=frozenset)

    @classmethod
    def of(cls, intervention, workers: Iterable[int] | None = None) -> PlanningSnapshot:
        if workers is None:
            workers = intervention.assignments.values_list("worker_id", flat=True)
        return cls(intervention.status, Appointment.of(intervention), frozenset(workers))


# (intervention, avant, après, auteur, cause) ; lève pour refuser l'enregistrement.
PlanningListener = Callable[..., None]
_planning_listeners: list[PlanningListener] = []


def register_planning_listener(listener: PlanningListener) -> PlanningListener:
    """Appelée au démarrage par l'app qui notifie (une seule fois par fonction)."""
    if listener not in _planning_listeners:
        _planning_listeners.append(listener)
    return listener


def planning_changed(
    intervention, before: PlanningSnapshot, after: PlanningSnapshot, actor, cause: str = ""
) -> None:
    """Prévient chaque auditeur, dans la transaction de l'enregistrement."""
    if before == after:
        return
    for listener in _planning_listeners:
        listener(intervention, before, after, actor, cause)


@dataclass(frozen=True)
class UrgentState:
    """État lisible d'une urgence ouverte (FR-023) : un texte, jamais une couleur seule.

    ``tone`` : « late » (sans réponse), « refused », « wait » (en attente), « ok » (prise) ;
    ``rank`` : ordre du bloc du tableau de bord (FR-024), sans réponse et refusées d'abord.
    """

    text: str
    tone: str
    rank: int
    dispatch_id: int = 0
    short: str = ""  # sur une barre de la semaine : « Sans réponse », « En attente », « Prise »


# Rang d'une urgente sans envoi : entre celles en attente et celles prises (FR-024).
NO_DISPATCH_RANK = 2
StateReader = Callable[[Iterable], dict]
_state_readers: list[StateReader] = []


def register_urgent_states(reader: StateReader) -> StateReader:
    if reader not in _state_readers:
        _state_readers.append(reader)
    return reader


def urgent_states(interventions: Iterable) -> dict[int, UrgentState]:
    """État de l'urgence ouverte, par identifiant d'intervention ; vide sans lecteur inscrit.

    Chaque lecteur est appelé une fois par page, même quand la page ne montre aucune
    intervention : le nombre de lectures d'une page ne dépend pas de ce qu'elle montre (T023).
    """
    found: dict[int, UrgentState] = {}
    interventions = list(interventions)
    for reader in _state_readers:
        found.update(reader(interventions))
    return found


@dataclass(frozen=True)
class Box:
    """Encadré d'une fiche : gabarit de l'app inscrite et son contexte."""

    template: str
    context: dict = field(default_factory=dict)


BoxMaker = Callable[..., list]
_box_makers: list[BoxMaker] = []


def register_detail_box(maker: BoxMaker) -> BoxMaker:
    if maker not in _box_makers:
        _box_makers.append(maker)
    return maker


def detail_boxes(request, intervention, *, for_field: bool = False) -> list[Box]:
    """Encadrés de la fiche du bureau, ou de celle du technicien (``for_field``)."""
    boxes: list[Box] = []
    for maker in _box_makers:
        boxes.extend(maker(request, intervention, for_field=for_field))
    return boxes


@contextmanager
def use(
    *,
    listeners: Iterable[PlanningListener] = (),
    readers: Iterable[StateReader] = (),
    makers: Iterable[BoxMaker] = (),
) -> Iterator[None]:
    """Remplace les inscriptions le temps d'un bloc : sans argument, le planning seul (tests)."""
    saved = (list(_planning_listeners), list(_state_readers), list(_box_makers))
    _planning_listeners[:], _state_readers[:], _box_makers[:] = (
        list(listeners),
        list(readers),
        list(makers),
    )
    try:
        yield
    finally:
        _planning_listeners[:], _state_readers[:], _box_makers[:] = saved
