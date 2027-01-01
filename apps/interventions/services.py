"""Création, modification et planification d'une demande (FR-021 à FR-025, FR-031, FR-044, FR-047).

Les éléments inconnus du répertoire sont créés à l'enregistrement (D-023 à D-025) ; tout est
journalisé dans la même transaction que la modification.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import record
from apps.core.seen import reopen
from apps.directory import normalize
from apps.directory import services as directory
from apps.directory.models import Person, RequesterKind

from . import absences, extensions, planning
from .access import check_office
from .appointments import Appointment, AppointmentSlot
from .models import (
    FIELD_OPEN,
    Assignment,
    ContactRole,
    Intervention,
    InterventionCounter,
    Kind,
    OnsiteContact,
    Priority,
    Status,
)
from .text import clean_reference, moment_label, squeeze

# Après un refus, un lien rouvre la page dans sa dernière version (liste C2, D-665).
STALE = reopen(
    "Cette intervention a été modifiée par quelqu'un d'autre pendant que vous la corrigiez : "
    "refaites votre correction sur sa dernière version."
)

# Éléments d'une demande modifiables en L1, journalisés avec avant et après (FR-044).
EDITABLE = (
    "requester",
    "location",
    "onsite_contact",
    "onsite_contact_role",
    "invoice_recipient",
    "work_order_ref",
    "subject",  # F1, D-190 : l'objet se modifie à tout statut (FR-001)
    "description",
    "priority",
)


STALE_PLANNING = reopen(
    "Cette intervention a été modifiée par quelqu'un d'autre entre-temps : rien n'est enregistré. "
    "Refaites votre planification sur sa dernière version."
)
# Rendez-vous modifiable : à planifier, planifiée, en cours (D-032, D-043), ou à poursuivre,
# pour la reprogrammer (D-044).
PLANNABLE = (Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE)
IN_PROGRESS_KEEPS = (
    "Une intervention « En cours » garde au moins un jour et un intervenant. Pour l'arrêter, "
    "l'intervenant la met « À poursuivre »."
)
RESCHEDULE_NEEDS = (
    "Pour la reprogrammer, choisissez un jour et au moins un intervenant : rien n'est "
    "enregistré, elle reste « À poursuivre »."
)


class StaleVersionError(ValidationError):
    """La demande a changé depuis l'ouverture de l'écran (FR-047)."""


class RunningTimerError(ValidationError):
    """Le chronomètre d'un intervenant retiré tourne encore (D-900) : rien n'est enregistré avant
    l'accord du bureau, donné pour ``subject``, ce chronomètre et ce qu'il devient."""

    def __init__(self, text: str, *, label: str, subject: str):
        super().__init__(text)
        self.label, self.subject = label, subject


class NotPlannableError(ValidationError):
    """La demande a passé l'étape du planning (en cours, terminée, annulée…)."""


def not_plannable_message(intervention) -> str:
    return (
        f"L'intervention {intervention.number} ne se planifie plus : "
        f"elle est « {intervention.get_status_display()} »."
    )


def allocate_number(day: date | None = None) -> str:
    """Numéro « AAAA-NNNN » : année du jour à Zurich, suite propre à chaque année."""
    day = day or timezone.localdate()
    with transaction.atomic():
        # Ligne de l'année verrouillée : deux créations simultanées ont deux numéros distincts.
        counter, _ = InterventionCounter.objects.select_for_update().get_or_create(year=day.year)
        counter.last_number += 1
        counter.save(update_fields=["last_number"])
    return f"{day.year}-{counter.last_number:04d}"


