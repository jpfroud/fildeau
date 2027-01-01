"""Bons reçus : le seul module qui les écrit (réception, traitement, conservation ; R1).

Réception : dépôt du bureau ou relève de la boîte des bons, par le même chemin (``prepare``
puis ``store``). Traitement : créer la demande, rattacher à une demande, classer sans suite,
remettre à traiter, supprimer un bon ajouté par erreur (D-867) ; chaque action vérifie sous
verrou que le bon est encore dans l'état attendu (FR-019).
Conservation : bons classés sans suite effacés après 90 jours (D-177).
"""

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.uploads import PDF, CheckedFile, check_file, generated_name, save_upload
from apps.directory.models import RequesterKind
from apps.interventions import attachments, photos
from apps.interventions import services as interventions
from apps.interventions.models import (
    MAX_ATTACHMENT_SIZE,
    Attachment,
    AttachmentKind,
    Intervention,
)

from . import notify, offered, proposals, reading, several
from .body import clean
from .models import (
    DONE,
    FOLDER,
    DeletedEmail,
    OrderStatus,
    Reading,
    ReceivedOrder,
    SenderMemory,
    Source,
)
from .requesters import authors

RETENTION = timedelta(days=90)
# Fichier écrit sans ligne (processus tué entre les deux) : effacé après ce délai (R5).
ORPHAN_AGE = timedelta(days=2)
OBJECT_TYPE = "received_order"
PROCESSED = "processed"
NO_FILE = "no_file"
# Bon sans fichier (D-746) : avec le texte de l'e-mail, il devient une intervention ; sans texte et
# sa pièce écartée, il ne peut être que classé sans suite.
NO_FILE_MESSAGE = "Ce bon n'a pas de fichier : créez l'intervention ou classez-le sans suite."
ONLY_DISMISS_MESSAGE = "Ce bon n'a pas de fichier : il ne peut être que classé sans suite."
ALREADY_PROCESSED = "Ce bon a déjà été traité ({status}) : rien n'a été changé."
GONE = "gone"
GONE_MESSAGE = "Ce bon a été supprimé : rien n'a été changé."
ALREADY_CREATED = "Cette demande est déjà une intervention : rien n'a été changé."
NOT_ATTACHED = "not_attached"
NOT_ATTACHED_MESSAGE = "Ce bon n'est plus joint à une intervention : rien n'a été changé."
FILE_REMOVED = (
    "Le fichier de ce bon a été retiré de l'intervention : il ne peut plus être remis à traiter."
)
# « Détacher » relit le PDF du bon (R06-2) : attente du tour et lecture comprises.
READ_AGAIN = 20.0
# Longueur du nom d'une pièce jointe (interventions.Attachment.original_name).
ATTACHMENT_NAME = 120


@dataclass(frozen=True)
class Envelope:
    """En-têtes gardés d'un e-mail (FR-004)."""

    sender: str = ""
    sender_name: str = ""
    subject: str = ""
    sent_at: datetime | None = None
    message_key: str = ""

    def fields(self) -> dict:
        return {
            "sender": self.sender,
            "sender_name": self.sender_name,
            "subject": self.subject,
            "sent_at": self.sent_at,
            "message_key": self.message_key,
        }

    def writer(self) -> dict:
        """Ce qui dit de qui vient l'e-mail, et si c'est une réponse."""
        return {
            "sender": self.sender,
            "sender_name": self.sender_name,
            "subject": self.subject,
        }


NO_ENVELOPE = Envelope()


@dataclass
class Prepared:
    """Fichier contrôlé, prêt à écrire. Le texte lu sert aux propositions, jamais gardé."""

    content: object
    checked: CheckedFile
    sha256: str
    reading: str = Reading.NONE
    text: str = field(default="", repr=False)
    pages: int = 0
    protected: bool = False


@dataclass
class Bon:
    """Un bon à créer : son fichier, les photos reçues avec lui et, d'un PDF qui en porte plusieurs,
    le texte de ses seules pages et son rang (R01-8, D-755)."""

    item: Prepared
    photos: list[Prepared] = field(default_factory=list)
    text: str = field(default="", repr=False)
    part: int = 0
    parts: int = 0

    @property
    def sha256(self) -> str:
        """Empreinte du fichier ; du deuxième bon d'un PDF, la sienne et son rang : deux bons d'un
        même e-mail n'ont jamais la même, et le même PDF reçu deux fois se reconnaît."""
        if self.part < 2:
            return self.item.sha256
        return hashlib.sha256(f"{self.item.sha256}:{self.part}".encode()).hexdigest()


# Réception -------------------------------------------------------------------------------


