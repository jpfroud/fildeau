"""Dernières activités du bureau sur l'accueil du téléphone (D-119, FR-041).

Les dix derniers événements des interventions, lus dans le journal (D-051) : demande reçue,
changements de statut (planifiée, démarrée, terminée, mise « À poursuivre », facturée…) et
passages enregistrés avec leur preuve (F1, D-191). La vue ne les calcule que pour le bureau :
un technicien n'en reçoit aucune (FR-042).
"""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import CharField
from django.db.models.functions import Cast
from django.utils import timezone

from apps.core.models import AuditEntry

from .models import Intervention, Status, VisitProof

SIZE = 10
ACTIONS = ("intervention.create", "intervention.status", "visit.record")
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
    return STATUS_TEXT.get(entry.new_value, ("Changement de statut", "i-refresh"))


def latest(visible, *, size: int = SIZE) -> list[Activity]:
    """Les derniers événements des interventions de ``visible``, le plus récent d'abord."""
    keys = visible.annotate(key=Cast("pk", output_field=CharField())).values("key")
    entries = list(
        AuditEntry.objects.filter(
            object_type="intervention", action__in=ACTIONS, object_id__in=keys
        )
        .select_related("actor")
        .order_by("-at", "-id")[:size]
    )
    jobs = visible.select_related("location__building").in_bulk(
        {int(entry.object_id) for entry in entries}
    )
    activities = []
    for entry in entries:
        job = jobs.get(int(entry.object_id))
        if job is None:  # retirée entre les deux lectures
            continue
        text, icon = _text(entry)
        who = entry.actor.display_name if entry.actor else "Système"
        activities.append(Activity(timezone.localtime(entry.at), text, icon, who, job))
    return activities