@transaction.atomic
def create_intervention(
    *,
    actor,
    requester,
    location,
    description,
    priority=Priority.NORMAL,
    onsite_contact=None,
    onsite_contact_role="",
    more_contacts=(),
    invoice_recipient=None,
    work_order_ref="",
    subject="",
    kind=Kind.DEPANNAGE,
    due_date=None,
    by_system=False,
) -> Intervention:
    """Seule façon de créer une demande : formulaire du bureau, bon reçu, entretien périodique
    (``kind`` et ``due_date``, F14 ; le formulaire de la V1 ne les montre pas). ``by_system`` :
    personne ne l'a saisie, le journal dit « Système » (R08-4, D-779)."""
    intervention = Intervention.objects.create(
        number=allocate_number(),
        requester=requester,
        location=location,
        onsite_contact=onsite_contact,
        onsite_contact_role=onsite_contact_role if onsite_contact else "",
        invoice_recipient=invoice_recipient,
        work_order_ref=work_order_ref.strip(),
        subject=squeeze(subject),
        description=description.strip(),
        priority=priority,
        kind=kind,
        due_date=due_date,
        created_by=actor,
    )
    _keep_more(intervention, more_contacts)
    record(
        "intervention.create",
        actor=None if by_system else actor,
        object_type="intervention",
        object_id=intervention.pk,
        new_value=intervention.number,
    )
    return intervention


def _known_contacts(location):
    """Les contacts des demandes de cet immeuble, repris avant de créer une personne (D-023)."""
    building = location.building
    first = Intervention.objects.filter(location__building=building).values("onsite_contact")
    others = OnsiteContact.objects.filter(intervention__location__building=building)
    known = Q(pk__in=first) | Q(pk__in=others.values("person"))
    return Person.objects.filter(known).values("pk")


# Contacts sur place après le premier (D-872) : des couples (personne, rôle), dans l'ordre.


def _more(intervention) -> list[tuple]:
    return [
        (more.person, more.role) for more in intervention.more_contacts.select_related("person")
    ]


def _keep_more(intervention, contacts) -> None:
    """Les contacts suivants d'une intervention verrouillée, ou qui vient d'être créée."""
    intervention.more_contacts.all().delete()
    OnsiteContact.objects.bulk_create(
        OnsiteContact(intervention=intervention, person=person, role=role, position=position)
        for position, (person, role) in enumerate(contacts, start=2)
    )


def _more_text(contacts) -> str:
    return ", ".join(f"{person.name} ({ContactRole(role).label})" for person, role in contacts)


def _change_more(current, before: list[tuple], after: list[tuple], actor) -> None:
    """Contacts suivants changés, avec leur ligne au journal, comme le premier (FR-044)."""
    _keep_more(current, after)
    record(
        "intervention.update",
        actor=actor,
        object_type="intervention",
        object_id=current.pk,
        field="more_contacts",
        old_value=_more_text(before),
        new_value=_more_text(after),
    )


def _once(contacts) -> list[tuple]:
    """Jamais deux fois la même personne : sa première place, avec son rôle, reste."""
    return list({person.pk: (person, role) for person, role in reversed(contacts)}.values())[::-1]


@transaction.atomic
def create_closed_intervention(
    *, actor, requester, location, description, day, invoice_ref="", occupant=""
):
    """Intervention déjà faite, importée d'un tableur (lot L7, D-472, D-476, D-478).

    Seule création d'une intervention close, appelée par l'import seulement
    (``tests/test_boundaries.py``) : « Terminée » sans numéro de facture, « Facturée » avec,
    par la règle de la saisie (D-045) ; numéro de l'année du jour d'intervention ; demande datée
    du début de ce jour, heure suisse ; rendez-vous d'un jour, sans intervenant ; objet vide, le
    travail en description ; ``occupant`` : le contact sur place, sans toucher à qui habite là au
    répertoire (D-823, comme D-024). Une seule entrée de journal « Importée », avec l'auteur et
    l'instant de l'import : ni création ni changement de statut au journal, aucune notification.
    """
    check_office(actor)
    reference = clean_reference(invoice_ref) if squeeze(invoice_ref) else ""
    contact = None
    if occupant := squeeze(occupant):
        contact, _ = directory.find_or_create_person(
            name=occupant, location=location, also_known=_known_contacts(location), actor=actor
        )
    intervention = Intervention.objects.create(
        number=allocate_number(day),
        onsite_contact=contact,
        onsite_contact_role=ContactRole.OCCUPANT if contact else "",
        requester=requester,
        location=location,
        description=description.strip(),
        status=Status.FACTUREE if reference else Status.TERMINEE,
        invoice_ref=reference,
        created_by=actor,
        created_at=timezone.make_aware(datetime.combine(day, time.min)),
        appointment_start_date=day,
        appointment_end_date=day,
        appointment_slot=AppointmentSlot.JOURNEE,
    )
    record(
        "intervention.import",
        actor=actor,
        object_type="intervention",
        object_id=intervention.pk,
        new_value=intervention.number,
    )
    return intervention


