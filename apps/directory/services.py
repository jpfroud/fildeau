"""Règles du répertoire : reprise des éléments connus (D-023), occupants (D-024), journal (D-027).

À appeler dans une transaction (requête atomique) : chaque création ou correction est
journalisée en même temps qu'elle est enregistrée.
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.audit import record

from . import normalize
from .models import (
    UNSPECIFIED,
    Building,
    Location,
    LocationKind,
    Occupancy,
    Person,
    Requester,
)

# Coordonnées : le journal note l'élément modifié, jamais ses valeurs (D-027).
CONTACT_DETAILS = frozenset({"phone", "email", "address", "notes"})

NAMESAKES = "Plusieurs demandeurs portent ce nom : choisissez le bon dans les propositions."


def display_value(obj, name: str, value) -> str:
    """Valeur lisible pour le journal : libellé d'un choix, nom d'un élément lié."""
    if value is None:
        return ""
    choices = dict(obj._meta.get_field(name).flatchoices)
    return str(choices.get(value, value))


def snapshot(obj, fields) -> dict:
    return {name: getattr(obj, name) for name in fields}


def journal_changes(obj, before: dict, *, actor, object_type: str) -> list[str]:
    """Une entrée par élément modifié ; sans valeurs pour les coordonnées (D-027)."""
    changed = []
    for name, old in before.items():
        new = getattr(obj, name)
        if old == new:
            continue
        hidden = name in CONTACT_DETAILS
        record(
            f"{object_type}.update",
            actor=actor,
            object_type=object_type,
            object_id=obj.pk,
            field=name,
            old_value="" if hidden else display_value(obj, name, old),
            new_value="" if hidden else display_value(obj, name, new),
        )
        changed.append(name)
    return changed


def _complete(obj, *, actor, object_type: str, **details) -> None:
    """Coordonnées saisies pour un élément repris : complètent, ne remplacent jamais (D-023)."""
    missing = {
        name: value.strip()
        for name, value in details.items()
        if value and value.strip() and not getattr(obj, name)
    }
    if not missing:
        return
    before = snapshot(obj, missing)
    for name, value in missing.items():
        setattr(obj, name, value)
    obj.save(update_fields=list(missing))
    journal_changes(obj, before, actor=actor, object_type=object_type)


def namesakes(kind: str, name: str) -> int:
    """Nombre de demandeurs de ce type portant ce nom normalisé (0, 1 ou 2 pour « plusieurs »)."""
    key = normalize.name_key(name)
    return Requester.objects.filter(kind=kind, name_key=key).count() if key else 0


def find_or_create_requester(*, kind, name, actor, phone="", email="", address="", notes=""):
    """Demandeur repris s'il est le seul de ce type et de ce nom, sinon créé (D-023)."""
    matches = list(Requester.objects.filter(kind=kind, name_key=normalize.name_key(name))[:2])
    if len(matches) > 1:
        raise ValidationError(NAMESAKES)
    if matches:
        details = {"phone": phone, "email": email, "address": address, "notes": notes}
        _complete(matches[0], actor=actor, object_type="requester", **details)
        return matches[0], False
    requester = Requester.objects.create(
        kind=kind,
        name=name.strip(),
        phone=phone.strip(),
        email=email.strip(),
        address=address.strip(),
        notes=notes.strip(),
    )
    record(
        "requester.create",
        actor=actor,
        object_type="requester",
        object_id=requester.pk,
        new_value=f"{requester.name} ({requester.get_kind_display()})",
    )
    return requester, True


def find_or_create_building(*, street, number, postal_code, city, actor, managing_agency=None):
    """Immeuble repris s'il a la même adresse normalisée ; jamais modifié par une saisie (D-025)."""
    key = normalize.building_key(street, number, postal_code, city)
    building, created = Building.objects.get_or_create(
        normalized_key=key,
        defaults={
            "street": street.strip(),
            "number": number.strip(),
            "postal_code": postal_code.strip(),
            "city": city.strip(),
            "managing_agency": managing_agency,
        },
    )
    if created:
        record(
            "building.create",
            actor=actor,
            object_type="building",
            object_id=building.pk,
            new_value=str(building),
        )
    return building, created


def find_or_create_location(*, building, kind, floor, designation, actor):
    """Lieu repris s'il a la même nature, le même étage et la même désignation normalisés. Un
    logement sans étage ni désignation : l'adresse seule (``UNSPECIFIED``, D-737)."""
    named = normalize.floor_key(floor) or normalize.designation_key(designation)
    if kind == LocationKind.LOGEMENT and not named:
        kind, floor, designation = LocationKind.PARTIE_COMMUNE, "", UNSPECIFIED
    location, created = Location.objects.get_or_create(
        building=building,
        kind=kind,
        floor_key=normalize.floor_key(floor),
        designation_key=normalize.designation_key(designation),
        defaults={"floor": floor.strip(), "designation": designation.strip()},
    )
    if created:
        record(
            "location.create",
            actor=actor,
            object_type="location",
            object_id=location.pk,
            new_value=str(location),
        )
    return location, created


