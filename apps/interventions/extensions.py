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
- ``file_tiles`` : fichiers rangés ailleurs (rubrique « Documents », lot F8) que la personne
  peut ouvrir, montrés avec ceux de l'intervention : au téléphone dans la carte « Documents /
  Photos » de s1-08, au bureau sous « Pièces jointes » avec le geste d'ajout (revue, R4).
- ``suggested_workers`` : intervenants proposés quand le bureau planifie une demande qui n'en a
  aucun (intervenants habituels d'un entretien périodique, spécification 014, research.md R6).
- ``field_actions`` : liens ajoutés au menu « Saisies de l'intervention » de la fiche du
  terrain, juste après « Matériel », quand l'intervention est ouverte (« J'ai pris au dépôt »,
  lot F9, contracts/routes.md).
- ``material_removed`` : appelé par ``fieldwork.remove_material`` dans sa transaction, après que
  la ligne est marquée retirée ; un auditeur qui lève fait échouer le retrait (le dépôt annule
  ainsi la prise de cette ligne, lot F9, research.md R4).
- ``line_origins`` : d'où viennent des lignes de matériel (le dépôt), pour « Retirer » de l'écran
  « Matériel » : ce que la question annonce, ou pourquoi la ligne ne s'y retire plus (D-689).
- ``meeting_changed`` : appelé dans la transaction de chaque enregistrement d'un rendez-vous
  simple (création, modification, retrait ; spécification 025, R7), avec ses jours, son moment
  et ses personnes avant et après ; un auditeur qui lève fait échouer l'enregistrement.
- ``presences`` : état du jour de chaque employé (D-181), pour le point vert de sa ligne au
  tableau de bord (s1-13, lot L8), une lecture par page.
- ``email_order`` : commande arrivée par un e-mail sans pièce jointe, que les bons reçus gardent ;
  avec les entretiens, ``expecting_order`` dit de qui on attend encore un bon (D-778).

Sans auditeur ni lecteur inscrit, le planning garde exactement ses règles d'avant (R11).
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime

from django.utils.html import format_html_join
from django.utils.safestring import SafeString

from .appointments import Appointment
from .models import Kind

URGENT = "urgent"
# Travail déjà fait, noté après coup (spéc. 023, D-461) : planifié puis terminé dans le même
# envoi, sans prévenir personne.
ALREADY_DONE = "already-done"


@dataclass(frozen=True)
class PlanningSnapshot:
    """Ce que les notifications comparent : statut, rendez-vous et intervenants affectés, et le
    lieu écrit (``place``) quand la demande en change (constat R27-2, D-622) ; vide sinon."""

    status: str
    appointment: Appointment
    workers: frozenset = field(default_factory=frozenset)
    place: str = ""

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


# Deux lignes de plus par bloc du tableau de bord quand l'écran a la hauteur (décision 30 de la
# recette finale, look-c n° 11) : chaque bloc les lit avec les autres et les marque ; la feuille
# de style ne les montre qu'au bureau, sur un écran assez haut (classe ``dash-more``).
MORE_ROWS = 2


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


HomeBoxMaker = Callable[..., list]
_home_box_makers: list[HomeBoxMaker] = []


def register_home_box(maker: HomeBoxMaker) -> HomeBoxMaker:
    """Encadrés en haut du tableau de bord du bureau, par une app du dessus (« À faire pour
    démarrer », V16, D-532) ; chaque fabricant choisit qui les voit."""
    if maker not in _home_box_makers:
        _home_box_makers.append(maker)
    return maker


def home_boxes(request) -> list[Box]:
    boxes: list[Box] = []
    for maker in _home_box_makers:
        boxes.extend(maker(request))
    return boxes


@dataclass(frozen=True)
class Tile:
    """Fichier rangé par une app du dessus (titre, nature, adresse, icône), ou geste sur ces
    fichiers (``is_action`` : « Ajouter un document », au bureau seulement)."""

    title: str
    nature: str
    url: str
    icon: str
    is_action: bool = False


TileMaker = Callable[..., list]
_tile_makers: list[TileMaker] = []


def register_file_tiles(maker: TileMaker) -> TileMaker:
    if maker not in _tile_makers:
        _tile_makers.append(maker)
    return maker


def file_tiles(request, intervention, *, for_field: bool = False) -> list[Tile]:
    """Fichiers rangés ailleurs que la personne peut ouvrir, pour la fiche de l'intervention
    (bureau, ou technicien avec ``for_field``) ; vide sans app inscrite."""
    tiles: list[Tile] = []
    for maker in _tile_makers:
        tiles.extend(maker(request, intervention, for_field=for_field))
    return tiles


# (intervention) -> comptes proposés ; un lecteur rend tout de suite une liste vide pour une
# demande qui ne le concerne pas (aucune lecture de plus sur la planification de la V1).
WorkerReader = Callable[..., list]
_worker_readers: list[WorkerReader] = []


def register_suggested_workers(reader: WorkerReader) -> WorkerReader:
    if reader not in _worker_readers:
        _worker_readers.append(reader)
    return reader