def _contact(data: dict, requester, location, actor):
    """Contact choisi, ou repris parmi les occupants du lieu et les contacts de l'immeuble ; avec
    « C'est le demandeur » (D-735), la personne du demandeur, sans l'écrire deux fois."""
    if data.get("contact_is_requester"):
        return directory.requester_on_site(
            requester,
            # Le téléphone écrit ne compte que pour un demandeur écrit : c'est celui de la case.
            phone="" if data["requester"] else data["requester_phone"],
            chosen=data["contact"],
            location=location,
            also_known=_known_contacts(location),
            actor=actor,
        )
    return _written_contact(
        data["contact"], data["contact_name"], data["contact_phone"], location, actor
    )


def _written_contact(chosen, name: str, phone: str, location, actor):
    """La personne choisie, sinon celle écrite, reprise ou créée ; rien si rien n'est écrit."""
    if chosen is not None or not name:
        return chosen
    return directory.find_or_create_person(
        name=name,
        phone=phone,
        location=location,
        also_known=_known_contacts(location),
        actor=actor,
    )[0]


def _contacts(data: dict, requester, location, actor) -> list[tuple]:
    """Contacts sur place dans l'ordre du formulaire (D-872). Sans premier contact, le suivant
    prend sa place."""
    found = [(_contact(data, requester, location, actor), data["contact_role"])]
    found += [
        (_written_contact(more.person, more.name, more.phone, location, actor), more.role)
        for more in data.get("more_contacts", ())
    ]
    return _once([(person, role or ContactRole.AUTRE) for person, role in found if person])


def resolve_parties(data: dict, *, actor) -> dict:
    """Demandeur, lieu, contact et destinataire : choisis, repris ou créés (D-023 à D-025)."""
    requester = (
        data["requester"]
        or (
            directory.find_or_create_requester(
                kind=data["requester_kind"],
                name=data["requester_name"],
                phone=data["requester_phone"],
                email=data["requester_email"],
                actor=actor,
            )[0]
        )
    )
    location = data["location"]
    if location is None:
        building = (
            data["building"]
            or (
                directory.find_or_create_building(
                    street=data["street"],
                    number=data["number"],
                    postal_code=data["postal_code"],
                    city=data["city"],
                    # Nouvel immeuble demandé par une régie : géré par elle (D-025).
                    managing_agency=requester if requester.kind == RequesterKind.REGIE else None,
                    actor=actor,
                )[0]
            )
        )
        location = directory.find_or_create_location(
            building=building,
            kind=data["location_kind"],
            floor=data["floor"],
            designation=data["designation"],
            actor=actor,
        )[0]
    contacts = _contacts(data, requester, location, actor)
    for person, role in contacts:
        if role == ContactRole.OCCUPANT:
            # Logement sans occupant : le contact « occupant » le devient (D-024).
            directory.occupy_if_vacant(
                location=location, person=person, start_date=timezone.localdate(), actor=actor
            )
            break
    contact, contact_role = contacts[0] if contacts else (None, "")
    invoice = data["invoice"]
    if invoice is None and data["invoice_name"]:
        invoice = directory.find_or_create_requester(
            kind=data["invoice_kind"],
            name=data["invoice_name"],
            phone=data["invoice_phone"],
            email=data["invoice_email"],
            actor=actor,
        )[0]
    return {
        "requester": requester,
        "location": location,
        "onsite_contact": contact,
        "onsite_contact_role": contact_role,
        "more_contacts": contacts[1:],
        "invoice_recipient": None if invoice == requester else invoice,
    }


