"""Porte des messages d'équipe des chantiers (spec 024, D-499 ; contracts/crew-notify.md,
research.md R9 à R11).

Les services relèvent, sous le verrou du chantier, l'état des étapes qu'ils touchent ; un
enregistrement (``record``) réunit les relevés d'un geste et, à la validation, donne aux
auditeurs un changement par personne et par chantier. Les notifications (dernière couche)
s'inscrivent au démarrage par ``register`` : cette app ne les importe pas
(tests/test_boundaries.py, WORKSITE_DOORS).

Ordre des appels (revue technique, RV2, RV3) ::

    with record(actor):            # la vue (« Nouveau chantier »), ou le service s'il est seul
        with watch(step):          # service : état d'avant à l'entrée
            ...                    # le geste ; à la sortie, état d'après -> relevé confié
        added(step)                # relevé confié à transaction.on_commit
    # sortie sans erreur : envoi groupé confié à transaction.on_commit, en dernier
    # validation : les relevés (ordre d'inscription), puis l'envoi -> auditeurs
    # point de sauvegarde défait : ses relevés partent avec lui ; enregistrement défait : rien
"""

import logging
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import date

from django.db import transaction
from django.utils import timezone

from .models import Step

logger = logging.getLogger(__name__)
# Moment d'une étape revenue à toute la journée, dans le texte d'« Étape déplacée ».
ALL_DAY = "toute la journée"

# Du plus fort au moins fort (FR-016) : une personne reçoit le type le plus fort.
KINDS = ("site_cancelled", "site_restored", "crew_removed", "crew_added", "crew_moved")
# Mot de chaque changement, quand la cloche en dit plusieurs.
WORDS = {
    "site_cancelled": "annulé",
    "site_restored": "réactivé",
    "crew_removed": "retrait",
    "crew_added": "ajout",
    "crew_moved": "déplacée",
}

_listeners: list[Callable] = []
_current: ContextVar = ContextVar("worksites_crew_record", default=None)


