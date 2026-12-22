"""Retards des chantiers signalés à la Direction par la passe de la minute (lot F5, D-223,
D-274, FR-031 ; research.md R4).

Du moins cher au plus cher : avant 7 h (heure suisse), rien, aucune lecture ; puis une seule
lecture tant qu'aucune étape n'est à signaler ; puis le jour ouvré (horaires de l'entreprise,
du lundi au vendredi par défaut, moins les jours fériés et les fermetures) ; puis les comptes
actifs de la Direction (aucun : rien n'est pris ni marqué, la passe suivante recommence) ;
enfin la prise des étapes et un message par chantier, dans une seule transaction. Appelée
dans le ``push.deferred()`` de la commande : les envois partent de la passe elle-même.
"""

from datetime import datetime, time

from django.db import transaction
from django.utils import timezone

# Jour ouvré : dans le planning depuis le lot F12 (revue D5), même règle pour les retards des
# chantiers, les alertes des véhicules et les positions des traceurs.
from apps.interventions.planning import working_day
from apps.worksites import late

from . import services
from .models import Kind

# Premier contrôle d'un jour ouvré : heures de travail de D-071 (D-223).
FROM = time(7)


def _join(items: list[str]) -> str:
    """« 1 », « 1 et 2 », « 1, 2 et 3 »."""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " et " + items[-1]


def facts(steps) -> str:
    """« étapes 2 et 3 en retard (fin prévue le 18.11.2027 et le 20.11.2027) » : numéros des
    étapes et dates de fin, jamais un nom, une adresse ou un prix (FR-031)."""
    word = "étape" if len(steps) == 1 else "étapes"
    ends: list[str] = []
    for step in steps:
        text = f"le {step.end:%d.%m.%Y}"
        if text not in ends:
            ends.append(text)
    ranks = _join([str(step.position) for step in steps])
    return f"{word} {ranks} en retard (fin prévue {_join(ends)})"


def announced_facts(found: late.Announced) -> str:
    """« étape 2, fin annoncée le 20.01.2027 (fin prévue le 15.01.2027) » : le rang de l'étape
    et les deux dates, jamais un nom, une adresse, une remarque ou un prix (V7, D-534)."""
    return (
        f"étape {found.position}, fin annoncée le {found.announced:%d.%m.%Y} "
        f"(fin prévue le {found.planned:%d.%m.%Y})"
    )


def on_announced(found: late.Announced, actor) -> None:
    """Fin annoncée par un sous-traitant après la fin prévue (V7, D-534) : la Direction est
    prévenue comme pour un retard (D-223), cloche et téléphone, dans la transaction de
    l'annonce (l'envoi part à la validation)."""
    accounts = list(services.direction_accounts().values_list("pk", flat=True))
    if accounts:
        services.notify(
            accounts,
            Kind.WORKSITE_LATE,
            actor=actor,
            worksite=found.worksite,
            facts=announced_facts(found),
        )


def register() -> None:
    late.register_announced(on_announced)


def notify_late_steps(now: datetime | None = None) -> int:
    """Signale les étapes nouvellement en retard ; rend leur nombre."""
    local = timezone.localtime(now or timezone.now())
    if local.time() < FROM:
        return 0
    today = local.date()
    if not late.pending(today).exists():
        return 0
    if not working_day(today):
        return 0
    accounts = list(services.direction_accounts().values_list("pk", flat=True))
    if not accounts:
        return 0
    count = 0
    with transaction.atomic():
        for found in late.claim_newly_late(today):
            services.notify(
                accounts,
                Kind.WORKSITE_LATE,
                actor=None,
                worksite=found.worksite,
                facts=facts(found.steps),
            )
            count += len(found.steps)
    return count