def keep_concierge(data: dict, parties: dict, *, actor) -> bool:
    """Concierge de l'immeuble (spéc. 023, FR-025, D-616) : celui du formulaire, sinon le
    premier contact enregistré avec le rôle « Concierge » si l'immeuble n'en a pas. Un champ vide ne
    le retire pas : cela se fait dans « Modifier l'immeuble ». Vrai si l'immeuble a changé."""
    building = parties["location"].building
    person, name = data.get("concierge"), data.get("concierge_name", "")
    if person is None and not name:
        if building.concierge_id:
            return False
        first = (parties["onsite_contact"], parties["onsite_contact_role"])
        contacts = [first, *parties["more_contacts"]]
        person = next((one for one, role in contacts if role == ContactRole.CONCIERGE), None)
        if person is None:
            return False
    return directory.set_concierge(
        building, actor=actor, person=person, name=name, phone=data.get("concierge_phone", "")
    )


@transaction.atomic
def submit_request(data: dict, *, actor) -> Intervention:
    """Nouvelle demande saisie sur un seul écran (FR-021, FR-024)."""
    parties = resolve_parties(data, actor=actor)
    keep_concierge(data, parties, actor=actor)
    return create_intervention(
        actor=actor,
        description=data["description"],
        priority=data["priority"],
        work_order_ref=data["work_order_ref"],
        subject=data.get("subject", ""),
        **parties,
    )


@transaction.atomic
def set_work_order_ref(intervention, reference: str, *, actor) -> bool:
    """Référence du bon reçu plus tard, sur la même intervention (FR-025, US2-7)."""
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    reference = reference.strip()
    if not reference or current.work_order_ref == reference:
        return False
    _write(current, {"work_order_ref": reference}, actor)
    return True


@transaction.atomic
def set_onsite_contact(intervention, *, name: str, phone: str, role: str, actor):
    """Contact sur place écrit par un bon reçu plus tard (recette du 22.12.2026, R06-3, D-747) : la
    personne connue du lieu, sinon une nouvelle. Rend l'intervention relue ; le logement garde ses
    occupants : « Détacher ce bon » défait tout ce que ce choix a fait. Déjà un des contacts
    suivants : rien ne change ; sinon ils restent (D-872)."""
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if any(one.name_key == normalize.name_key(name) for one, _ in _more(current)):
        return current
    data = {"contact": None, "contact_name": name, "contact_phone": phone}
    person = _contact(data, current.requester, current.location, actor)
    if person is not None and person.pk != current.onsite_contact_id:
        role = role or ContactRole.OCCUPANT
        _write(current, {"onsite_contact": person, "onsite_contact_role": role}, actor)
    return current


@transaction.atomic
def take_back(intervention, *, reference=("", ""), contact=(None, None, ""), actor) -> list[str]:
    """« Détacher » un bon (recette du 22.12.2026, R06-1, D-747) : ce qu'il avait écrit s'en va et
    ce qu'il y avait avant revient ; changé à la main depuis, rien ne bouge. Rend les champs remis.

    ``reference`` : celle du bon, celle d'avant ; ``contact`` : celui du bon, celui d'avant et son
    rôle."""
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    changes: dict = {}
    given, before = reference
    if given and given != before and current.work_order_ref == given:
        changes["work_order_ref"] = before
    person, former, role = contact
    if person is not None and current.onsite_contact_id == person.pk:
        more = _more(current)
        # Sans contact d'avant, le suivant prend sa place ; celui d'avant n'y est pas deux fois.
        if former is None and more:
            former, role = more[0]
        changes |= {"onsite_contact": former, "onsite_contact_role": role if former else ""}
        kept = [(one, its) for one, its in more if one != former]
        if kept != more:
            _change_more(current, more, kept, actor)
    if changes:
        _write(current, changes, actor)
    return list(changes)


def _write(current, changes: dict, actor) -> None:
    """Valeurs changées sur une intervention verrouillée, journalisées une par une."""
    before = {name: getattr(current, name) for name in changes}
    for name, value in changes.items():
        setattr(current, name, value)
    current.version += 1
    current.save(update_fields=[*changes, "version", "updated_at"])
    for name, value in changes.items():
        if before[name] != value:
            record(
                "intervention.update",
                actor=actor,
                object_type="intervention",
                object_id=current.pk,
                field=name,
                old_value=_shown(current, name, before[name]),
                new_value=_shown(current, name, value),
            )


