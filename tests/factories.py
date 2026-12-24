"""Fabriques de données fictives pour les tests du répertoire et des demandes.

Noms, adresses et numéros inventés : aucune donnée réelle (AGENTS.md).
"""

import itertools
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

from apps.accounts.models import Company, Role, User
from apps.chat.models import Group, Kind, Membership, Message, MessageFile
from apps.core import office_files
from apps.directory.models import Building, Location, Person, Requester
from apps.documents import files as document_files
from apps.documents.models import Document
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


# Groupes de discussion (spec 012) : posés directement en base, sans ligne d'information ni
# notification ; les tests des règles passent par apps/chat/services.py.
_group_numbers = itertools.count(1)
FICTITIOUS_PDF = b"%PDF-1.4\n% document fictif\n%%EOF\n"


def chat_group(creator, *members, name=None, **extra) -> Group:
    """Groupe actif avec ses membres, son créateur compris ; tout est lu (rien de non lu)."""
    group = Group.objects.create(
        name=name or f"Groupe fictif {next(_group_numbers)}", created_by=creator, **extra
    )
    for user in (creator, *members):
        chat_member(group, user, added_by=creator)
    return group


def chat_member(group, user, **extra) -> Membership:
    """Nouveau membre lu jusqu'au dernier message du groupe, comme à un ajout (FR-002b)."""
    last = group.messages.order_by("-id").values_list("id", flat=True).first() or 0
    extra.setdefault("last_read_id", last)
    membership, _ = Membership.objects.get_or_create(group=group, user=user, defaults=extra)
    return membership


def chat_message(group, author, text="Message fictif", **extra) -> Message:
    """Message (ou ligne d'information avec ``kind="event"``) ; l'heure du groupe suit."""
    if extra.get("kind", Kind.MESSAGE) == Kind.MESSAGE:
        extra.setdefault("token", uuid.uuid4())
    message = Message.objects.create(group=group, author=author, text=text, **extra)
    Group.objects.filter(pk=group.pk).update(last_message_at=message.created_at)
    return message


# Types des fichiers d'un message selon la fin du nom (vidéos : lot L7) ; un PDF sinon.
CHAT_TYPES = {".jpg": "image/jpeg", ".mp4": "video/mp4", ".mov": "video/quicktime"}


def chat_file(message, *, name="document-fictif.pdf", content=FICTITIOUS_PDF, position=0):
    """Fichier enregistré sous discussions/ ; PDF par défaut, JPEG pour un nom en .jpg, vidéo
    pour un nom en .mp4 ou .mov."""
    suffix = name[name.rfind(".") :].lower() if "." in name else ""
    if suffix not in CHAT_TYPES:
        suffix = ".pdf"
    stored = default_storage.save(
        f"discussions/2026/{uuid.uuid4().hex}{suffix}", ContentFile(content)
    )
    return MessageFile.objects.create(
        message=message,
        file=stored,
        original_name=name,
        content_type=CHAT_TYPES.get(suffix, "application/pdf"),
        size=len(content),
        sha256=uuid.uuid4().hex * 2,
        position=position,
    )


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


def document(
    actor,
    *,
    name="note-fictive.pdf",
    content=FICTITIOUS_PDF,
    content_type="application/pdf",
    size=None,
    **extra,
) -> Document:
    """Document de la rubrique (lot F8) enregistré sous documents/ ; rattaché à l'entreprise et
    « Bureau seulement » par défaut, comme un ajout sans choix (D-280). ``size`` force la taille
    annoncée (contraintes de la base) ; les tests des règles passent par le service."""
    if content_type in office_files.CONTENT_TYPES:
        disk_name = document_files.generated_name(content_type)
    else:  # type que la base refuse (tests des contraintes)
        disk_name = f"documents/2026/{uuid.uuid4().hex}.bin"
    stored = default_storage.save(disk_name, ContentFile(content))
    return Document.objects.create(
        file=stored,
        original_name=name,
        content_type=content_type,
        size=len(content) if size is None else size,
        sha256=uuid.uuid4().hex * 2,
        uploaded_by=actor,
        **extra,
    )