def create_person(*, name, actor, phone="", email="") -> Person:
    person = Person.objects.create(name=name.strip(), phone=phone.strip(), email=email.strip())
    record(
        "person.create",
        actor=actor,
        object_type="person",
        object_id=person.pk,
        new_value=person.name,
    )
    return person


def find_or_create_person(*, name, location, actor, phone="", email="", also_known=None):
    """Personne reprise si elle porte le même nom parmi les occupants du lieu, sinon créée.

    ``also_known`` : autres personnes connues pour ce lieu (par exemple les contacts des
    demandes précédentes de l'immeuble), fournies par l'app qui les connaît (D-023).
    """
    known = Q(occupancies__location=location)
    if also_known is not None:
        known |= Q(pk__in=also_known)
    person = (
        Person.objects.filter(known, name_key=normalize.name_key(name))
        .distinct()
        .order_by("pk")
        .first()
    )
    if person:
        _complete(person, actor=actor, object_type="person", phone=phone, email=email)
        return person, False
    return create_person(name=name, actor=actor, phone=phone, email=email), True


def is_requester(person: Person | None, requester: Requester) -> bool:
    """Cette personne est le demandeur : le même nom, et le numéro de sa fiche s'il en a un."""
    if person is None or person.name_key != normalize.name_key(requester.name):
        return False
    return not requester.phone or normalize.same_number(person.phone, requester.phone)


def requester_on_site(requester, *, location, actor, phone="", chosen=None, also_known=()):
    """Le demandeur, contact sur place (« C'est le demandeur », R05-5, R05-6, D-735), avec le numéro
    que montre la case : ``phone``, écrit aujourd'hui, sinon celui de sa fiche.

    La personne déjà choisie (``chosen``) ou l'occupant du lieu, au même nom : c'est elle, et ce
    numéro devient le sien ; l'ancien passe dans ses notes. Une autre personne connue pour ce lieu
    (``also_known``) n'est reprise que si elle a ce numéro, ou aucun : un même nom avec un autre
    numéro est peut-être un homonyme. Sinon, une nouvelle personne.
    """
    number = phone.strip() or requester.phone
    key = normalize.name_key(requester.name)
    occupancy = current_occupancy(location)
    for person in (chosen, occupancy.person if occupancy else None):
        if person is not None and person.name_key == key:
            _renumber(person, number, actor=actor)
            return person
    known = Q(occupancies__location=location) | Q(pk__in=also_known)
    for person in Person.objects.filter(known, name_key=key).distinct().order_by("pk"):
        if not (number and person.phone) or normalize.same_number(person.phone, number):
            _complete(person, actor=actor, object_type="person", phone=number)
            return person
    return create_person(name=requester.name, actor=actor, phone=number)


def _renumber(person: Person, number: str, *, actor) -> None:
    """Nouveau numéro d'une personne ; l'ancien reste lisible dans ses notes, le journal n'en garde
    jamais la valeur (D-027)."""
    if not number or normalize.same_number(person.phone, number):
        return
    before = snapshot(person, ("phone", "notes"))
    if person.phone:
        former = f"Ancien numéro : {person.phone}"
        person.notes = f"{person.notes.rstrip()}\n{former}".strip()
    person.phone = number
    person.save(update_fields=["phone", "notes"])
    journal_changes(person, before, actor=actor, object_type="person")


def set_concierge(building: Building, *, actor, person=None, name="", phone="") -> bool:
    """Concierge de l'immeuble (demande A10, D-616, D-617) : la personne choisie, ou celle
    écrite, reprise si c'est déjà le concierge ou un occupant de l'immeuble au même nom (D-023),
    sinon créée ; ni l'une ni l'autre : plus de concierge. Le changement va au journal de
    l'immeuble, le nom seulement (D-027). Vrai si quelque chose a changé (concierge, ou son
    téléphone ajouté)."""
    name = name.strip()
    completed = False
    if person is None and normalize.text(name):
        known = Q(pk=building.concierge_id) | Q(occupancies__location__building=building)
        person = (
            Person.objects.filter(known, name_key=normalize.name_key(name))
            .distinct()
            .order_by("pk")
            .first()
        )
        if person:
            completed = bool(phone.strip()) and not person.phone
            _complete(person, actor=actor, object_type="person", phone=phone)
        else:
            person = create_person(name=name, actor=actor, phone=phone)
    if (person.pk if person else None) == building.concierge_id:
        return completed
    before = snapshot(building, ["concierge"])
    building.concierge = person
    building.save(update_fields=["concierge"])
    return bool(journal_changes(building, before, actor=actor, object_type="building"))