def _shown(intervention, name, value) -> str:
    return directory.display_value(intervention, name, value)


@transaction.atomic
def update_request(intervention, data: dict, *, version: int, actor) -> list[str]:
    """Correction d'une demande, journalisée élément par élément ; jamais d'écrasement."""
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if current.version != version:
        raise StaleVersionError(STALE)
    before = {name: getattr(current, name) for name in EDITABLE}
    more_before = _more(current)
    changes = resolve_parties(data, actor=actor)
    # Le concierge est celui de l'immeuble : changé seul, la correction est tout de même faite.
    concierge = keep_concierge(data, changes, actor=actor)
    more = changes.pop("more_contacts")
    changes.update(
        work_order_ref=data["work_order_ref"].strip(),
        subject=squeeze(data.get("subject", "")),
        description=data["description"].strip(),
        priority=data["priority"],
    )
    for name, value in changes.items():
        setattr(current, name, value)
    changed = [name for name in EDITABLE if getattr(current, name) != before[name]]
    if not changed and more == more_before:
        return ["concierge"] if concierge else []
    current.version += 1
    current.save()
    for name in changed:
        record(
            "intervention.update",
            actor=actor,
            object_type="intervention",
            object_id=current.pk,
            field=name,
            old_value=_shown(current, name, before[name]),
            new_value=_shown(current, name, getattr(current, name)),
        )
    if more != more_before:
        _change_more(current, more_before, more, actor)
        changed.append("more_contacts")
    if "location" in changed and current.status in FIELD_OPEN:
        _tell_new_place(current, before["location"], actor)
    return changed


def _place_text(location) -> str:
    street, place = location.building.street_line, location.place
    return f"{street} ({place})" if place else street


def _tell_new_place(current, old_location, actor) -> None:
    """Lieu d'une intervention planifiée ou en cours changé : ses intervenants l'apprennent
    comme un rendez-vous déplacé, avec le nouveau lieu (constat R27-2, même règle que D-600 ;
    D-622). La description, le contact et la personne à facturer ne préviennent personne."""
    workers = frozenset(current.assignments.values_list("worker_id", flat=True))
    appointment = Appointment.of(current)
    status = current.status
    extensions.planning_changed(
        current,
        extensions.PlanningSnapshot(status, appointment, workers, _place_text(old_location)),
        extensions.PlanningSnapshot(status, appointment, workers, _place_text(current.location)),
        actor,
    )


@dataclass(frozen=True)
class PlanningResult:
    changed: bool
    conflicts: list = field(default_factory=list)
    absences: list = field(default_factory=list)  # alertes d'absence (R3), en texte


def _check_new_workers(workers) -> None:
    for worker in workers:
        if not worker.allows("field"):
            raise ValidationError(
                f"{worker.display_name} ne peut pas être affecté : ce compte est désactivé "
                "ou n'intervient pas sur le terrain."
            )


@transaction.atomic
def plan_intervention(
    intervention, *, appointment, workers, version, actor, cause: str = "", timer_agreed: str = ""
) -> PlanningResult:
    """Rendez-vous et intervenants d'une demande, journalisés (FR-031, FR-034, D-032, D-033).

    Planifiée dès qu'elle a une date et au moins un intervenant ; sinon, ou si on retire la
    date ou tous les intervenants, elle est (ou redevient) « À planifier » (FR-041). Une
    intervention « En cours » le reste et garde une date et un intervenant (D-043) ; les heures
    déjà saisies restent, même celles d'un intervenant retiré. Une « À poursuivre » est
    reprogrammée : avec une date et un intervenant, elle repasse « Planifiée », sinon rien n'est
    enregistré ; son motif reste (D-035, D-044). Les chevauchements sont rendus comme des
    alertes : ils ne bloquent pas (FR-033) ; de même pour un intervenant absent (FR-013, R3).
    ``cause`` est transmise aux auditeurs du planning : vide pour « Planifier », ``ALREADY_DONE``
    pour un travail déjà fait noté en une fois (spéc. 023). ``timer_agreed`` : l'accord du bureau
    pour retirer une personne dont le chronomètre tourne (``RunningTimerError``, D-900).
    """
    check_office(actor)
    appointment.validate()
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if current.version != version:
        raise StaleVersionError(STALE_PLANNING)
    _check_timers(current, {worker.pk for worker in workers}, timer_agreed)
    return _plan_locked(current, appointment=appointment, workers=workers, actor=actor, cause=cause)