# Entretiens périodiques (spec 014) : posés directement en base ; les tests des règles passent
# par apps/maintenance/services.py et apps/maintenance/generate.py.
def maintenance_rule(
    actor,
    location_=None,
    requester_=None,
    *,
    every=6,
    unit="month",
    first_due=None,
    workers=(),
    **extra,
):
    """Entretien actif « tous les 6 mois » ; le décompte part de la première échéance."""
    import datetime

    from apps.maintenance.models import MaintenanceRule

    first_due = first_due or datetime.date(2027, 8, 31)
    extra.setdefault("subject", "Détartrage du chauffe-eau")
    extra.setdefault("description", "Entretien fictif du chauffe-eau.")
    extra.setdefault("counts_from", first_due)
    rule = MaintenanceRule.objects.create(
        location=location_ or location(),
        requester=requester_ or requester(),
        every=every,
        unit=unit,
        first_due=first_due,
        created_by=actor,
        **extra,
    )
    rule.usual_workers.set(workers)
    return rule


def occurrence(rule, due_date, intervention_=None):
    """Échéance servie avec sa demande d'entretien, comme la crée le passage (R3)."""
    from apps.interventions.models import Kind
    from apps.maintenance.models import Occurrence

    intervention_ = intervention_ or services.create_intervention(
        actor=rule.created_by,
        requester=rule.requester,
        location=rule.location,
        subject=rule.subject,
        description=rule.description,
        kind=Kind.ENTRETIEN,
        due_date=due_date,
    )
    return Occurrence.objects.create(rule=rule, due_date=due_date, intervention=intervention_)


# Sous-traitants (lot F11, spec 018) : entreprises et personnes inventées (« Exemple »).
_subcontractor_numbers = itertools.count(1)


def company(actor, name="Sanitaire Exemple SA", trade="Sanitaire", **extra) -> Company:
    """Entreprise posée directement en base (la règle de reprise par le nom est testée par
    ``Company.objects.for_name``)."""
    return Company.objects.create(name=name, trade=trade, created_by=actor, **extra)


def subcontractor(company_, *, username=None, password=None, ends_on=None, **extra) -> User:
    """Sous-traitant de cette entreprise, accès ouvert 90 jours par défaut ; sans mot de passe
    utilisable si ``password`` manque."""
    number = next(_subcontractor_numbers)
    extra.setdefault("first_name", "Sam")
    extra.setdefault("last_name", "Exemple")
    return User.objects.create_user(
        username=username or f"sous.traitant.{number}.test",
        password=password,
        role=Role.SOUS_TRAITANT,
        company=company_,
        access_ends_on=ends_on or timezone.localdate() + timedelta(days=90),
        **extra,
    )


# Dépôt et stocks (lot F9, spec 017) : familles et articles fictifs, jamais de prix.
_family_numbers = itertools.count(1)


def family(actor, name=None, **extra):
    """Famille d'articles ; un nom distinct par défaut (le nom est unique)."""
    from apps.stock.models import Family

    name = name or f"Raccords d'essai {next(_family_numbers)}"
    return Family.objects.create(name=name, created_by=actor, **extra)


def article(
    actor,
    family_=None,
    *,
    name="Joint d'essai 40 mm",
    unit="pce",
    quantity="10",
    threshold=None,
    location="",
    **extra,
):
    """Article avec son mouvement « Stock de départ » : le stock reste la somme de ses
    mouvements (FR-014), comme à la création par le bureau."""
    from decimal import Decimal

    from apps.stock.models import Article, Kind, Movement

    quantity = Decimal(quantity)
    found = Article.objects.create(
        family=family_ or family(actor),
        name=name,
        unit=unit,
        quantity=quantity,
        threshold=None if threshold is None else Decimal(threshold),
        location=location,
        created_by=actor,
        **extra,
    )
    Movement.objects.create(
        article=found, kind=Kind.START, quantity=quantity, unit=unit, balance=quantity, actor=actor
    )
    return found