def register(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(changes, actor)`` ; une seule fois par fonction."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


@dataclass(frozen=True)
class Seen:
    """État d'une étape à un instant du geste : ce que les messages en disent."""

    pk: int
    rank: int
    label: str
    team: frozenset
    start: date
    end: date
    moment: object
    done: bool
    removed: bool
    # Revenue à « Toute la journée » par ce geste : seul cas où le message l'écrit
    # (contracts/crew-notify.md ; revue GStack, passe 2).
    back_to_day: bool = False

    @property
    def when(self) -> tuple:
        return (self.start, self.end, self.moment)


@dataclass(frozen=True)
class CrewChange:
    """Ce qu'un enregistrement change pour une personne d'un chantier (data-model.md) :
    ``facts``, les étapes concernées ; ``short``, leur nombre (cloche trop longue, RV6)."""

    person_id: int
    worksite: object
    kind: str
    facts: str
    short: str


@dataclass
class _Record:
    actor: object
    today: date
    # (personne, chantier, type, étape) -> état décrit ; un seul par étape et par type.
    items: dict = field(default_factory=dict)
    sites: dict = field(default_factory=dict)

    def _add(self, person: int, worksite, kind: str, seen: Seen) -> None:
        self.sites[worksite.pk] = worksite
        self.items[(person, worksite.pk, kind, seen.pk)] = seen

    def note(self, worksite, before: Seen | None, after: Seen | None) -> None:
        """Transitions d'une étape (R10) ; rien pour une étape terminée au moment du geste, ni
        pour une étape finie avant aujourd'hui avant comme après."""
        if (before and before.done) or (after and after.done):
            return
        if after is not None and after.removed:
            after = None
        if self._past(before) and self._past(after):
            return
        old = before.team if before else frozenset()
        new = after.team if after else frozenset()
        for person in new - old:
            self._add(person, worksite, "crew_added", after)
        for person in old - new:
            self._add(person, worksite, "crew_removed", before)
        if before is not None and after is not None and before.when != after.when:
            back = after.moment.all_day and not before.moment.all_day
            moved = replace(after, back_to_day=True) if back else after
            for person in old & new:
                self._add(person, worksite, "crew_moved", moved)

    def event(self, worksite, kind: str, steps: list[Seen]) -> None:
        """Chantier annulé ou réactivé : l'équipe de chaque étape active."""
        for seen in steps:
            if seen.done or self._past(seen):
                continue
            for person in seen.team:
                self._add(person, worksite, kind, seen)

    def _past(self, seen: Seen | None) -> bool:
        return seen is None or seen.end < self.today

    def changes(self) -> list[CrewChange]:
        grouped: dict = {}
        for (person, site, kind, _), seen in self.items.items():
            if person == getattr(self.actor, "pk", None):
                continue
            grouped.setdefault((person, site), {}).setdefault(kind, []).append(seen)
        found = []
        for (person, site), kinds in sorted(grouped.items()):
            ordered = [kind for kind in KINDS if kind in kinds]
            found.append(
                CrewChange(
                    person_id=person,
                    worksite=self.sites[site],
                    kind=ordered[0],
                    facts=_facts(ordered, kinds, len(ordered) > 1),
                    short=_short(ordered, kinds, len(ordered) > 1),
                )
            )
        return found


def _dates(start: date, end: date) -> str:
    """« le 14.12.2026 », « du 14.12 au 18.12.2026 », « du 28.12.2026 au 05.01.2027 »."""
    if start == end:
        return f"le {start:%d.%m.%Y}"
    first = f"{start:%d.%m}" if start.year == end.year else f"{start:%d.%m.%Y}"
    return f"du {first} au {end:%d.%m.%Y}"


def _ranks(steps: list[Seen]) -> str:
    """« étape 2 », « étapes 2 et 3 », « étapes 1, 2 et 3 »."""
    ranks = [str(seen.rank) for seen in sorted(steps, key=lambda seen: seen.rank)]
    if len(ranks) == 1:
        return f"étape {ranks[0]}"
    return f"étapes {', '.join(ranks[:-1])} et {ranks[-1]}"


def _step(kind: str, seen: Seen) -> str:
    text = f"étape {seen.rank} « {seen.label} »"
    if kind == "crew_removed":
        return text
    text = f"{text}, {_dates(seen.start, seen.end)}"
    sentence = getattr(seen.moment, "in_a_sentence", "")
    if seen.back_to_day:
        # Revenue à toute la journée : le dire, sinon l'équipe ne voit pas ce qui a changé ;
        # une étape restée à toute la journée ne dit que ses dates.
        sentence = ALL_DAY
    return f"{text}, {sentence}" if sentence else text


def _facts(ordered: list[str], kinds: dict, worded: bool) -> str:
    parts = []
    for kind in ordered:
        steps = sorted(kinds[kind], key=lambda seen: seen.rank)
        if kind == "site_cancelled":
            text = _ranks(steps)
        else:
            text = " ; ".join(_step(kind, seen) for seen in steps)
        parts.append(f"{WORDS[kind]} : {text}" if worded else text)
    return " ; ".join(parts)


def _short(ordered: list[str], kinds: dict, worded: bool) -> str:
    parts = []
    for kind in ordered:
        count = len(kinds[kind])
        text = f"{count} étape{'s' if count > 1 else ''}"
        parts.append(f"{WORDS[kind]} : {text}" if worded else text)
    return " ; ".join(parts)


def _send(rec: _Record) -> None:
    """Prévient chaque auditeur ; ne lève jamais : l'enregistrement est déjà validé, une erreur
    est journalisée (son type seulement)."""
    try:
        changes = rec.changes()
    except Exception as error:  # l'enregistrement est validé : ne rien propager
        logger.error("messages d'équipe non composés (%s)", type(error).__name__)
        return
    if not changes:
        return
    for listener in list(_listeners):
        try:
            listener(changes, rec.actor)
        except Exception as error:  # l'enregistrement est validé : ne rien propager
            logger.error("message d'équipe non créé (%s)", type(error).__name__)


@contextmanager
def record(actor):
    """Un enregistrement : imbriqué, rejoint celui du dessus ; à la sortie sans erreur, confie
    l'envoi groupé à ``transaction.on_commit`` après les relevés ; sur erreur, rien."""
    rec = _current.get()
    if rec is not None:
        yield rec
        return
    rec = _Record(actor=actor, today=timezone.localdate())
    token = _current.set(rec)
    try:
        yield rec
    finally:
        _current.reset(token)
    transaction.on_commit(lambda: _send(rec))


def _later(action) -> None:
    """Confie un relevé à ``transaction.on_commit`` : une erreur y est journalisée (son type
    seulement) sans rien propager, car l'enregistrement est déjà validé ; les relevés suivants
    et l'envoi groupé passent quand même (revue de sécurité, M3)."""

    def run():
        try:
            action()
        except Exception as error:  # l'enregistrement est validé : ne rien propager
            logger.error("relevé d'étape perdu (%s)", type(error).__name__)

    transaction.on_commit(run)


def _record() -> _Record:
    rec = _current.get()
    if rec is None:  # les services ouvrent le leur : un relevé hors d'eux est une erreur
        raise RuntimeError("relevé d'étape hors d'un enregistrement (notify.record)")
    return rec


def _ranks_of(worksite_id: int) -> list[int]:
    """Étapes actives du chantier, dans l'ordre de la fiche : le rang d'une étape."""
    return list(Step.objects.filter(worksite_id=worksite_id).active().values_list("pk", flat=True))


def _seen(step: Step, ranks: list[int] | None = None) -> Seen:
    ranks = _ranks_of(step.worksite_id) if ranks is None else ranks
    return Seen(
        pk=step.pk,
        rank=ranks.index(step.pk) + 1 if step.pk in ranks else len(ranks) + 1,
        label=step.label,
        # L'équipe lue d'avance quand elle l'est (_event) : une requête pour toutes les étapes.
        team=frozenset(person.pk for person in step.team.all()),
        start=step.start_date,
        end=step.end_date,
        moment=step.moment,
        done=step.done_at is not None,
        removed=step.removed_at is not None,
    )


@contextmanager
def watch(step: Step):
    """Modification ou retrait d'une étape : état d'avant à l'entrée, d'après à la sortie ; le
    relevé, confié à ``transaction.on_commit``, garde son enregistrement."""
    rec = _record()
    worksite = step.worksite
    before = _seen(step)
    yield
    after = _seen(step)
    _later(lambda: rec.note(worksite, before, after))


def added(step: Step) -> None:
    """Étape créée avec son équipe."""
    rec, after = _record(), _seen(step)
    _later(lambda: rec.note(step.worksite, None, after))


def _event(worksite, kind: str) -> None:
    rec, ranks = _record(), _ranks_of(worksite.pk)
    active = worksite.steps.active().filter(done_at__isnull=True).prefetch_related("team")
    steps = [_seen(step, ranks) for step in active]
    _later(lambda: rec.event(worksite, kind, steps))


def worksite_cancelled(worksite) -> None:
    """Chantier annulé : les équipes de ses étapes actives."""
    _event(worksite, "site_cancelled")


def worksite_restored(worksite) -> None:
    """Chantier réactivé : les équipes de ses étapes actives."""
    _event(worksite, "site_restored")