def _running(assignments) -> list[Assignment]:
    """Celles dont le chronomètre tourne, la plus ancienne d'abord."""
    return sorted((a for a in assignments if a.started_at), key=lambda a: (a.started_at, a.pk))


def _heir(assignments, wanted) -> Assignment | None:
    """Qui reprend le chronomètre commun d'une personne retirée : la première qui reste ; personne
    si l'une d'elles en a déjà un (démarrages d'avant le chronomètre commun)."""
    staying = [a for a in assignments if a.worker_id in wanted]
    if _running(staying):
        return None
    return min(staying, key=lambda a: planning.name_order(a.worker), default=None)


def _check_timers(current, wanted, agreed: str) -> None:
    """Retirer une personne dont le chronomètre tourne se confirme, l'heure sous les yeux."""
    assignments = list(current.assignments.select_related("worker"))
    lost = _running(a for a in assignments if a.worker_id not in wanted)
    if not lost or (current.status == Status.EN_COURS and not wanted):
        return  # « En cours » sans personne est refusé ensuite : rien à confirmer
    heir = _heir(assignments, wanted)
    subject = " ".join(f"{a.pk}|{a.started_at.isoformat()}" for a in lost)
    subject = f"{subject} {heir.pk if heir else ''}".strip()
    if agreed == subject:
        return
    started = " ; ".join(
        f"{a.worker.display_name} a démarré {moment_label(a.started_at)}" for a in lost
    )
    if heir:
        label = f"Retirer quand même : le chronomètre continue avec {heir.worker.display_name}"
    else:
        label = "Retirer quand même : le chronomètre s'arrête, sans heures notées"
    raise RunningTimerError(
        f"{started}. Ses heures ne sont pas encore enregistrées.", label=label, subject=subject
    )


def plan_urgent(current, *, appointment, workers, actor) -> PlanningResult:
    """Cœur commun pour un envoi d'urgence ou une prise (spec 004, revue technique R2, R15).

    Appelé seulement par ``notifications.urgent`` (test des frontières), sur une intervention
    déjà verrouillée par ``mark_urgent`` ou par la prise, après ses propres contrôles : ni
    contrôle du bureau (un intervenant qui prend une proposition planifie pour lui-même), ni
    second contrôle de version. Mêmes règles, même journal ; ``cause`` : une urgence.
    """
    appointment.validate()
    return _plan_locked(
        current, appointment=appointment, workers=workers, actor=actor, cause=extensions.URGENT
    )


URGENT_STATUS = "L'intervention {number} ne s'envoie plus en urgence : elle est « {status} »."


@transaction.atomic
def mark_urgent(intervention, *, version, actor, statuses) -> Intervention:
    """Priorité « Urgente » au moment d'un envoi d'urgence (spec 004, FR-016, FR-017).

    L'intervention est verrouillée en premier (même ordre des verrous partout : intervention,
    puis envoi ; revue technique R4), sa version contrôlée une seule fois (FR-047) et son
    statut vérifié (``statuses``, FR-014). La version augmente même si la priorité était déjà
    « Urgente » : un formulaire de modification ouvert avant l'envoi reçoit « modifiée
    entre-temps » au lieu de remettre l'ancienne priorité (R15). Rend la ligne verrouillée.
    """
    check_office(actor)
    current = Intervention.objects.select_for_update().get(pk=intervention.pk)
    if current.version != version:
        raise StaleVersionError(STALE_PLANNING)
    if current.status not in statuses:
        raise NotPlannableError(
            URGENT_STATUS.format(number=current.number, status=current.get_status_display())
        )
    before = current.priority
    current.priority = Priority.URGENT
    current.version += 1
    current.save(update_fields=["priority", "version", "updated_at"])
    if before != current.priority:
        record(
            "intervention.update",
            actor=actor,
            object_type="intervention",
            object_id=current.pk,
            field="priority",
            old_value=_shown(current, "priority", before),
            new_value=_shown(current, "priority", current.priority),
        )
    return current