def prepare(
    uploaded, *, fix_extension=False, read_deadline=None, read_wait=None, photo_wait=None
) -> Prepared:
    """Contrôle (type reconnu sur le contenu, taille, nom), photo réduite, PDF lu à part.

    Rien n'est écrit ; ValidationError en français simple si le fichier n'est pas admis.
    ``fix_extension`` : pièce jointe d'un e-mail, extension prise du contenu (R4).
    """
    checked = check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE, fix_extension=fix_extension)
    if checked.content_type == PDF:
        uploaded.seek(0)
        read = reading.read_pdf(uploaded.read(), wait=read_wait, deadline=read_deadline)
        return Prepared(
            uploaded,
            checked,
            checked.sha256,
            read.status,
            read.text,
            read.pages,
            read.protected,
        )
    if fix_extension:
        # La chaîne des photos refuse un nom dont l'extension ne correspond pas au contenu.
        uploaded.name = checked.original_name
    photo = photos.reduce(uploaded, wait=photo_wait)
    return Prepared(photo.as_file(), photo.checked, checked.sha256)


def _create(
    bon: Bon, name: str, *, source, actor, envelope, message, read: bool, problem=""
) -> ReceivedOrder:
    """Ligne d'un bon avec son fichier. ``message`` : le texte gardé de l'e-mail, montré au bureau ;
    ``read`` : il donne aussi des propositions, l'e-mail n'apportant que ce bon (D-447)."""
    text, cut = message
    item, photos = bon.item, len(bon.photos)
    proposal = proposals.propose(bon.text, body=text if read else "", **envelope.writer())
    order = ReceivedOrder.objects.create(
        source=source,
        file=name,
        original_name=item.checked.original_name,
        content_type=item.checked.content_type,
        size=item.checked.size,
        sha256=bon.sha256,
        reading=item.reading,
        protected=item.protected,
        part=bon.part,
        parts=bon.parts,
        problem=problem,
        message_text=text,
        message_cut=cut,
        uploaded_by=actor if source == Source.DEPOT else None,
        **envelope.fields(),
        **proposal.fields(),
    )
    more = f" (bon {bon.part} sur {bon.parts})" if bon.part else ""
    more += f", avec {photos} photo{'s' if photos > 1 else ''}" if photos else ""
    record(
        "bon.receive",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        new_value=f"{order.get_source_display()} : {order.original_name}{more}",
    )
    return order


def _accompany(order: ReceivedOrder, item: Prepared, name: str) -> ReceivedOrder:
    """Photo reçue avec un bon (R03-2) : une ligne à elle pour son fichier, sans rien de lu ; elle
    suit le bon partout et n'est dans aucune liste."""
    return ReceivedOrder.objects.create(
        main=order,
        source=order.source,
        received_at=order.received_at,
        file=name,
        original_name=item.checked.original_name,
        content_type=item.checked.content_type,
        size=item.checked.size,
        sha256=item.sha256,
        message_key=order.message_key,
    )


def _line(problem: str, *, envelope: Envelope, message, read: bool) -> ReceivedOrder:
    """E-mail sans fichier utilisable, ou pièce écartée à côté de plusieurs bons (FR-005)."""
    text, cut = message
    proposal = proposals.propose("", body=text if read else "", **envelope.writer())
    order = ReceivedOrder.objects.create(
        source=Source.EMAIL,
        problem=problem,
        message_text=text,
        message_cut=cut,
        **envelope.fields(),
        **proposal.fields(),
    )
    record(
        "bon.receive",
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        new_value=f"{order.get_source_display()} : {order.get_problem_display()}",
    )
    return order


# Ce qu'un e-mail peut compléter sur un bon déjà reçu : chaque valeur avec sa provenance.
READINGS = (
    ("urgent",),
    ("proposed_requester", "proposed_from"),
    ("proposed_reference",),
    (
        "proposed_street",
        "proposed_number",
        "proposed_postal_code",
        "proposed_city",
        "proposed_building",
        "address_read_from",
    ),
    ("proposed_contact_name", "proposed_contact_role", "contact_read_from"),
    ("proposed_contact_phone", "phone_read_from"),
    ("proposed_concierge_name", "proposed_concierge_phone", "concierge_read_from"),
    ("proposed_floor", "floor_read_from"),
    ("proposed_problem", "problem_read_from"),
)


def _complete_earlier(order: ReceivedOrder) -> None:
    """Le même PDF, déjà reçu et encore à traiter : il reçoit aussi le texte de cet e-mail, et ce
    qui s'y lit pour chaque champ resté vide (R03-5)."""
    if not order.sha256 or not order.message_text:
        return
    earlier = ReceivedOrder.objects.select_for_update().filter(
        main=None, status=OrderStatus.A_TRAITER, sha256=order.sha256, message_text=""
    )
    for other in earlier.exclude(pk=order.pk):
        other.message_text, other.message_cut = order.message_text, order.message_cut
        changed = ["message_text", "message_cut"]
        for names in READINGS:
            if not getattr(other, names[0]) and getattr(order, names[0]):
                for name in names:
                    setattr(other, name, getattr(order, name))
                changed += names
        other.save(update_fields=changed)


def announce(orders: list[ReceivedOrder], actor=None) -> None:
    """Le bureau est prévenu d'une réception, une fois, après la validation (D-239) : rien si
    elle est annulée. Une réception : un dépôt (``actor``, la personne qui a déposé), ou une
    relève de la boîte des bons, tous ses e-mails ensemble (``actor`` vide) ; jamais un e-mail
    à la fois, ni ses bons d'un côté et sa ligne « à vérifier » de l'autre (revue GStack)."""
    if orders:
        received = list(orders)
        transaction.on_commit(lambda: notify.orders_received(received, actor))


