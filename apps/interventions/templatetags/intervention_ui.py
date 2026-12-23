"""Pastilles d'état du look « Noir Premium » (docs/design/look-noir-premium.md, D-087).

Une teinte par état, jamais seule : le libellé de l'état est toujours écrit à côté.
Le terrain voit « Terminée » pour une intervention facturée ou non facturable (D-031) : il
reçoit aussi la teinte de « Terminée », pour qu'aucune couleur ne trahisse la facturation.
"""

from django import template

from ..models import BILLING_STATUSES, Status

register = template.Library()

# Bleu ciel (sans variante) : planifiée, « à réaliser » comme dans la maquette de la fiche.
TONES = {
    Status.A_PLANIFIER: "status--warn",
    Status.PLANIFIEE: "",
    Status.EN_COURS: "status--live",
    Status.TERMINEE: "status--ok",
    Status.A_POURSUIVRE: "status--warn",
    Status.FACTUREE: "status--off",
    Status.NON_FACTURABLE: "status--off",
    Status.ANNULEE: "status--off",
}


def _classes(status: str) -> str:
    return f"status {TONES.get(status, '')}".strip()


@register.filter
def status_class(intervention) -> str:
    """Classes de la pastille de l'état réel (bureau et direction)."""
    return _classes(intervention.status)


@register.filter
def urgent_of(states, intervention):
    """État de l'urgence ouverte d'une intervention (spec 004, FR-023), lu dans le
    dictionnaire de la page (``extensions.urgent_states``) ; ``None`` sans urgence ouverte."""
    if not states:
        return None
    return states.get(getattr(intervention, "pk", intervention))


@register.filter
def field_status_class(intervention) -> str:
    """Classes de la pastille montrée au terrain : celle de « Terminée » après la facturation."""
    status = intervention.status
    return _classes(Status.TERMINEE if status in BILLING_STATUSES else status)


@register.simple_tag(takes_context=True)
def invoice_notes(context, intervention):
    """Note d'une app du dessus sur une ligne d'« À facturer » (lot F13), vide sans inscription."""
    from ..extensions import invoice_notes as notes

    return notes(context.get("request"), intervention)


@register.simple_tag(takes_context=True)
def invoice_header(context):
    """En-tête d'une app du dessus sur « À facturer » (lot F13), vide sans inscription."""
    from ..extensions import invoice_header as header

    return header(context.get("request"))
