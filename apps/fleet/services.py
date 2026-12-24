"""Véhicules : ajouter, modifier, retirer du parc, remettre au parc (lot F12, spec 019, US2 ;
FR-013 à FR-018).

Chaque geste passe au journal (``fleet.vehicle.create``, ``.update``, ``.retire``,
``.restore``), un élément par champ changé, avec l'avant et l'après (FR-018) ; rien n'est jamais
effacé (FR-017). Modifier, retirer et remettre prennent le verrou de la ligne du véhicule, et
tout ce qui décide se relit sur elle. Deux saisies simultanées de la même plaque ou du même
traceur : la base tranche (contraintes d'unicité du parc), et l'erreur est rendue en message
à côté du champ, jamais une erreur de la base. À appeler dans une transaction (requêtes
atomiques) ; chaque écriture passe dans un point de sauvegarde, pour que la requête survive à un
refus de la base.
"""

from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.audit import record

from .forms import PLATE_TAKEN, TRACKER_TAKEN
from .models import FleetSettings, Vehicle
from .tracking import secret_set

OBJECT_TYPE = "vehicle"
# Éléments journalisés un par un (FR-018), dans l'ordre du formulaire.
FIELD_LABELS = {
    "name": "Nom",
    "plate": "Plaque",
    "driver": "Conducteur habituel",
    "service_due": "Prochain service",
    "inspection_due": "Prochaine expertise",
    "tracker_id": "Identifiant du traceur",
}
STATE_LABEL = "Parc"
IN_FLEET, RETIRED = "au parc", "retiré du parc"
# Contraintes d'unicité du parc → champ et message du formulaire.
TAKEN = {
    "fleet_vehicle_plate_in_fleet": ("plate", PLATE_TAKEN),
    "fleet_vehicle_tracker_in_fleet": ("tracker_id", TRACKER_TAKEN),
}
PLATE_REUSED = (
    "Un véhicule du parc porte déjà la plaque {plate} : modifiez la plaque de ce véhicule "
    "avant de le remettre au parc."
)
TRACKER_REUSED = (
    "Un véhicule du parc porte déjà ce traceur : modifiez l'identifiant du traceur de ce "
    "véhicule avant de le remettre au parc."
)
# Même refus pour le Bureau, qui ne voit pas le traceur (FR-013, revue de sécurité du lot F12) :
# ni le mot ni une consigne qu'il ne peut pas suivre.
TRACKER_CODE = "tracker_reused"
PLATE_CODE = "plate_reused"  # recette R54-3 : le refus mène à la plaque
TRACKER_REUSED_OFFICE = (
    "Ce véhicule ne peut pas être remis au parc pour l'instant : demandez à la Direction."
)


def _text(value) -> str:
    """Valeur écrite au journal : un nom, une date « 08.01.2027 », ou rien."""
    if value is None:
        return ""
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    return getattr(value, "display_name", None) or str(value)


def _save(vehicle: Vehicle, **kwargs) -> None:
    """Écrit le véhicule dans un point de sauvegarde ; une plaque ou un traceur pris entre-temps
    devient l'erreur du champ."""
    try:
        with transaction.atomic():
            vehicle.save(**kwargs)
    except IntegrityError as error:
        diag = getattr(error.__cause__, "diag", None)
        field_message = TAKEN.get(getattr(diag, "constraint_name", "") or "")
        if field_message is None:
            raise
        field, message = field_message
        raise ValidationError({field: message}) from error


def _journal(action: str, vehicle: Vehicle, changes, *, actor) -> None:
    for field, old, new in changes:
        record(
            action,
            actor=actor,
            object_type=OBJECT_TYPE,
            object_id=vehicle.pk,
            field=FIELD_LABELS.get(field, field),
            old_value=_text(old),
            new_value=_text(new),
        )


def locked(pk) -> Vehicle:
    """La ligne du véhicule, verrouillée seule (ni conducteur, ni autre table)."""
    return Vehicle.objects.select_for_update(of=("self",)).get(pk=pk)


def create(data: dict, *, actor) -> Vehicle:
    """Un véhicule au parc ; au journal, chaque champ saisi (avant : rien)."""
    fields = {field: data[field] for field in FIELD_LABELS if field in data}
    vehicle = Vehicle(**fields)
    _save(vehicle)
    changes = [(field, None, value) for field, value in fields.items() if value not in (None, "")]
    _journal("fleet.vehicle.create", vehicle, changes, actor=actor)
    return vehicle