def _grouped(prepared: list[Prepared], source) -> list[list[Prepared]]:
    """Fichiers de chaque bon, le bon lui-même d'abord (R03-2, D-746). Un dépôt : un bon par
    fichier. Un e-mail : un bon par PDF ; ses photos vont avec son seul PDF, sinon elles font
    ensemble un seul bon."""
    if source != Source.EMAIL:
        return [[item] for item in prepared]
    pdfs = [[item] for item in prepared if item.checked.content_type == PDF]
    images = [item for item in prepared if item.checked.content_type != PDF]
    if images and len(pdfs) == 1:
        return [[*pdfs[0], *images]]
    return [*pdfs, images] if images else pdfs


def _bons(prepared: list[Prepared], source) -> list[Bon]:
    """Les bons à créer : un par groupe de fichiers, et un par bon d'un PDF qui en porte plusieurs ;
    les photos vont avec le premier."""
    found = []
    for item, *others in _grouped(prepared, source):
        inside = several.bons_in(item.text, item.pages)
        count = len(inside.texts)
        for rank, text in enumerate(inside.texts, start=1):
            bon = Bon(item, others if rank == 1 else [], text)
            if count > 1:
                bon.part, bon.parts = rank, count
            elif inside.maybe:
                bon.parts = 2  # peut-être : la page le dit, rien n'est coupé
            found.append(bon)
    return found


def store(
    prepared: list[Prepared],
    *,
    source,
    actor=None,
    envelope=NO_ENVELOPE,
    body: str = "",
    problem: str = "",
) -> list[ReceivedOrder]:
    """Fichiers écrits sous un nom tiré au hasard, puis lignes et journal en une transaction.
    Rend les bons de la liste, sans les photos qui les accompagnent.

    Un échec (dont un e-mail déjà reçu : contrainte unique, FR-006) efface les fichiers écrits.
    La réception (le dépôt, ou toute la relève) prévient le bureau ensuite : ``announce``.

    D'un e-mail, ``body`` est le texte et ``problem`` la raison d'une pièce écartée ou absente
    (R03-1, D-746). Le texte est toujours gardé et montré (5 000 caractères au plus) ; il ne donne
    des propositions que si l'e-mail n'apporte qu'un bon (D-447). La pièce écartée est dite sur ce
    seul bon ; sinon elle a sa ligne."""
    message = clean(body) if body else ("", False)
    bons = _bons(prepared, source)
    alone = len(bons) == 1
    written: list[list[str]] = []
    try:
        for bon in bons:
            written.append([])
            for item in (bon.item, *bon.photos):
                item.content.seek(0)  # le même PDF, écrit une fois pour chacun de ses bons
                name = save_upload(generated_name(FOLDER, item.checked), item.content)
                written[-1].append(name)
        with transaction.atomic():
            orders = []
            for bon, names in zip(bons, written, strict=True):
                order = _create(
                    bon,
                    names[0],
                    source=source,
                    actor=actor,
                    envelope=envelope,
                    message=message,
                    read=alone,
                    problem=problem if alone else "",
                )
                for item, name in zip(bon.photos, names[1:], strict=True):
                    _accompany(order, item, name)
                orders.append(order)
            if problem and not alone:
                orders.append(_line(problem, envelope=envelope, message=message, read=not bons))
            if alone:
                _complete_earlier(orders[0])
            return orders
    except BaseException:
        for names in written:
            for name in names:
                default_storage.delete(name)
        raise


def store_problem(problem: str, *, envelope: Envelope, body: str = "") -> ReceivedOrder:
    """E-mail sans fichier utilisable : une ligne à traiter, avec son texte (FR-005, D-746)."""
    return store([], source=Source.EMAIL, envelope=envelope, body=body, problem=problem)[0]


# Traitement ------------------------------------------------------------------------------


def _locked(order: ReceivedOrder, *expected: str) -> ReceivedOrder:
    """Le bon sous verrou, encore dans l'état attendu ; jamais une photo qui en accompagne un
    autre : elle suit le sien (R03-2)."""
    current = ReceivedOrder.objects.select_for_update().filter(pk=order.pk).first()
    if current is None:
        raise ValidationError(GONE_MESSAGE, code=GONE)
    if current.main_id:
        raise ReceivedOrder.DoesNotExist
    if current.status not in expected:
        status = current.get_status_display().lower()
        raise ValidationError(ALREADY_PROCESSED.format(status=status), code=PROCESSED)
    return current


def is_processed(pk: int) -> bool:
    return ReceivedOrder.objects.exclude(status=OrderStatus.A_TRAITER).filter(pk=pk).exists()


def no_file_message(order: ReceivedOrder) -> str:
    """Refus d'une action qui demande un fichier, selon ce que la ligne permet encore."""
    return NO_FILE_MESSAGE if order.can_create else ONLY_DISMISS_MESSAGE


