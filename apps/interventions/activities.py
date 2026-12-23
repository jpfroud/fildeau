"""Dernières activités du bureau sur l'accueil du téléphone (D-119, FR-041).

Les dix derniers événements des interventions, lus dans le journal (D-051) : demande reçue,
changements de statut (planifiée, démarrée, terminée, mise « À poursuivre », facturée…) et
passages enregistrés avec leur preuve (F1, D-191), factures passées par bexio comprises
(R23-17). La vue ne les calcule que pour le bureau :
un technicien n'en reçoit aucune (FR-042). Une demande créée avec son rendez-vous fait une seule
carte, « Reçue et planifiée » (R-137 de la relecture de l'iPhone).
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from django.db.models import CharField
from django.db.models.functions import Cast
from django.utils import timezone

from apps.core.models import AuditEntry

from .models import Intervention, Status, VisitProof

SIZE = 10
# « Demande reçue » puis « Intervention planifiée » par la même personne dans la même minute :
# une intervention créée avec son rendez-vous (« Nouvelle intervention »), une seule carte.
RECEIVED_AND_PLANNED = ("Reçue et planifiée", "i-calendar-check")
SAME_MOMENT = timedelta(minutes=1)
ACTIONS = ("intervention.create", "intervention.status", "visit.record", "bexio.invoiced")
# Sortie de « Facturée » ou « Non facturable » : elle revient dans « À facturer » (R23-17).
BILLED = (Status.FACTUREE.label, Status.NON_FACTURABLE.label)
TO_INVOICE = ("Remise à facturer", "i-receipt")
# Le journal note le libellé du nouveau statut ; chacun a sa phrase et son icône.
STATUS_TEXT = {
    Status.A_PLANIFIER.label: ("Remise à planifier", "i-calendar-plus"),
    Status.PLANIFIEE.label: ("Intervention planifiée", "i-calendar-check"),
    Status.EN_COURS.label: ("Intervention démarrée", "i-play"),
    Status.TERMINEE.label: ("Intervention terminée", "i-check-circle"),
    Status.A_POURSUIVRE.label: ("Mise « À poursuivre »", "i-refresh"),
    Status.FACTUREE.label: ("Intervention facturée", "i-receipt"),
    Status.NON_FACTURABLE.label: ("Classée non facturable", "i-receipt"),
    Status.ANNULEE.label: ("Intervention annulée", "i-alert-circle"),
}
# Un passage noté au journal donne sa preuve en clair (« Signature du client »…).
PROOF_TEXT = {
    VisitProof.SIGNATURE.label: "Bon signé par le client",
    VisitProof.ABSENT.label: "Passage noté, client absent",
    VisitProof.REFUS.label: "Passage noté, refus de signer",
}


@dataclass(frozen=True)
class Activity:
    at: datetime
    text: str
    icon: str
    who: str
    intervention: Intervention


def _text(entry: AuditEntry) -> tuple[str, str]:
    if entry.action == "intervention.create":
        return "Demande reçue", "i-clipboard"
    if entry.action == "visit.record":
        parts = entry.new_value.split(" · ")
        proof = next((PROOF_TEXT[part] for part in parts if part in PROOF_TEXT), None)
        return proof or "Passage enregistré", "i-pen"
    if entry.new_value == Status.TERMINEE.label and entry.old_value in BILLED:
        return TO_INVOICE
    return STATUS_TEXT.get(entry.new_value, ("Changement d'état", "i-refresh"))


def latest(visible, *, size: int = SIZE) -> list[Activity]:
    """Les derniers événements des interventions de ``visible``, le plus récent d'abord."""
    keys = visible.annotate(key=Cast("pk", output_field=CharField())).values("key")
    # Le double : chaque carte « Reçue et planifiée » en réunit deux (R-137).
    entries = list(
        AuditEntry.objects.filter(
            object_type="intervention", action__in=ACTIONS, object_id__in=keys
        )
        .select_related("actor")
        .order_by("-at", "-id")[: 2 * size]
    )
    jobs = visible.select_related("location__building").in_bulk(
        {int(entry.object_id) for entry in entries}
    )
    activities = []
    # Carte « Intervention planifiée » de chaque intervention, avec sa ligne du journal : la
    # demande reçue juste avant la rejoint (le plus récent d'abord, sa création vient après).
    planned: dict[str, tuple[int, AuditEntry]] = {}
    for entry in entries:
        job = jobs.get(int(entry.object_id))
        if job is None:  # retirée entre les deux lectures
            continue
        if entry.action == "intervention.create" and entry.object_id in planned:
            index, plan = planned.pop(entry.object_id)
            if plan.actor_id == entry.actor_id and plan.at - entry.at <= SAME_MOMENT:
                text, icon = RECEIVED_AND_PLANNED
                activities[index] = replace(activities[index], text=text, icon=icon)
                continue
        text, icon = _text(entry)
        who = entry.actor.display_name if entry.actor else "Système"
        if entry.action == "intervention.status" and entry.new_value == Status.PLANIFIEE.label:
            planned[entry.object_id] = (len(activities), entry)
        activities.append(Activity(timezone.localtime(entry.at), text, icon, who, job))
    return activities[:size]
