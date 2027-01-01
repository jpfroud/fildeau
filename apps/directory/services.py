"""Règles du répertoire : reprise des éléments connus (D-023), occupants (D-024), journal (D-027).

À appeler dans une transaction (requête atomique) : chaque création ou correction est
journalisée en même temps qu'elle est enregistrée.
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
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


def _one_line_end(value):
    """Le navigateur envoie « CR LF » pour chaque fin de ligne : ce n'est pas un changement."""
    return value.replace("\r\n", "\n") if isinstance(value, str) else value


def journal_changes(obj, before: dict, *, actor, object_type: str) -> list[str]:
    """Une entrée par élément modifié ; sans valeurs pour les coordonnées (D-027)."""
    changed = []
    for name, old in before.items():
        new = getattr(obj, name)
        if _one_line_end(old) == _one_line_end(new):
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


@transaction.atomic
def complete_requester(requester, *, actor, **details) -> None:
    """Coordonnées apprises ailleurs (contact créé dans bexio) : les champs vides seulement."""
    current = Requester.objects.select_for_update().get(pk=requester.pk)
    _complete(current, actor=actor, object_type="requester", **details)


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


# Clés enregistrées avant un changement de règle (D-895, D-896) ------------------------------


def _renew(row, **values) -> bool | None:
    """La clé d'une ligne remise à la règle d'aujourd'hui, sans toucher à rien d'autre : vrai si
    elle a changé, ``None`` si une autre ligne porte déjà la nouvelle (elle garde l'ancienne)."""
    if all(getattr(row, name) == value for name, value in values.items()):
        return False
    try:
        with transaction.atomic():
            type(row).objects.filter(pk=row.pk).update(**values)
    except IntegrityError:
        return None
    return True


def _address_key(building) -> str:
    return normalize.building_key(
        building.street, building.number, building.postal_code, building.city
    )


def settle_address(street, number, postal_code, city) -> str:
    """La clé de cette adresse, une fois remis à la règle l'immeuble qui la portait avant elle ou
    qui porte encore sa forme d'avant : « 1-3 » et « 13 » ne se confondent plus (D-895), même
    avant le passage de la nuit."""
    parts = street, number, postal_code, city
    key = normalize.building_key(*parts)
    for known in Building.objects.filter(normalized_key__in={key, normalize.joined_key(*parts)}):
        _renew(known, normalized_key=_address_key(known))
    return key


def settle_floor(building_id, kind, floor, designation) -> dict:
    """Ce qui distingue ce lieu dans son immeuble, une fois remis à la règle les lieux de la même
    désignation : « étage -1 » et « étage 1 » ne se confondent plus (D-896)."""
    same = {
        "building_id": building_id,
        "kind": kind,
        "designation_key": normalize.designation_key(designation),
    }
    for known in Location.objects.filter(**same):
        _renew(known, floor_key=normalize.floor_key(known.floor))
    return same | {"floor_key": normalize.floor_key(floor)}


def renew_keys() -> str:
    """Chaque nuit : les clés d'immeubles et de lieux enregistrées avec une règle d'avant sont
    recalculées (D-895, D-896). Rien n'est fusionné ni supprimé ; sans adresse au compte rendu."""
    addresses = Building.objects.only("street", "number", "postal_code", "city", "normalized_key")
    places = Location.objects.only("floor", "floor_key")
    done = [_renew(row, normalized_key=_address_key(row)) for row in addresses.iterator()]
    done += [_renew(row, floor_key=normalize.floor_key(row.floor)) for row in places.iterator()]
    renewed, kept = done.count(True), done.count(None)
    if not (renewed or kept):
        return ""
    return f"Répertoire : {renewed} clé(s) recalculée(s) ; {kept} gardée(s), déjà prise(s)."


def find_or_create_building(*, street, number, postal_code, city, actor, managing_agency=None):
    """Immeuble repris s'il a la même adresse normalisée ; jamais modifié par une saisie (D-025)."""
    key = settle_address(street, number, postal_code, city)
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
        **settle_floor(building.pk, kind, floor, designation),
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


def known_person(name: str, phone: str) -> Person | None:
    """La fiche déjà faite de cette personne, où qu'elle habite : même nom et même numéro (R09-5,
    D-782). Un même nom avec un autre numéro est un homonyme."""
    if not phone.strip():
        return None
    same = Person.objects.filter(name_key=normalize.name_key(name)).order_by("pk")
    return next((p for p in same if p.phone and normalize.same_number(p.phone, phone)), None)