def _require_file(order: ReceivedOrder) -> None:
    """« Rattacher » demande un fichier : il devient la pièce jointe « Bon de travail »."""
    if not order.has_file:
        raise ValidationError(no_file_message(order), code=NO_FILE)


def _require_creatable(order: ReceivedOrder) -> None:
    """« Créer l'intervention » : un fichier, ou le texte de l'e-mail (D-746)."""
    if not order.can_create:
        raise ValidationError(ONLY_DISMISS_MESSAGE, code=NO_FILE)


# Ce qu'un bon a écrit sur son intervention, et ce qu'il y avait avant (R06-1, R06-3, D-747).
GIVEN = (
    "given_reference",
    "replaced_reference",
    "given_contact",
    "replaced_contact",
    "replaced_contact_role",
)


# Ce qu'une photo reçue avec un bon garde pareil que lui.
FOLLOWED = ("status", "processed_at", "processed_by", "intervention", "dismiss_reason")


def _close(order: ReceivedOrder, status: str, *, actor, intervention=None, reason="") -> None:
    """Bon traité. Devenu une intervention ou rattaché, il perd le texte de l'e-mail et les
    propositions qui nomment une personne (D-446, R3) : l'intervention les porte désormais.
    Classé sans suite, il les garde jusqu'à la purge (« Remettre à traiter »)."""
    order.status = status
    order.processed_at = timezone.now()
    order.processed_by = actor
    order.intervention = intervention
    order.dismiss_reason = reason
    fields = ["status", "processed_at", "processed_by", "intervention", "dismiss_reason"]
    fields += GIVEN
    if status in (OrderStatus.DEMANDE, OrderStatus.RATTACHE):
        for name, value in ReceivedOrder.erased().items():
            setattr(order, name, value)
        fields += ReceivedOrder.PERSONAL_FIELDS
    order.save(update_fields=fields)
    _follow(order)


def _follow(order: ReceivedOrder) -> None:
    """Les photos reçues avec un bon ont toujours son état (R03-2) : même purge, mêmes droits."""
    order.companions.update(**{name: getattr(order, name) for name in FOLLOWED})


def remember_sender(order: ReceivedOrder, requester) -> None:
    """Régie retenue pour celui qui a écrit le bon reçu par e-mail (FR-016, D-173) : l'auteur d'un
    message transféré, jamais la personne du bureau qui l'a transféré (R04-5). Appelée avant que
    le texte de l'e-mail soit effacé.

    Une adresse qui a servi pour deux régies différentes ne propose plus rien (ambiguë)."""
    if requester is None or requester.kind != RequesterKind.REGIE:
        return
    message = proposals.message_of(order.message_text, order.subject, order.sender_name)
    writers = authors(order.sender, order.sender_name, message)
    longest = SenderMemory._meta.get_field("address").max_length
    if not writers or len(writers[0].address) > longest:  # lue dans le texte : rien à retenir
        return
    memory, created = SenderMemory.objects.get_or_create(
        address=writers[0].address, defaults={"requester": requester}
    )
    if not created and memory.requester_id != requester.pk and not memory.ambiguous:
        memory.ambiguous = True
        memory.save(update_fields=["ambiguous", "updated_at"])


def _sha256(handle) -> str:
    digest = hashlib.sha256()
    for chunk in handle.chunks():
        digest.update(chunk)
    handle.seek(0)
    return digest.hexdigest()


def _copy_to_attachment(order: ReceivedOrder, intervention, *, actor):
    """Le bon devient la pièce jointe « Bon de travail », non visible par le technicien (D-020) ;
    une photo reçue avec lui, un document « Bureau seulement » (D-643) : le bureau la montre s'il
    le veut, elle peut porter le nom de la régie."""
    with default_storage.open(order.file.name, "rb") as handle:
        name = order.original_name
        if len(name) > ATTACHMENT_NAME:
            suffix = PurePosixPath(name).suffix
            name = f"{name[: ATTACHMENT_NAME - len(suffix)]}{suffix}"
        checked = CheckedFile(order.content_type, order.size, _sha256(handle), name)
        kind = AttachmentKind.DOCUMENT if order.main_id else AttachmentKind.BON
        return attachments.add_attachment(
            intervention, handle, kind=kind, actor=actor, checked=checked
        )


def _move_files(
    order: ReceivedOrder, intervention, *, actor, documents=(), shown=None, has_prices=False
) -> list:
    """Copie du bon, des photos reçues avec lui et des autres documents en pièces jointes, après
    les écritures de la base.

    Une seule copie de chacun reste (FR-022) : les fichiers de « bons reçus » sont effacés après la
    validation de la transaction. Une erreur efface les copies déjà écrites (R5)."""
    stored: list[str] = []
    added = []
    try:
        for row in [order, *order.companions.exclude(file="").order_by("pk")]:
            attachment = _copy_to_attachment(row, intervention, actor=actor)
            added.append(attachment)
            stored.append(row.file.name)
            row.attachment = attachment
            row.file = ""
            row.save(update_fields=["attachment", "file"])
        added += attachments.add_all(
            intervention, documents, actor=actor, shown=shown, has_prices=has_prices
        )
    except BaseException:
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    transaction.on_commit(lambda: [default_storage.delete(name) for name in stored])
    return added