def suggested_workers(intervention) -> list:
    """Comptes proposés par les apps inscrites, sans doublon ; vide sans lecteur."""
    found: dict[int, object] = {}
    for reader in _worker_readers:
        for worker in reader(intervention):
            found.setdefault(worker.pk, worker)
    return list(found.values())


# (personnes, premier jour, dernier jour) -> congés acceptés de celles qui n'interviennent pas sur
# le terrain (bureau, Direction), en (personne, début, fin, période, nature) : l'app des employés
# les lit ; leur ligne de la semaine, les alertes d'un rendez-vous et « Absences » les montrent.
# Un intervenant a déjà son absence « Congé » au planning. Aucune lecture sans personne.
OfficeLeaveReader = Callable[..., list]
_office_leave_readers: list[OfficeLeaveReader] = []


def register_office_leaves(reader: OfficeLeaveReader) -> OfficeLeaveReader:
    if reader not in _office_leave_readers:
        _office_leave_readers.append(reader)
    return reader


def office_leaves(ids, start, end) -> list[tuple]:
    ids = list(ids)
    if not ids:
        return []
    return [leave for reader in _office_leave_readers for leave in reader(ids, start, end)]


@dataclass(frozen=True)
class FieldAction:
    """Lien d'une app du dessus dans le menu « Saisies de l'intervention » du terrain : texte,
    adresse (déjà calculée, sans lecture de plus) et classe de l'icône."""

    label: str
    url: str
    icon: str = ""


ActionMaker = Callable[..., list]
_action_makers: list[ActionMaker] = []


def register_field_action(maker: ActionMaker) -> ActionMaker:
    if maker not in _action_makers:
        _action_makers.append(maker)
    return maker


def field_actions(request, intervention) -> list[FieldAction]:
    """Liens des apps inscrites pour la fiche du terrain d'une intervention ouverte ; vide sans
    app inscrite. L'appelant ne le demande que pour une intervention ouverte."""
    actions: list[FieldAction] = []
    for maker in _action_makers:
        actions.extend(maker(request, intervention))
    return actions


# (ligne, auteur) ; lève pour refuser le retrait (rien n'est retiré).
MaterialListener = Callable[..., None]
_material_listeners: list[MaterialListener] = []


# « À facturer » (lot F13, revue RV7) : une note par intervention et un en-tête, rendus par une
# app du dessus (bexio) ; muets sans inscription. Le rendu demande les droits de la personne
# connectée à l'app qui les fournit.
NoteMaker = Callable[..., SafeString]
_invoice_notes: list[NoteMaker] = []
_invoice_headers: list[NoteMaker] = []


def register_invoice_notes(maker: NoteMaker) -> NoteMaker:
    if maker not in _invoice_notes:
        _invoice_notes.append(maker)
    return maker


def invoice_notes(request, intervention, part: str = "below") -> SafeString:
    """Notes des apps du dessus, déjà échappées par leurs gabarits ; rien sans inscription.
    ``part`` : « below », sous la ligne d'« À facturer » ; « action », à côté de son bouton
    « Facturer » (R21-7) ; « sheet », sur la fiche et sur « État et facturation » (R21-1)."""
    notes = ((maker(request, intervention=intervention, part=part),) for maker in _invoice_notes)
    return format_html_join("", "{}", notes)


def register_invoice_header(maker: NoteMaker) -> NoteMaker:
    if maker not in _invoice_headers:
        _invoice_headers.append(maker)
    return maker


def invoice_header(request) -> SafeString:
    return format_html_join("", "{}", ((maker(request),) for maker in _invoice_headers))


def register_material_listener(listener: MaterialListener) -> MaterialListener:
    if listener not in _material_listeners:
        _material_listeners.append(listener)
    return listener


def material_removed(line, actor) -> None:
    """Prévient chaque auditeur, dans la transaction du retrait de la ligne par son auteur."""
    for listener in _material_listeners:
        listener(line, actor)


@dataclass(frozen=True)
class LineOrigin:
    """Ce que l'app d'où vient une ligne de matériel dit de son retrait (R50-5, D-689) :
    ``asks`` s'ajoute à la question de « Retirer » ; ``kept`` remplace ce bouton par la raison ;
    ``done`` est le message d'une ligne déjà retirée."""

    asks: str = ""
    kept: str = ""
    done: str = ""


# (identifiants de lignes) -> {identifiant: LineOrigin}, en une lecture.
OriginReader = Callable[..., dict]
_origin_readers: list[OriginReader] = []


def register_line_origins(reader: OriginReader) -> OriginReader:
    if reader not in _origin_readers:
        _origin_readers.append(reader)
    return reader


def line_origins(ids: Iterable[int]) -> dict[int, LineOrigin]:
    """Par identifiant de ligne ; rien pour une ligne écrite à la main, ni sans app inscrite."""
    ids = list(ids)
    found: dict[int, LineOrigin] = {}
    for reader in _origin_readers if ids else []:
        found.update(reader(ids))
    return found


# Travail sur le terrain (constat R16-4, D-645) : « Démarrer », des heures notées ou la visite
# enregistrée, par la personne connectée ; l'app des urgences y lit la réponse de l'intervenant
# désigné. Muet sans inscription.
FieldListener = Callable[..., None]
_field_listeners: list[FieldListener] = []