def _plan_locked(current, *, appointment, workers, actor, cause="") -> PlanningResult:
    """Cœur commun de la planification, sur une intervention déjà verrouillée (R2)."""
    if current.status not in PLANNABLE:
        raise NotPlannableError(not_plannable_message(current))
    assigned = {a.worker_id: a for a in current.assignments.select_related("worker")}
    wanted = {worker.pk: worker for worker in workers}
    added = sorted(
        (worker for pk, worker in wanted.items() if pk not in assigned),
        key=planning.name_order,
    )
    removed = sorted(
        (a for pk, a in assigned.items() if pk not in wanted),
        key=lambda a: planning.name_order(a.worker),
    )
    # Un compte déjà affecté puis désactivé peut rester ; un nouveau doit pouvoir intervenir.
    _check_new_workers(added)
    before = Appointment.of(current)
    if current.status == Status.EN_COURS:
        if not appointment or not wanted:
            raise ValidationError(IN_PROGRESS_KEEPS)
        status = Status.EN_COURS
    elif current.status == Status.A_POURSUIVRE:
        if not appointment or not wanted:
            raise ValidationError(RESCHEDULE_NEEDS)
        status = Status.PLANIFIEE
    else:
        status = Status.PLANIFIEE if appointment and wanted else Status.A_PLANIFIER
    if appointment == before and not added and not removed and status == current.status:
        return PlanningResult(changed=False)

    old_status = current.status
    current.appointment_start_date = appointment.start_date
    current.appointment_end_date = appointment.end_date
    current.appointment_slot = appointment.slot
    current.start_time = appointment.start_time
    current.end_time = appointment.end_time
    current.status = status
    current.version += 1
    current.save(
        update_fields=[
            "appointment_start_date",
            "appointment_end_date",
            "appointment_slot",
            "start_time",
            "end_time",
            "status",
            "version",
            "updated_at",
        ]
    )
    stopped = _running(removed)
    heir = _heir(assigned.values(), wanted) if stopped else None
    if heir:  # le chronomètre commun continue avec l'équipe qui reste (D-900)
        heir.started_at = stopped[0].started_at
        heir.save(update_fields=["started_at"])
    Assignment.objects.filter(pk__in=[a.pk for a in removed]).delete()
    Assignment.objects.bulk_create(
        Assignment(intervention=current, worker=worker, assigned_by=actor) for worker in added
    )

    def journal(action, name, old="", new=""):
        record(
            action,
            actor=actor,
            object_type="intervention",
            object_id=current.pk,
            field=name,
            old_value=old,
            new_value=new,
        )

    if appointment != before:
        journal("intervention.appointment", "appointment", before.label(), appointment.label())
    for assignment in stopped:  # l'heure du démarrage reste au journal (D-900)
        started = f"{timezone.localtime(assignment.started_at):%d.%m.%Y %H:%M}"
        journal("assignment.stop", assignment.worker.display_name, old=started)
    if heir:
        started = f"{timezone.localtime(heir.started_at):%d.%m.%Y %H:%M}"
        journal("assignment.start", heir.worker.display_name, new=started)
    for assignment in removed:
        journal("assignment.remove", "worker", old=assignment.worker.display_name)
    for worker in added:
        journal("assignment.add", "worker", new=worker.display_name)
    if status != old_status:
        journal("intervention.status", "status", Status(old_status).label, Status(status).label)
    # Notifications et urgences (spec 004, D-214) : dans la transaction de l'enregistrement.
    extensions.planning_changed(
        current,
        extensions.PlanningSnapshot(old_status, before, frozenset(assigned)),
        extensions.PlanningSnapshot(status, appointment, frozenset(wanted)),
        actor,
        cause,
    )
    if status not in planning.BUSY:
        return PlanningResult(changed=True)
    return PlanningResult(
        changed=True,
        conflicts=planning.find_conflicts(current),
        absences=absences.planning_alerts(current),
    )