def update(pk, data: dict, *, actor) -> tuple[Vehicle, list[str]]:
    """Les champs envoyés et changés ; l'identifiant du traceur seulement s'il est envoyé (le
    formulaire du Bureau ne l'a pas). Rend le véhicule et les champs changés."""
    vehicle = locked(pk)
    changes = []
    for field in FIELD_LABELS:
        if field not in data:
            continue
        old, new = getattr(vehicle, field), data[field]
        if field == "driver":
            if vehicle.driver_id == (new.pk if new is not None else None):
                continue
        elif old == new:
            continue
        changes.append((field, old, new))
        setattr(vehicle, field, new)
    if changes:
        _save(vehicle)
        _journal("fleet.vehicle.update", vehicle, changes, actor=actor)
    return vehicle, [field for field, _, _ in changes]


def retire(pk, *, actor) -> Vehicle:
    """Retire le véhicule du parc, sans rien effacer (FR-017) ; déjà retiré : rien ne change."""
    vehicle = locked(pk)
    if vehicle.retired_at is None:
        vehicle.retired_at = timezone.now()
        _save(vehicle, update_fields=["retired_at", "updated_at"])
        record(
            "fleet.vehicle.retire",
            actor=actor,
            object_type=OBJECT_TYPE,
            object_id=vehicle.pk,
            field=STATE_LABEL,
            old_value=IN_FLEET,
            new_value=RETIRED,
        )
    return vehicle


def restore(pk, *, actor) -> Vehicle:
    """Remet le véhicule au parc ; refusé, avec un message, si sa plaque ou son traceur est
    repris par un véhicule du parc. Déjà au parc : rien ne change."""
    vehicle = locked(pk)
    if vehicle.retired_at is None:
        return vehicle
    fleet = Vehicle.objects.in_fleet().exclude(pk=vehicle.pk)
    if fleet.filter(plate=vehicle.plate).exists():
        raise ValidationError(PLATE_REUSED.format(plate=vehicle.plate), code=PLATE_CODE)
    if vehicle.tracker_id and fleet.filter(tracker_id=vehicle.tracker_id).exists():
        raise ValidationError(TRACKER_REUSED, code=TRACKER_CODE)
    vehicle.retired_at = None
    try:
        _save(vehicle, update_fields=["retired_at", "updated_at"])
    except ValidationError as error:
        if "tracker_id" in error.message_dict:
            raise ValidationError(TRACKER_REUSED, code=TRACKER_CODE) from error
        raise ValidationError(PLATE_REUSED.format(plate=vehicle.plate), code=PLATE_CODE) from error
    record(
        "fleet.vehicle.restore",
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=vehicle.pk,
        field=STATE_LABEL,
        old_value=RETIRED,
        new_value=IN_FLEET,
    )
    return vehicle


# Réception des positions (US4, FR-024, D-311) ------------------------------------------------

SETTINGS_TYPE = "fleet_settings"
INFORMED_LABEL = "Information écrite des employés"
# Lu par la Direction (V-G15, D-439) : aucun mot d'informaticien ; la marche à suivre pour la
# personne qui gère Fildeau reste dans le runbook (« Positions des véhicules : activation »).
UNARMED = (
    "Positions des véhicules : pas encore en service. Il faut d'abord choisir un fournisseur de "
    "traceurs, puis demander à la personne qui gère Fildeau de le brancher."
)


def _settings_locked() -> FleetSettings:
    """La ligne du réglage, verrouillée ; créée au premier geste de la Direction."""
    FleetSettings.objects.get_or_create(pk=1)
    return FleetSettings.objects.select_for_update().get(pk=1)


def reception_on(*, informed_on: date, actor) -> FleetSettings:
    """Seconde clé (D-311) : refusée sans le secret du fournisseur ; la date de l'information
    écrite des employés et le règlement confirmé, au journal avec qui et quand."""
    if not secret_set():
        raise ValidationError(UNARMED)
    with transaction.atomic():
        current = _settings_locked()
        before = current.informed_on
        current.reception_on = True
        current.informed_on = informed_on
        current.rules_confirmed = True
        current.changed_at = timezone.now()
        current.changed_by = actor
        current.save()
        record(
            "fleet.reception.on",
            actor=actor,
            object_type=SETTINGS_TYPE,
            object_id=current.pk,
            field=INFORMED_LABEL,
            old_value=_text(before),
            new_value=_text(informed_on),
        )
    return current


def reception_off(*, actor) -> FleetSettings:
    """Coupure à effet immédiat : l'envoi suivant d'un traceur reçoit 404 ; sans effet (ni
    journal) quand la réception est déjà coupée."""
    with transaction.atomic():
        current = _settings_locked()
        if not current.reception_on:
            return current
        current.reception_on = False
        current.changed_at = timezone.now()
        current.changed_by = actor
        current.save(update_fields=["reception_on", "changed_at", "changed_by"])
        record("fleet.reception.off", actor=actor, object_type=SETTINGS_TYPE, object_id=current.pk)
    return current