def register_field_listener(listener: FieldListener) -> FieldListener:
    if listener not in _field_listeners:
        _field_listeners.append(listener)
    return listener


def field_worked(intervention, actor) -> None:
    """Prévient chaque auditeur, dans la transaction du geste (intervention verrouillée)."""
    for listener in _field_listeners:
        listener(intervention, actor)


@dataclass(frozen=True)
class MeetingSnapshot:
    """Ce que les notifications comparent d'un rendez-vous simple : jours, moment, personnes et
    lieu (D-600). Vide avant la création et après le retrait. Le titre ne compte pas dans la
    comparaison : il est gardé pour la cloche de qui est ôté (D-625)."""

    span: Appointment = field(default_factory=Appointment)
    people: frozenset = field(default_factory=frozenset)
    place: str = ""
    title: str = field(default="", compare=False)


# (rendez-vous, avant, après, auteur) ; lève pour refuser l'enregistrement.
MeetingListener = Callable[..., None]
_meeting_listeners: list[MeetingListener] = []


def register_meeting_listener(listener: MeetingListener) -> MeetingListener:
    if listener not in _meeting_listeners:
        _meeting_listeners.append(listener)
    return listener


def meeting_changed(meeting, before: MeetingSnapshot, after: MeetingSnapshot, actor) -> None:
    """Prévient chaque auditeur, dans la transaction de l'enregistrement du rendez-vous."""
    if before == after:
        return
    for listener in _meeting_listeners:
        listener(meeting, before, after, actor)


# (comptes, jour) -> état du jour (``label``, ``tone``) par identifiant de compte, en un nombre
# fixe de requêtes, quel que soit le nombre de comptes.
PresenceReader = Callable[..., dict]
_presence_readers: list[PresenceReader] = []


def register_presences(reader: PresenceReader) -> PresenceReader:
    if reader not in _presence_readers:
        _presence_readers.append(reader)
    return reader


def presences(workers: Iterable, day, *, at=None) -> dict[int, object]:
    """État du jour de chaque employé (du moment ``at``, s'il est donné) ; vide sans lecteur
    inscrit. Un sous-traitant n'en a pas : l'application ne sait pas quand il travaille."""
    employees = [worker for worker in workers if not worker.is_subcontractor]
    found: dict[int, object] = {}
    for reader in _presence_readers:
        found.update(reader(employees, day, at=at))
    return found


@dataclass(frozen=True)
class EmailOrder:
    """Commande arrivée par un e-mail sans pièce jointe : l'heure de l'e-mail et sa page."""

    at: datetime
    url: str


# (identifiants des interventions commandées ainsi, en sous-requête ; commande d'une intervention)
EmailOrders = tuple[Callable[[], object], Callable[..., EmailOrder | None]]
_email_orders: list[EmailOrders] = []


def register_email_orders(ordered: Callable[[], object], of: Callable[..., EmailOrder | None]):
    if (ordered, of) not in _email_orders:
        _email_orders.append((ordered, of))


def expecting_order(queryset):
    """Celles dont le bon doit encore arriver (R08-3, R06-7, D-778) : ni un entretien, qui n'en a
    jamais, ni une commande arrivée par un e-mail sans pièce jointe."""
    queryset = queryset.exclude(kind=Kind.ENTRETIEN)
    for ordered, _ in _email_orders:
        queryset = queryset.exclude(pk__in=ordered())
    return queryset


def email_order(intervention) -> EmailOrder | None:
    return next((order for _, of in _email_orders if (order := of(intervention))), None)


@contextmanager
def use(
    *,
    listeners: Iterable[PlanningListener] = (),
    readers: Iterable[StateReader] = (),
    makers: Iterable[BoxMaker] = (),
    tiles: Iterable[TileMaker] = (),
    workers: Iterable[WorkerReader] = (),
    actions: Iterable[ActionMaker] = (),
    material_listeners: Iterable[MaterialListener] = (),
    meeting_listeners: Iterable[MeetingListener] = (),
    field_listeners: Iterable[FieldListener] = (),
    presence_readers: Iterable[PresenceReader] = (),
    origin_readers: Iterable[OriginReader] = (),
) -> Iterator[None]:
    """Remplace les inscriptions le temps d'un bloc : sans argument, le planning seul (tests)."""
    registries = (
        _planning_listeners,
        _state_readers,
        _box_makers,
        _tile_makers,
        _worker_readers,
        _action_makers,
        _material_listeners,
        _meeting_listeners,
        _field_listeners,
        _presence_readers,
        _origin_readers,
    )
    saved = [list(registry) for registry in registries]
    replacements = (
        listeners,
        readers,
        makers,
        tiles,
        workers,
        actions,
        material_listeners,
        meeting_listeners,
        field_listeners,
        presence_readers,
        origin_readers,
    )
    for registry, replacement in zip(registries, replacements, strict=True):
        registry[:] = list(replacement)
    try:
        yield
    finally:
        for registry, previous in zip(registries, saved, strict=True):
            registry[:] = previous
