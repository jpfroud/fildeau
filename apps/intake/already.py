"""Même bon reçu deux fois, ou travail déjà créé pour la même référence (recette du 22.12.2026,
R07-2, D-749).

Une régie qui relance renvoie rarement le même fichier au bit près : la référence lue compte
autant que l'empreinte du fichier. Une simple information, jamais un blocage : deux travaux
peuvent porter la même référence.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db.models import CharField, F, Func, Q
from django.utils import timezone

from apps.interventions.models import Intervention, Status

from .models import ReceivedOrder
from .proposals import message_of
from .quoted import is_reply
from .words import fold

MIN_REFERENCE = 4  # « 12 » ou « A1 » se répètent d'une régie à l'autre
MAX_SHOWN = 3


class ReferenceKey(Func):
    """Référence réduite à ses lettres et à ses chiffres, en majuscules."""

    template = "UPPER(REGEXP_REPLACE(%(expressions)s, '[^A-Za-z0-9]', '', 'g'))"
    output_field = CharField()


def reference_key(reference: str) -> str:
    key = re.sub(r"[^A-Z0-9]", "", fold(reference).upper())
    return key if len(key) >= MIN_REFERENCE and re.search(r"[0-9]", key) else ""


@dataclass
class Already:
    """Interventions pas annulées pour la même référence ou le même fichier ; sinon les autres bons
    à traiter de la même référence. ``what`` : ce qui est pareil, tel qu'on le dit."""

    interventions: list = field(default_factory=list)
    orders: list = field(default_factory=list)
    what: str = ""

    def __bool__(self) -> bool:
        return bool(self.interventions or self.orders)

    @property
    def first(self):
        return self.interventions[0] if self.interventions else None


_DONE = (Status.TERMINEE, Status.FACTUREE, Status.NON_FACTURABLE)


# Au-delà, une date sans son année tromperait.
_WITHOUT_YEAR = timedelta(days=180)


def short_day(day: date, today: date) -> str:
    """« 05.01 » pour un jour proche, « 05.01.2025 » pour un autre."""
    return f"{day:%d.%m}" if abs(day - today) < _WITHOUT_YEAR else f"{day:%d.%m.%Y}"


def when(intervention) -> str:
    """Où en est une intervention, avec son jour s'il y en a un : « planifiée le 05.01 », « faite
    le 15.12 », sinon son état."""
    today = timezone.localdate()
    day = intervention.appointment_start_date
    if intervention.status == Status.PLANIFIEE and day:
        return f"planifiée le {short_day(day, today)}"
    day = intervention.appointment_end_date or day
    if intervention.status in _DONE and day:
        return f"faite le {short_day(day, today)}"
    return intervention.get_status_display().lower()


def _others(order: ReceivedOrder):
    return ReceivedOrder.objects.orders().exclude(pk=order.pk)


def already(order: ReceivedOrder, visible) -> Already:
    """Pour un bon à traiter ; ``visible`` : les interventions que la personne peut voir."""
    if not order.is_open:
        return Already()
    key = reference_key(order.proposed_reference)
    same = Q(pk__in=[])
    if order.sha256:
        joined = _others(order).filter(sha256=order.sha256).exclude(intervention=None)
        same |= Q(pk__in=joined.values("intervention"))
    found = visible.exclude(status=Status.ANNULEE).exclude(number__in=order.created_numbers)
    if key:
        found = found.annotate(reference_key=ReferenceKey(F("work_order_ref")))
        same |= Q(reference_key=key)
    rows = found.filter(same).exclude(pk=order.intervention_id or 0)
    rows = list(rows.select_related("requester", "location__building").order_by("-pk")[:MAX_SHOWN])
    for intervention in rows:
        intervention.when = when(intervention)
    if rows:
        by_reference = key and reference_key(rows[0].work_order_ref) == key
        return Already(rows, what=order.proposed_reference if by_reference else "ce fichier")
    if not key:
        return Already()
    waiting = _others(order).to_process().annotate(key=ReferenceKey(F("proposed_reference")))
    # Le même fichier a déjà sa phrase (« Ce fichier a déjà été reçu… », FR-020).
    waiting = waiting.filter(key=key).exclude(sha256=order.sha256 or "-")
    orders = list(waiting.order_by("received_at", "pk")[:MAX_SHOWN])
    return Already(orders=orders, what=order.proposed_reference)


def of_an_older_request(order: ReceivedOrder) -> bool:
    """Vrai si la référence n'est que dans l'objet d'une réponse (« RE: Bon … ») et qu'elle est déjà
    celle d'une intervention pas annulée : la page le dit, mais la nouvelle demande ne la reprend
    pas (R04-T2)."""
    key = reference_key(order.proposed_reference)
    if not key or order.has_file or not is_reply(order.subject):
        return False
    message = message_of(order.message_text, order.subject, order.sender_name)
    if order.proposed_reference.casefold() in message.text.casefold():
        return False
    others = Intervention.objects.exclude(status=Status.ANNULEE).exclude(work_order_ref="")
    return others.annotate(key=ReferenceKey(F("work_order_ref"))).filter(key=key).exists()


def known_references(orders) -> set[int]:
    """Bons d'une liste dont la référence est déjà celle d'une intervention pas annulée ou d'un
    bon reçu avant : « Déjà reçu » dans la liste, en deux requêtes."""
    keys = {
        order.pk: reference_key(order.proposed_reference)
        for order in orders
        if order.is_open and not order.created_numbers
    }
    wanted = {key for key in keys.values() if key}
    if not wanted:
        return set()
    taken = set(
        Intervention.objects.exclude(status=Status.ANNULEE)
        .exclude(work_order_ref="")
        .annotate(key=ReferenceKey(F("work_order_ref")))
        .filter(key__in=wanted)
        .values_list("key", flat=True)
    )
    first: dict[str, int] = {}
    others = ReceivedOrder.objects.orders().annotate(key=ReferenceKey(F("proposed_reference")))
    for key, pk in others.filter(key__in=wanted - taken).values_list("key", "pk"):
        first[key] = min(pk, first.get(key, pk))
    return {pk for pk, key in keys.items() if key and (key in taken or first.get(key, pk) != pk)}
