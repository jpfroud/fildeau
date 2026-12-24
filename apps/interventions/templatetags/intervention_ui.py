"""Pastilles d'état du look « Noir Premium » (docs/design/look-noir-premium.md, D-087).

Une teinte par état, jamais seule : le libellé de l'état est toujours écrit à côté.
Au bureau, une intervention terminée pas encore facturée est « À facturer », en jaune (R22-6,
D-798 ; libellé : ``Intervention.office_label``). Le terrain voit « Terminée » pour elle comme pour
une intervention facturée ou non facturable (D-031), en vert avec sa coche : rien ne trahit la
facturation, pas même la couleur.
"""

from django import template

from .. import overdue, visits
from ..colors import known_colors
from ..models import BILLING_STATUSES, ContactRole, Status

register = template.Library()

# Bleu ciel (sans variante) : planifiée, « à réaliser » comme dans la maquette de la fiche.
TONES = {
    Status.A_PLANIFIER: "status--warn",
    Status.PLANIFIEE: "",
    Status.EN_COURS: "status--live",
    # Le jaune de la liste et de la tuile « À facturer » : au bureau seulement.
    Status.TERMINEE: "status--due",
    Status.A_POURSUIVRE: "status--warn",
    # Rang 21 (décision 19 précisée) : « Facturée » en vert, une coche à la place du point.
    Status.FACTUREE: "status--ok status--check",
    Status.NON_FACTURABLE: "status--off",
    Status.ANNULEE: "status--off",
}


def _classes(status: str) -> str:
    return f"status {TONES.get(status, '')}".strip()


@register.filter
def added_after(photo, last_visit) -> bool:
    """Photo ajoutée depuis le dernier passage (recette R60-1, D-809) : la fiche du bureau."""
    return visits.photo_added_after(photo, last_visit)


@register.filter
def status_class(intervention) -> str:
    """Classes de la pastille de ``office_label`` (bureau et direction)."""
    return _classes(intervention.status)


@register.filter
def contact_label(intervention) -> str:
    """« Contact occupant », « Contact concierge », sinon « Contact sur place » (maquette s1-08)."""
    if intervention.onsite_contact_role in (ContactRole.OCCUPANT, ContactRole.CONCIERGE):
        return f"Contact {intervention.get_onsite_contact_role_display().lower()}"
    return "Contact sur place"


@register.filter
def overdue_label(intervention) -> str:
    """« Date passée » quand le rendez-vous est passé (N-B1, D-440), sinon rien : le même
    calcul que le filtre « État » du suivi."""
    return overdue.LABEL if overdue.is_overdue(intervention) else ""


@register.filter
def is_late_visit(intervention) -> bool:
    """Entretien encore à planifier dont l'échéance est passée (R08-10, D-780)."""
    return overdue.is_late_visit(intervention)


@register.filter
def urgent_of(states, intervention):
    """État de l'urgence ouverte d'une intervention (spec 004, FR-023), lu dans le
    dictionnaire de la page (``extensions.urgent_states``) ; ``None`` sans urgence ouverte."""
    if not states:
        return None
    return states.get(getattr(intervention, "pk", intervention))


@register.simple_tag(takes_context=True)
def person_ring(context, person) -> str:
    """Classes du rond d'une personne sans photo (B-F15, D-608) : le disque du planning, sa couleur
    autour quand elle en a déjà une. Les couleurs se lisent une fois par page."""
    request = context.get("request")
    colors = getattr(request, "known_colors", None)
    if colors is None:
        colors = known_colors()
        if request is not None:
            request.known_colors = colors
    color = colors.get(person.pk)
    return f"person-ring chip--{color}" if color else "person-ring"


@register.filter
def field_status_class(intervention) -> str:
    """Classes de la pastille montrée au terrain : « Terminée » en vert avec sa coche (recette
    R10-14), exactement la même après la facturation."""
    status = intervention.status
    if status == Status.TERMINEE or status in BILLING_STATUSES:
        return "status status--ok status--check"
    return _classes(status)


@register.simple_tag(takes_context=True)
def invoice_notes(context, intervention, part="below"):
    """Note d'une app du dessus sur une ligne d'« À facturer » ou sur la fiche (lot F13), vide
    sans inscription ; ``part`` : sa place (``extensions.invoice_notes``)."""
    from ..extensions import invoice_notes as notes

    return notes(context.get("request"), intervention, part)


@register.simple_tag(takes_context=True)
def invoice_header(context):
    """En-tête d'une app du dessus sur « À facturer » (lot F13), vide sans inscription."""
    from ..extensions import invoice_header as header

    return header(context.get("request"))


@register.simple_tag
def break_data() -> str:
    """Les pauses de midi de l'entreprise, jour par jour, pour hours.js (recette R10-6)."""
    from apps.interventions import breaks

    return breaks.page_data()