# Colonnes d'une demande sortie d'un e-mail qui en écrit plusieurs : ce qui dit d'où elle vient.
_ORIGIN = ("source", "received_at", "sender", "sender_name", "subject", "sent_at", "problem")
_ORIGIN += ("content_type", "size", "original_name", "uploaded_by")
# « Contact avec le client » (D-870).
CONTACT = ("no_answer_on", "message_left_on", "contact_note")


def _taken_out(order: ReceivedOrder, rank: int, number: str) -> ReceivedOrder:
    """Une des demandes d'un e-mail, sortie de lui pour devenir son intervention (R04-7, D-752) :
    un bon à elle, avec une copie des photos et du contact déjà noté avec le client (D-870).
    L'e-mail reste à traiter, avec son texte ; il propose maintenant la demande suivante."""
    values = {name: getattr(order, name) for name in (*_ORIGIN, *CONTACT)}
    part = ReceivedOrder(**values)
    offered.choose(order, rank)
    for name in ("requester", "from", "reference", "street", "number", "postal_code", "city"):
        setattr(part, f"proposed_{name}", getattr(order, f"proposed_{name}"))
    part.proposed_building, part.proposed_floor = order.proposed_building, order.proposed_floor
    copies: list[str] = []
    try:
        if order.has_file:
            part.file = _copied(order)
            copies.append(part.file.name)
        part.save()
        for photo in order.companions.exclude(file="").order_by("pk"):
            copy = ReceivedOrder(**{name: getattr(photo, name) for name in _ORIGIN}, main=part)
            copy.file = _copied(photo)
            copies.append(copy.file.name)
            copy.save()
        addresses = [dict(entry) for entry in order.proposed_addresses]
        addresses[rank - 1][DONE] = number
        order.proposed_addresses = addresses
        offered.choose(order, offered.asked(order, None))
        order.save()
    except BaseException:
        for name in copies:
            default_storage.delete(name)
        raise
    return part


def _copied(order: ReceivedOrder) -> str:
    """Copie du fichier d'un bon, sous un nouveau nom tiré au hasard."""
    checked = CheckedFile(order.content_type, order.size, order.sha256, order.original_name)
    with default_storage.open(order.file.name, "rb") as handle:
        return save_upload(generated_name(FOLDER, checked), handle)


@transaction.atomic
def create_request(
    order: ReceivedOrder,
    data: dict,
    documents=(),
    *,
    actor,
    shown=None,
    has_prices=False,
    rank: int = 0,
    keep: bool = False,
):
    """« Créer la demande » (FR-016) : demande, bon traité, expéditeur retenu, pièces jointes ;
    « Montré au technicien » et « Contient des prix » valent pour les autres documents (D-643).
    ``rank`` : l'adresse choisie, quand le bon en écrit plusieurs ; ``keep`` : l'e-mail reste à
    traiter pour ses autres demandes (R04-7).

    Retourne la demande et les pièces jointes ajoutées : le bon d'abord, s'il a un fichier, puis
    les photos reçues avec lui (D-746)."""
    order = _locked(order, OrderStatus.A_TRAITER)
    _require_creatable(order)
    if offered.number_of(order, rank):
        raise ValidationError(ALREADY_CREATED, code=PROCESSED)
    intervention = interventions.submit_request(data, actor=actor)
    remember_sender(order, intervention.requester)
    chosen = {"shown": shown, "has_prices": has_prices}
    if not (keep and offered.left(order, rank)):
        return intervention, _become(order, intervention, documents, actor=actor, **chosen)
    order = _taken_out(order, rank, intervention.number)
    copies = [row.file.name for row in (order, *order.companions.all()) if row.file]
    try:
        return intervention, _become(order, intervention, documents, actor=actor, **chosen)
    except BaseException:
        # Un document refusé : la demande n'est pas créée, ses copies des photos non plus.
        for name in copies:
            default_storage.delete(name)
        raise


def _become(order: ReceivedOrder, intervention, documents, *, actor, **chosen) -> list:
    """Le bon devient cette intervention ; rend ses pièces jointes."""
    order.given_reference, order.replaced_reference = intervention.work_order_ref, ""
    _close(order, OrderStatus.DEMANDE, actor=actor, intervention=intervention)
    record(
        "bon.demand",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        new_value=intervention.number,
    )
    if not order.has_file:
        return attachments.add_all(intervention, documents, actor=actor, **chosen)
    return _move_files(order, intervention, actor=actor, documents=documents, **chosen)


@dataclass(frozen=True)
class ReadContact:
    """Contact sur place lu dans un bon, tel que « Rattacher » le propose (R06-3)."""

    name: str
    phone: str = ""
    role: str = ""


def read_contact(order: ReceivedOrder) -> ReadContact | None:
    if not order.proposed_contact_name:
        return None
    return ReadContact(
        order.proposed_contact_name, order.proposed_contact_phone, order.proposed_contact_role
    )


