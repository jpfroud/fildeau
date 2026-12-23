"""« Envoyer le rapport » (D-469, D-699, D-700) : quand il se propose, ce que dit le message, et
ce que la fiche en garde.

L'application n'envoie rien elle-même : le bureau passe par le partage ou par sa messagerie, et
le journal note l'envoi. Ce journal n'est jamais effacé : la fiche y lit la date du dernier."""

from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import Status

from . import report

SENT = "export.report_sent"
# États où un passage est fini (R20-2). Un travail de plusieurs jours reste planifié entre deux
# passages : le premier passage enregistré suffit.
FINISHED = frozenset({Status.A_POURSUIVRE, Status.TERMINEE, Status.FACTUREE, Status.NON_FACTURABLE})
EMPTY = "Rapport vide : ajoutez un compte rendu, des heures ou une photo pour l'envoyer."


def sent_line(intervention) -> str:
    """« Rapport envoyé le 24.12.2026 à 16:19 par … » (R20-1) : un collègue voit que c'est parti."""
    entry = (
        AuditEntry.objects.filter(
            object_type="intervention", object_id=str(intervention.pk), action=SENT
        )
        .select_related("actor")
        .first()
    )
    if entry is None:
        return ""
    at = timezone.localtime(entry.at)
    return f"Rapport envoyé le {at:%d.%m.%Y} à {at:%H:%M} par {entry.actor.display_name}"


def message(intervention) -> tuple[str, str]:
    """Objet et texte (R20-3) : la référence de la régie et la rue, seules choses qu'elle connaît,
    dans l'objet ; notre numéro dans le texte."""
    street = intervention.location.building.street_line
    reference = intervention.work_order_ref.strip()
    subject = ["Rapport d'intervention", street]
    numbers = [f"Notre numéro : {intervention.number}"]
    if reference:
        subject.insert(1, f"votre réf. {reference}")
        numbers.insert(0, f"Votre référence : {reference}")
    text = "\n".join(
        [
            "Bonjour,",
            "",
            f"Voici le rapport de notre intervention, {street}.",
            "",
            *numbers,
            "",
            "Meilleures salutations",
        ]
    )
    return ", ".join(subject), text


def offer(intervention) -> dict:
    """``ready`` : le bouton se montre, une fois un passage fini et jamais pour un PDF vide
    (R20-2) ; ``line`` : la phrase sous les boutons."""
    finished = intervention.status in FINISHED or intervention.visits.exists()
    ready = finished and report.is_filled(intervention)
    line = sent_line(intervention)
    if finished and not ready and not line:
        line = EMPTY
    return {"ready": ready, "line": line}