def find_or_create_person(*, name, location, actor, phone="", email="", also_known=None):
    """Personne reprise si elle porte le même nom parmi les occupants du lieu, ou le même nom et le
    même numéro ailleurs (R09-5) ; sinon créée.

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
    ) or known_person(name, phone)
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
    numéro est peut-être un homonyme. Sinon, la même personne ailleurs (même nom, même numéro), ou
    une nouvelle.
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
    return known_person(requester.name, number) or create_person(
        name=requester.name, actor=actor, phone=number
    )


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
            person = known_person(name, phone) or create_person(name=name, actor=actor, phone=phone)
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


def last_entered(location) -> Occupancy | None:
    """Le dernier occupant entré, encore là ou déjà parti."""
    entered = location.occupancies.entered(timezone.localdate()).select_related("person")
    return entered.order_by("-start_date", "-pk").first()


def check_new_occupant(location, start_date: date) -> None:
    """Refus d'un nouvel occupant arrivé avant le dernier entré (D-024)."""
    if location.kind != LocationKind.LOGEMENT:
        raise ValidationError("Seul un logement a des occupants.")
    today, last = timezone.localdate(), last_entered(location)
    if last and start_date < last.start_date:
        left = last.end_date is not None and last.end_date <= today
        raise ValidationError(
            f"La date d'entrée ne peut pas précéder celle de l'occupant "
            f"{'précédent' if left else 'actuel'} ({last.start_date:%d.%m.%Y})."
        )


def _set_dates(occupancy: Occupancy, *, action: str, actor, **dates) -> bool:
    """Entrée, sortie ou les deux en une écriture ; au journal, chaque date avec l'ancienne quand
    il y en avait une. Vrai si l'une a changé."""
    changed = {
        name: (getattr(occupancy, name), day)
        for name, day in dates.items()
        if getattr(occupancy, name) != day
    }
    for name, (_, day) in changed.items():
        setattr(occupancy, name, day)
    if changed:
        occupancy.save(update_fields=list(changed))
    for name, (old, day) in changed.items():
        record(
            action,
            actor=actor,
            object_type="occupancy",
            object_id=occupancy.pk,
            field=name,
            old_value=f"{old:%d.%m.%Y}" if old else "",
            new_value=f"{day:%d.%m.%Y}" if day else "",
        )
    return bool(changed)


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
        _set_dates(there, end_date=start_date, action="occupancy.end", actor=actor)
    if after and after.person_id == person.pk:
        # Déjà annoncée, elle entre plus tôt : sa date change, jamais deux lignes à son nom.
        _set_dates(after, start_date=start_date, action="occupancy.update", actor=actor)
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


def neighbours(occupancy: Occupancy) -> tuple[Occupancy | None, Occupancy | None]:
    """L'occupant d'avant et celui d'après, dans le même logement."""

    def place(row):
        return row.start_date, row.pk

    others = occupancy.location.occupancies.exclude(pk=occupancy.pk).select_related("person")
    rows = sorted(others, key=place)
    before = [row for row in rows if place(row) < place(occupancy)]
    after = [row for row in rows if place(row) > place(occupancy)]
    return before[-1] if before else None, after[0] if after else None


@transaction.atomic
def correct_occupancy(
    occupancy: Occupancy, *, start_date: date, end_date: date | None, actor
) -> tuple[bool, Occupancy | None]:
    """Dates d'un occupant corrigées, ou départ noté (R09-4, D-782). La sortie de l'occupant d'avant
    suit cette entrée quand elle en venait, ou quand les deux se chevaucheraient :

        A ────┤ B ──▶      entrée de B corrigée :      A ──┤ B ────▶

    Vrai si quelque chose a changé, et l'occupant d'avant s'il a suivi."""
    before, _ = neighbours(occupancy)
    followed = before is not None and (
        before.end_date is None
        or before.end_date == occupancy.start_date
        or before.end_date > start_date
    )
    changed = _set_dates(
        occupancy, start_date=start_date, end_date=end_date, action="occupancy.update", actor=actor
    )
    if followed and _set_dates(before, end_date=start_date, action="occupancy.end", actor=actor):
        return True, before
    return changed, None


@transaction.atomic
def remove_occupancy(occupancy: Occupancy, *, actor) -> Occupancy | None:
    """Ligne enregistrée par erreur : retirée, avec une ligne au journal (R09-4, D-782). L'occupant
    d'avant, que cette entrée avait fait sortir, reprend sa place ; rendu s'il y en a un."""
    before, _ = neighbours(occupancy)
    pk, until = occupancy.pk, occupancy.end_date
    period = f"dès le {occupancy.start_date:%d.%m.%Y}"
    if until:
        period = f"du {occupancy.start_date:%d.%m.%Y} au {until:%d.%m.%Y}"
    occupancy.delete()
    record(
        "occupancy.remove",
        actor=actor,
        object_type="occupancy",
        object_id=pk,
        old_value=f"{occupancy.person.name}, {occupancy.location} ({period})",
    )
    if before is None or before.end_date != occupancy.start_date:
        return None
    _set_dates(before, end_date=until, action="occupancy.update", actor=actor)
    return before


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