@transaction.atomic
def attach(
    order: ReceivedOrder,
    intervention,
    reference: str = "",
    *,
    actor,
    contact: ReadContact | None = None,
):
    """« Rattacher à une demande » (FR-017) : le bon devient sa pièce jointe « Bon de travail » ;
    ``contact`` : le contact lu sur le bon, que le bureau a choisi d'écrire (R06-3).

    Ce que le bon écrit, et ce qu'il remplace, restent notés sur lui : « Détacher » défait le tout
    (R06-1, D-747)."""
    # L'intervention d'abord, comme « Détacher » : les deux gestes s'attendent, sans se bloquer.
    before = Intervention.objects.select_for_update().get(pk=intervention.pk)
    order = _locked(order, OrderStatus.A_TRAITER)
    _require_file(order)
    reference = reference.strip()
    order.replaced_reference = before.work_order_ref
    if reference and reference != before.work_order_ref:
        order.given_reference = reference
        interventions.set_work_order_ref(before, reference, actor=actor)
    if contact is not None:
        after = interventions.set_onsite_contact(
            before, name=contact.name, phone=contact.phone, role=contact.role, actor=actor
        )
        if after.onsite_contact_id != before.onsite_contact_id:
            order.given_contact = after.onsite_contact
            order.replaced_contact = before.onsite_contact
            order.replaced_contact_role = before.onsite_contact_role
    remember_sender(order, intervention.requester)
    _close(order, OrderStatus.RATTACHE, actor=actor, intervention=intervention)
    record(
        "bon.attach",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        new_value=intervention.number,
    )
    return _move_files(order, intervention, actor=actor)[0]


@transaction.atomic
def dismiss(order: ReceivedOrder, reason: str, *, actor) -> ReceivedOrder:
    """« Classer sans suite » avec un motif (FR-018) ; le fichier reste jusqu'à la purge."""
    reason = " ".join(str(reason or "").split())[:200]
    if not reason:
        raise ValidationError("Indiquez le motif.", code="required")
    order = _locked(order, OrderStatus.A_TRAITER)
    _close(order, OrderStatus.SANS_SUITE, actor=actor, reason=reason)
    record(
        "bon.dismiss", actor=actor, object_type=OBJECT_TYPE, object_id=order.pk, new_value=reason
    )
    return order


@transaction.atomic
def restore(order: ReceivedOrder, *, actor) -> ReceivedOrder:
    """« Remettre à traiter » un bon classé sans suite (FR-018)."""
    order = _locked(order, OrderStatus.SANS_SUITE)
    reason = order.dismiss_reason
    order.status = OrderStatus.A_TRAITER
    order.processed_at = None
    order.processed_by = None
    order.dismiss_reason = ""
    order.save(update_fields=["status", "processed_at", "processed_by", "dismiss_reason"])
    _follow(order)
    record(
        "bon.restore", actor=actor, object_type=OBJECT_TYPE, object_id=order.pk, old_value=reason
    )
    return order


def joined_attachment(order: ReceivedOrder):
    """La pièce jointe « Bon de travail » d'un bon rattaché ou devenu une intervention, tant
    qu'elle n'est pas retirée ; sinon rien (« Détacher ce bon » n'est alors pas proposé)."""
    if order.status not in (OrderStatus.RATTACHE, OrderStatus.DEMANDE) or not order.attachment_id:
        return None
    return Attachment.objects.filter(pk=order.attachment_id, removed_at__isnull=True).first()


def _copy_back(order: ReceivedOrder, attachment) -> str:
    """Copie de la pièce jointe dans les « bons reçus », sous un nouveau nom tiré au hasard."""
    checked = CheckedFile(order.content_type, order.size, order.sha256, order.original_name)
    with default_storage.open(attachment.file.name, "rb") as handle:
        return save_upload(generated_name(FOLDER, checked), handle)


def _brought_reference(order: ReceivedOrder) -> str:
    """Référence écrite par ce bon sur son intervention. Un bon traité avant la recette du
    22.12.2026 n'en gardait pas la trace : c'est alors celle lue sur lui."""
    if order.given_reference or order.replaced_reference:
        return order.given_reference
    return order.proposed_reference


def detach_effects(order: ReceivedOrder) -> list[str]:
    """Ce que « Détacher » change sur l'intervention (R06-1, D-747), en phrases : montrées avant
    le choix, et redites après."""
    job = order.intervention
    number, current, given = job.number, job.work_order_ref, _brought_reference(order)
    said = []
    if current and given == current:
        back = order.replaced_reference
        said.append(
            f"La référence {current} est retirée de {number}"
            + (f" : {back} y revient." if back else ".")
        )
    elif current and given:
        said.append(f"La référence de {number}, changée depuis à la main, reste {current}.")
    elif current:
        said.append(f"La référence {current} reste sur {number}.")
    if order.given_contact_id and order.given_contact_id == job.onsite_contact_id:
        back = " : celui d'avant y revient." if order.replaced_contact_id else "."
        said.append(f"Le contact ajouté avec ce bon est retiré aussi{back}")
    return said