def current_occupants(locations, day: date | None = None) -> dict[int, Occupancy]:
    """L'occupant du jour de plusieurs lieux, en une lecture : ``{n° du lieu: occupation}``.

    Un lieu où personne n'habite ce jour-là n'y est pas ; ``day`` : aujourd'hui, heure suisse."""
    rows = (
        Occupancy.objects.on(day or timezone.localdate())
        .filter(location__in=locations)
        .select_related("person")
        .order_by("start_date", "pk")
    )
    return {row.location_id: row for row in rows}


def current_occupancy(location, day: date | None = None) -> Occupancy | None:
    """L'occupant du jour : entré, pas encore sorti (constat R09-2, D-777)."""
    return current_occupants([location], day).get(location.pk)


def next_occupancy(location, day: date | None = None) -> Occupancy | None:
    """Le prochain occupant annoncé : « À partir du 01.03.2027 : Mme Exemple »."""
    announced = location.occupancies.upcoming(day or timezone.localdate())
    return announced.select_related("person").order_by("start_date", "pk").first()


def check_new_occupant(location, start_date: date) -> None:
    """Refus d'un nouvel occupant arrivé avant le dernier entré (D-024)."""
    if location.kind != LocationKind.LOGEMENT:
        raise ValidationError("Seul un logement a des occupants.")
    today = timezone.localdate()
    last = location.occupancies.entered(today).order_by("-start_date", "-pk").first()
    if last and start_date < last.start_date:
        left = last.end_date is not None and last.end_date <= today
        raise ValidationError(
            f"La date d'entrée ne peut pas précéder celle de l'occupant "
            f"{'précédent' if left else 'actuel'} ({last.start_date:%d.%m.%Y})."
        )


def _set_date(occupancy: Occupancy, field: str, day: date | None, *, action: str, actor) -> None:
    """Une date d'entrée ou de sortie, au journal avec l'ancienne quand il y en avait une."""
    old = getattr(occupancy, field)
    setattr(occupancy, field, day)
    occupancy.save(update_fields=[field])
    record(
        action,
        actor=actor,
        object_type="occupancy",
        object_id=occupancy.pk,
        field=field,
        old_value=f"{old:%d.%m.%Y}" if old else "",
        new_value=f"{day:%d.%m.%Y}" if day else "",
    )


@transaction.atomic
def record_occupant(*, location, person, start_date: date, actor) -> Occupancy:
    """Nouvel occupant : celui qui habite là ce jour-là sort à sa date d'entrée (D-024) ; jusque-là,
    il reste l'occupant. Un occupant déjà annoncé pour plus tard garde son jour d'entrée (D-777) :

        A ──────────────┤ B ──▶        C entre avant B :    A ─────┤ C ────┤ B ──▶
    """
    # Le logement verrouillé : deux enregistrements simultanés ne s'entremêlent pas.
    location = Location.objects.select_for_update().get(pk=location.pk)
    check_new_occupant(location, start_date)
    there = current_occupancy(location, start_date)
    if there and there.person_id == person.pk:
        return there
    after = next_occupancy(location, start_date)
    if there:
        _set_date(there, "end_date", start_date, action="occupancy.end", actor=actor)
    if after and after.person_id == person.pk:
        # Déjà annoncée, elle entre plus tôt : sa date change, jamais deux lignes à son nom.
        _set_date(after, "start_date", start_date, action="occupancy.update", actor=actor)
        return after
    occupancy = Occupancy.objects.create(
        location=location,
        person=person,
        start_date=start_date,
        end_date=after.start_date if after else None,
    )
    record(
        "occupancy.start",
        actor=actor,
        object_type="occupancy",
        object_id=occupancy.pk,
        new_value=f"{person.name}, {location} ({start_date:%d.%m.%Y})",
    )
    return occupancy


@transaction.atomic
def occupy_if_vacant(*, location, person, start_date: date, actor) -> None:
    """Contact « occupant » d'un logement sans occupant : il en devient l'occupant (D-024).
    Annoncé pour plus tard, il garde sa date d'entrée : un appel ne la change pas (D-777)."""
    if location.kind != LocationKind.LOGEMENT:
        return
    # Vérifié sous le verrou du logement : un appel simultané ne remplace pas l'occupant.
    location = Location.objects.select_for_update().get(pk=location.pk)
    if current_occupancy(location, start_date) is not None:
        return
    if location.occupancies.upcoming(start_date).filter(person=person).exists():
        return
    record_occupant(location=location, person=person, start_date=start_date, actor=actor)


def erase_person_details(person: Person, *, actor) -> None:
    """Efface téléphone, e-mail et notes ; le nom et les liens restent (FR-053, D-027)."""
    erased = [name for name in ("phone", "email", "notes") if getattr(person, name)]
    person.phone = person.email = person.notes = ""
    person.save(update_fields=["phone", "email", "notes"])
    record(
        "person.erase",
        actor=actor,
        object_type="person",
        object_id=person.pk,
        field=",".join(erased),
    )
