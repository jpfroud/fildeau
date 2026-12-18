"""Fabriques de données fictives pour les tests du répertoire et des demandes.

Noms, adresses et numéros inventés : aucune donnée réelle (AGENTS.md).
"""

import itertools

from apps.directory.models import Building, Location, Person, Requester
from apps.interventions import services
from apps.interventions.models import Intervention
from apps.interventions.planning import Appointment

# Numéros de rue distincts : chaque immeuble fabriqué a sa propre adresse.
_street_numbers = itertools.count(1)


def requester(name="Régie Fictive SA", kind="regie", **extra) -> Requester:
    return Requester.objects.create(name=name, kind=kind, **extra)


def building(
    street="Rue des Essais", number=None, postal_code="1000", city="Exempleville", **extra
):
    number = str(next(_street_numbers)) if number is None else number
    return Building.objects.create(
        street=street, number=number, postal_code=postal_code, city=city, **extra
    )


def location(building_=None, kind="logement", floor="1", designation="A", **extra) -> Location:
    return Location.objects.create(
        building=building_ or building(),
        kind=kind,
        floor=floor,
        designation=designation,
        **extra,
    )


def person(name="Camille Exemple", phone="000 000 00 00", **extra) -> Person:
    return Person.objects.create(name=name, phone=phone, **extra)


def intervention(actor, requester_=None, location_=None, **extra):
    extra.setdefault("description", "Fuite d'essai sous l'évier.")
    return services.create_intervention(
        actor=actor,
        requester=requester_ or requester(),
        location=location_ or location(),
        **extra,
    )


REASON = {"continue_reason_kind": "autre", "continue_reason": "Motif fictif"}
INVOICE_REF = "FA-2026-0042"
CLOSING_REASON = "Motif de clôture fictif"


def force_status(intervention_, status: str, **extra) -> None:
    """Statut posé directement en base, avec ce que ses contraintes exigent.

    « À poursuivre » a toujours un motif (L3, D-035) ; « Facturée » une référence de facture
    (D-045) ; « Non facturable » et « Annulée » un motif de clôture (D-044, D-046).
    """
    fields = {"invoice_ref": "", "closing_reason": ""}
    if status == "a_poursuivre":
        fields |= REASON
    elif status == "facturee":
        fields["invoice_ref"] = INVOICE_REF
    elif status in ("non_facturable", "annulee"):
        fields["closing_reason"] = CLOSING_REASON
    Intervention.objects.filter(pk=intervention_.pk).update(status=status, **fields | extra)


def received_order(*, source="email", status="a_traiter", **extra):
    """Bon reçu posé directement en base (spec 009), avec ce que ses contraintes exigent :
    une date de traitement hors de « À traiter », une demande pour « Demande créée » et
    « Rattaché », un motif pour « Sans suite ». Sans fichier : les tests qui en ont besoin
    passent par le service ou le dépôt."""
    from django.utils import timezone

    from apps.intake.models import ReceivedOrder

    fields = {"subject": "Bon de travail fictif", "sender": "bons@regie-fictive.test"}
    if source == "depot":
        fields = {"original_name": "bon-fictif.pdf"}
    if status != "a_traiter":
        fields["processed_at"] = timezone.now()
    if status == "sans_suite":
        fields["dismiss_reason"] = "Motif fictif"
    return ReceivedOrder.objects.create(source=source, status=status, **fields | extra)


def planned(
    actor,
    workers,
    day,
    slot="matin",
    *,
    end=None,
    start_time=None,
    end_time=None,
    intervention_=None,
    **extra,
):
    """Intervention planifiée par le service, comme le ferait le bureau (US3)."""
    intervention_ = intervention_ or intervention(actor, **extra)
    intervention_.refresh_from_db()
    services.plan_intervention(
        intervention_,
        appointment=Appointment(day, end or day, slot, start_time, end_time),
        workers=list(workers),
        version=intervention_.version,
        actor=actor,
    )
    intervention_.refresh_from_db()
    return intervention_