def _read_again(order: ReceivedOrder) -> reading.PdfText | None:
    """Texte du PDF d'un bon à détacher (R06-2), relu avant toute écriture : la lecture peut durer
    quelques secondes. Rien pour une photo, ni quand le fichier ou le tour de lecture manque."""
    attachment = joined_attachment(order)
    if attachment is None or not order.is_pdf:
        return None
    try:
        with default_storage.open(attachment.file.name, "rb") as handle:
            read = reading.read_pdf(handle.read(), deadline=time.monotonic() + READ_AGAIN)
    except FileNotFoundError:
        return None
    return read if read.status == reading.FOUND else None


def detach(order: ReceivedOrder, *, actor) -> ReceivedOrder:
    """« Détacher ce bon » (décision 25 du plan commun, D-442) : un bon rattaché, ou devenu une
    intervention, revient « À traiter » avec son fichier et ce qui se lit dans son PDF (R06-2).

    Sa pièce jointe « Bon de travail » est retirée de l'intervention (la ligne et le journal
    restent, comme « Retirer », FR-028), avec la référence et le contact qu'il y avait écrits
    (R06-1, D-747) ; ses autres pièces ne changent pas. Le fichier est recopié avant les écritures
    de la base et effacé si elles échouent ; une copie restée sans ligne part avec la purge de
    nuit (R5)."""
    order = ReceivedOrder.objects.get(pk=order.pk)
    text = _read_again(order)
    with transaction.atomic():
        return _detach(order, text, actor)


def _undo(order: ReceivedOrder, actor) -> None:
    """Référence et contact écrits par ce bon : ce qu'il y avait avant revient. Un bon rattaché
    après lui à la même intervention ne remettra pas non plus ce qui vient d'en partir."""
    given, before = _brought_reference(order), order.replaced_reference
    contact = (order.given_contact, order.replaced_contact, order.replaced_contact_role)
    interventions.take_back(
        order.intervention, reference=(given, before), contact=contact, actor=actor
    )
    others = ReceivedOrder.objects.filter(intervention=order.intervention).exclude(pk=order.pk)
    if order.given_reference:
        others.filter(replaced_reference=order.given_reference).update(replaced_reference=before)
    if order.given_contact_id:
        others.filter(replaced_contact=order.given_contact).update(
            replaced_contact=order.replaced_contact,
            replaced_contact_role=order.replaced_contact_role,
        )


def _photos_back(order: ReceivedOrder, stored: list[str]) -> list:
    """Les photos reçues avec le bon reviennent avec lui ; celles retirées à la main de
    l'intervention restent retirées. Rend les pièces à retirer de l'intervention."""
    joined = []
    for photo in order.companions.select_for_update(of=("self",)).order_by("pk"):
        attachment = (
            Attachment.objects.select_for_update()
            .filter(pk=photo.attachment_id, removed_at__isnull=True)
            .first()
        )
        if attachment is None:
            photo.delete()
            continue
        photo.file = _copy_back(photo, attachment)
        stored.append(photo.file.name)
        photo.attachment = None
        photo.save(update_fields=["file", "attachment"])
        joined.append(attachment)
    return joined


def _detach(order: ReceivedOrder, text, actor) -> ReceivedOrder:
    # L'intervention d'abord : deux bons de la même intervention se détachent l'un après l'autre.
    intervention = Intervention.objects.select_for_update().filter(pk=order.intervention_id)
    intervention = intervention.first()
    order = ReceivedOrder.objects.select_for_update(of=("self",)).get(pk=order.pk, main=None)
    joined = order.status in (OrderStatus.RATTACHE, OrderStatus.DEMANDE)
    if not joined or intervention is None or order.intervention_id != intervention.pk:
        raise ValidationError(NOT_ATTACHED_MESSAGE, code=NOT_ATTACHED)
    attachment = (
        Attachment.objects.select_for_update()
        .filter(pk=order.attachment_id, removed_at__isnull=True)
        .first()
    )
    if attachment is None:
        raise ValidationError(FILE_REMOVED, code=NOT_ATTACHED)
    stored = [_copy_back(order, attachment)]
    try:
        _undo(order, actor)
        if text is not None:
            # D'un PDF qui porte plusieurs bons, les seules pages de celui-ci (R01-8).
            pages = several.bons_in(text.text, text.pages).texts
            own = pages[order.part - 1] if 0 < order.part <= len(pages) > 1 else text.text
            read = proposals.propose(
                own, order.sender, sender_name=order.sender_name, subject=order.subject
            )
            for name, value in read.fields().items():
                setattr(order, name, value)
        order.status = OrderStatus.A_TRAITER
        order.processed_at = None
        order.processed_by = None
        order.intervention = None
        order.attachment = None
        order.given_reference = order.replaced_reference = order.replaced_contact_role = ""
        order.given_contact = order.replaced_contact = None
        order.file = stored[0]
        order.save()
        for piece in [attachment, *_photos_back(order, stored)]:
            attachments.remove_attachment(piece, actor=actor)
        _follow(order)
        record(
            "bon.detach",
            actor=actor,
            object_type=OBJECT_TYPE,
            object_id=order.pk,
            old_value=intervention.number,
        )
    except BaseException:
        for name in stored:
            default_storage.delete(name)
        raise
    return order


