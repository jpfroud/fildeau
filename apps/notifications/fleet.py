"""Alertes des échéances des véhicules envoyées à la Direction par la passe de la minute (lot
F12, spec 019, D-312, FR-020 à FR-022 ; research.md R8).

Mêmes heures que les retards des chantiers : rien avant 7 h (heure suisse) ni un jour fermé (une
alerte due un jour fermé part le jour ouvré suivant) ; sans compte actif de la Direction, rien
n'est réservé. Sinon, dans une transaction, ``fleet`` réserve les alertes dues par sa porte
(``deadlines.claim_due`` : une par seuil et par date) et note l'heure du contrôle ; chaque alerte
réservée part à chaque compte actif de la Direction. Appelée dans le ``push.deferred()`` de la
commande : les envois partent de la passe elle-même.
"""

from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.fleet import deadlines
from apps.interventions.planning import working_day

from . import services
from .models import Kind
from .worksites import FROM


def notify_deadlines(now: datetime | None = None) -> int:
    """Envoie les alertes d'échéance dues ; rend leur nombre."""
    local = timezone.localtime(now or timezone.now())
    if local.time() < FROM:
        return 0
    today = local.date()
    if not working_day(today):
        return 0
    accounts = list(services.direction_accounts().values_list("pk", flat=True))
    if not accounts:
        return 0
    count = 0
    with transaction.atomic():
        for notice in deadlines.claim_due(today, now=local):
            services.notify(
                accounts,
                Kind.VEHICLE_OVERDUE if notice.overdue else Kind.VEHICLE_SOON,
                actor=None,
                vehicle_id=notice.vehicle_id,
                facts=notice.facts,
            )
            count += 1
    return count
