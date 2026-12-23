"""Ce que le planning sait d'un chantier (lot F5, spec 011, D-225, research.md R1).

Le planning ne connaît pas l'app des chantiers (frontière interventions ← worksites,
tests/test_boundaries.py) : elle inscrit au démarrage un fournisseur qui rend, pour une
période, les étapes sur la ligne de chaque intervenant de leur équipe (``SiteSpan``), les
chiffres et les blocs du tableau de bord du bureau (``OfficeSites``) et ce que l'accueil du
terrain montre en plus (``FieldSites``). Les adresses viennent du fournisseur : aucun gabarit
du planning ne nomme une route des chantiers.

Sans fournisseur inscrit, un fournisseur vide : le planning, le tableau de bord et l'accueil
gardent exactement leurs règles d'avant le lot F5 (FR-025).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta

from .appointments import StepMoment
from .extensions import Box

# États d'un segment de la carte « Étape n sur N » (data-model.md, Step).
DONE, LATE, CURRENT, TODO = "done", "late", "current", "todo"
# Les segments en mots (FR-072, jamais la couleur seule) : singulier, pluriel.
SEGMENT_WORDS = (
    (DONE, "terminée", "terminées"),
    (LATE, "en retard", "en retard"),
    (CURRENT, "en cours", "en cours"),
    (TODO, "à venir", "à venir"),
)
# « À venir » de l'accueil du terrain : les étapes des douze prochains mois.
AHEAD = timedelta(days=366)


@dataclass(frozen=True)
class SiteSpan:
    """Une étape active d'un chantier non annulé, sur la ligne d'un intervenant de son équipe.

    ``start`` et ``end`` sont les dates de l'étape ; les jours qu'elle occupe vraiment se
    calculent au planning (``planning.site_days``, D-271). ``segments`` : un état par étape
    active du chantier, dans l'ordre (``DONE``, ``LATE``, ``CURRENT``, ``TODO``).
    """

    key: int
    worker_id: int
    start: date
    end: date
    worksite: str
    step: str
    number: str
    place: str
    url: str
    position: int
    total: int
    segments: tuple[str, ...] = ()
    late: bool = False
    # Étape terminée (recette R33-10) : ``end`` est alors le jour où elle l'a été, si c'est avant
    # sa fin prévue (``Step.last_day``, D-672) ; la barre s'y arrête, avec une coche.
    done: bool = False
    # Moment de l'étape (spec 024) : « Toute la journée » sans fournisseur ni précision.
    moment: StepMoment = field(default_factory=StepMoment)
    # L'intervenant (compte) de la ligne, lu avec l'étape : repères du mois et du jour.
    worker: object = field(default=None, compare=False, repr=False)

    @property
    def label(self) -> str:
        """« Villa Les Pins – Gros œuvre » : le chantier, puis l'étape."""
        return f"{self.worksite} – {self.step}"

    @property
    def title(self) -> str:
        """« Chantier Villa Les Pins – Gros œuvre » (FR-020)."""
        return f"Chantier {self.label}"

    @property
    def rank(self) -> str:
        """« Étape 2 sur 3 » (s1-07)."""
        return f"Étape {self.position} sur {self.total}"

    @property
    def segments_text(self) -> str:
        """Les segments pour les lecteurs d'écran : « 1 terminée, 1 en cours, 1 à venir »."""
        counts = {state: self.segments.count(state) for state, _one, _many in SEGMENT_WORDS}
        return ", ".join(
            f"{counts[state]} {one if counts[state] == 1 else many}"
            for state, one, many in SEGMENT_WORDS
            if counts[state]
        )


@dataclass(frozen=True)
class OfficeSites:
    """Tableau de bord et « À facturer » du bureau (D-220, US6, US7). Sans fournisseur, aucun
    bloc : le tableau de bord garde ses cadres « Bientôt »."""

    running: int = 0  # chantiers « En cours » (retards compris)
    running_url: str = ""  # liste des chantiers filtrée sur « En cours »
    to_invoice: int = 0  # chantiers terminés sans référence de facture
    late: int = 0  # chantiers en retard (accueil du téléphone, R23-4)
    deadlines_url: str = ""  # toutes les échéances
    deadlines_box: Box | None = None  # « Échéances chantiers » (colonne de droite)
    running_box: Box | None = None  # « Chantiers en cours (n) » (rangée du bas)
    invoice_box: Box | None = None  # « Chantiers terminés (n) » en tête de « À facturer »

    @property
    def active(self) -> bool:
        """Vrai dès qu'une app des chantiers est inscrite (ses compteurs remplacent les autres)."""
        return bool(self.running_url)


@dataclass(frozen=True)
class FieldSites:
    """Accueil du terrain : ses étapes d'aujourd'hui à ``AHEAD`` (« Aujourd'hui », « À venir »,
    compteur « Chantier ») et ses étapes en retard (« Pas encore terminées », D-272)."""

    list_url: str = ""
    ahead: tuple[SiteSpan, ...] = field(default_factory=tuple)
    late: tuple[SiteSpan, ...] = field(default_factory=tuple)


class EmptyProvider:
    """Sans app des chantiers : aucune étape, aucun chiffre, aucun bloc."""

    def spans(self, start: date, end: date, *, worker=None, today: date) -> list[SiteSpan]:
        return []

    def office(self, today: date, *, boxes: bool = True) -> OfficeSites:
        return OfficeSites()

    def field(self, user, today: date) -> FieldSites:
        return FieldSites()


EMPTY = EmptyProvider()
_providers: list = []


def register(found) -> object:
    """Appelée au démarrage par l'app des chantiers (un seul fournisseur)."""
    if found not in _providers:
        _providers[:] = [found]
    return found


def provider():
    """Le fournisseur inscrit, sinon le fournisseur vide."""
    return _providers[0] if _providers else EMPTY


@contextmanager
def use(found=None) -> Iterator[None]:
    """Remplace le fournisseur le temps d'un bloc ; sans argument, aucun chantier (tests)."""
    saved = list(_providers)
    _providers[:] = [found] if found is not None else []
    try:
        yield
    finally:
        _providers[:] = saved