@transaction.atomic
def delete(order: ReceivedOrder, *, actor) -> None:
    """« Supprimer » un bon ajouté par erreur, encore à traiter (D-867) : sa ligne, les photos
    reçues avec lui, puis tous leurs fichiers une fois la transaction validée. Le journal garde
    la provenance, jamais un nom ni un texte ; l'e-mail ne le ramène pas à une autre relève."""
    order = _locked(order, OrderStatus.A_TRAITER)
    rows = [order, *order.companions.select_for_update().order_by("pk")]
    files = [row.file.name for row in rows if row.file]
    if order.message_key:
        DeletedEmail.objects.get_or_create(message_key=order.message_key)
    record(
        "bon.delete",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        old_value=order.get_source_display(),
    )
    order.delete()
    transaction.on_commit(lambda: [default_storage.delete(name) for name in files])


def note_contact(order: ReceivedOrder, values: dict, *, actor) -> None:
    """« Contact avec le client » (D-870), dans tous les états du bon ; ``order`` est déjà sous
    verrou (``apps/core/seen.locked``). Le journal garde les dates, jamais le texte de la note."""
    before = _contact_told(order)
    changed = [name for name in CONTACT if getattr(order, name) != values[name]]
    if not changed:
        return
    for name in changed:
        setattr(order, name, values[name])
    order.save(update_fields=changed)
    record(
        "bon.contact",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=order.pk,
        old_value=before,
        new_value=_contact_told(order) + (" (note changée)" if "contact_note" in changed else ""),
    )


def _contact_told(order: ReceivedOrder) -> str:
    said = [
        f"{label} le {day:%d.%m.%Y}"
        for label, day in (
            ("sans réponse", order.no_answer_on),
            ("message laissé", order.message_left_on),
        )
        if day
    ]
    return ", ".join(said) or "aucune date"


def is_known_email(message_key: str) -> bool:
    """E-mail déjà reçu : un de ses bons est là, ou le bureau l'a supprimé. Dans cet ordre : une
    suppression validée entre les deux lectures est vue par la seconde."""
    return (
        ReceivedOrder.objects.filter(message_key=message_key).exists()
        or DeletedEmail.objects.filter(message_key=message_key).exists()
    )


# Conservation ----------------------------------------------------------------------------


def _orphans(now: datetime) -> list[str]:
    """Fichiers de « bons reçus » de plus de 2 jours qu'aucune ligne ne nomme (R5)."""
    try:
        years, _ = default_storage.listdir(FOLDER)
    except FileNotFoundError:
        return []
    candidates = []
    for year in years:
        _, names = default_storage.listdir(f"{FOLDER}/{year}")
        for name in names:
            path = f"{FOLDER}/{year}/{name}"
            if default_storage.get_modified_time(path) < now - ORPHAN_AGE:
                candidates.append(path)
    named = set(ReceivedOrder.objects.filter(file__in=candidates).values_list("file", flat=True))
    return [path for path in candidates if path not in named]


def _empty_processed() -> int:
    """Bons traités qui gardent un texte ou une proposition personnelle (traités par la
    version d'avant pendant une mise en ligne, D-071) : vidés ; seul leur nombre est dit."""
    erased = ReceivedOrder.erased()
    return (
        ReceivedOrder.objects.filter(status__in=(OrderStatus.DEMANDE, OrderStatus.RATTACHE))
        .exclude(**erased)
        .update(**erased)
    )


def purge(now: datetime | None = None) -> str:
    """Purge de nuit (D-177) : bons sans suite classés depuis plus de 90 jours (ligne, puis
    fichier après la transaction), fichiers restés sans ligne, et texte et propositions
    personnelles restés sur un bon traité (spéc. 026, R3)."""
    now = now or timezone.now()
    with transaction.atomic():
        rows = list(
            ReceivedOrder.objects.select_for_update()
            .filter(status=OrderStatus.SANS_SUITE, processed_at__lt=now - RETENTION)
            .values_list("pk", "file", "main")
        )
        files = [name for _, name, _ in rows if name]
        # Les photos reçues avec un bon partent avec lui, sans être comptées comme des bons.
        count = sum(1 for _, _, main in rows if main is None)
        ReceivedOrder.objects.filter(pk__in=[pk for pk, _, _ in rows]).delete()
        if rows:
            record("bon.purge", object_type=OBJECT_TYPE, new_value=count)
            transaction.on_commit(lambda: [default_storage.delete(name) for name in files])
        emptied = _empty_processed()
        DeletedEmail.objects.filter(deleted_at__lt=now - RETENTION).delete()
    orphans = _orphans(now)
    for path in orphans:
        default_storage.delete(path)
    if not count and not orphans and not emptied:
        return ""
    return (
        f"Bons reçus : {count} bon(s) sans suite de plus de 90 jours effacé(s) ; "
        f"{len(orphans)} fichier(s) sans ligne effacé(s) ; "
        f"{emptied} bon(s) traité(s) vidé(s) de leur texte et de leurs propositions."
    )
