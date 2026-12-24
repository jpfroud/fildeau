"""« Rattacher à une intervention » : les interventions à proposer (décision 25 du plan commun,
D-441 ; recette du 22.12.2026, R06-4 à R06-6, D-749).

Quatre groupes titrés, dans cet ordre : même référence, même immeuble, même régie, puis les autres ;
les plus récentes d'abord dans chacun. Un groupe trop long est coupé et le dit, sans cacher les
suivants. Chaque ligne dit le jour du travail et qui y va, le jour de réception seulement à défaut.
"""

from dataclasses import dataclass
from datetime import date

from django.db.models import Case, Count, IntegerField, Prefetch, Q, Value, When
from django.utils import timezone

from apps.interventions import tracking
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Assignment, Status

from .already import already, short_day

GROUPS = ("Même référence", "Même immeuble", "Même régie", "Autres interventions")
OTHERS = len(GROUPS) - 1
SHOWN = 30  # par groupe
NEARBY = 5

_DONE = (Status.TERMINEE, Status.FACTUREE, Status.NON_FACTURABLE)


@dataclass(frozen=True)
class Group:
    title: str
    rows: list
    total: int

    @property
    def is_cut(self) -> bool:
        return self.total > len(self.rows)


def day_and_workers(intervention, today: date) -> str:
    """« Faite le 15.12 · Prénom Nom », « Prévue le 05.01 », sinon « Reçue le 12.12 »."""
    start, end = intervention.appointment_start_date, intervention.appointment_end_date
    names = " et ".join(a.worker.display_name for a in intervention.assignments.all())
    if start is None:
        text = f"Reçue le {short_day(timezone.localdate(intervention.created_at), today)}"
    elif intervention.status in _DONE:
        text = f"Faite le {short_day(end or start, today)}"
    elif intervention.status == Status.A_POURSUIVRE:
        text = f"Passage le {short_day(end or start, today)}"
    else:
        text = f"Prévue le {short_day(start, today)}"
    return f"{text} · {names}" if names else text


def _nearness(order, found) -> Case:
    nothing = Q(pk__in=[])
    building, regie = order.proposed_building_id, order.proposed_requester_id
    same = [intervention.pk for intervention in already(order, found).interventions]
    return Case(
        When(Q(pk__in=same) if same else nothing, then=Value(0)),
        When(Q(location__building_id=building) if building else nothing, then=Value(1)),
        When(Q(requester_id=regie) if regie else nothing, then=Value(2)),
        default=Value(OTHERS),
        output_field=IntegerField(),
    )


def candidates(user, order, params) -> tuple[list[Group], str]:
    """Groupes à montrer (jamais un groupe vide) et texte cherché : la recherche du bureau (numéro,
    adresse, demandeur, travail) se range dans les mêmes groupes."""
    everything = interventions_visible_to(user)
    found, search = tracking.searched(everything, params)
    found = found.annotate(nearness=_nearness(order, everything))
    totals = dict(found.order_by().values_list("nearness").annotate(Count("pk")))
    workers = Assignment.objects.select_related("worker").order_by("pk")
    rows = (
        found.select_related("requester", "location__building", "onsite_contact")
        .prefetch_related(Prefetch("assignments", queryset=workers))
        .order_by("-created_at", "-pk")
    )
    today = timezone.localdate()
    groups = []
    for index, title in enumerate(GROUPS):
        if not totals.get(index):
            continue
        members = list(rows.filter(nearness=index)[:SHOWN])
        for intervention in members:
            intervention.day_and_workers = day_and_workers(intervention, today)
        groups.append(Group(title, members, totals[index]))
    return groups, search


def nearby(user, order) -> list:
    """« Déjà une intervention ? » d'une ligne sans fichier à traiter (R13, D-449) : celles de la
    même référence, du même immeuble, puis de la même régie, cinq au plus ; aucune autre."""
    if order.has_file or not order.is_open:
        return []
    if not (order.proposed_building_id or order.proposed_requester_id or order.proposed_reference):
        return []
    found = interventions_visible_to(user).exclude(number__in=order.created_numbers)
    close = found.annotate(nearness=_nearness(order, found)).filter(nearness__lt=OTHERS)
    close = close.select_related("requester", "location__building")
    return list(close.order_by("nearness", "-created_at", "-pk")[:NEARBY])
