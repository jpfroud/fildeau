"""Photo de la fiche d'un employé (FR-006, D-181, research.md R5).

Ajoutée par la Direction seulement avec l'accord de la personne (case du formulaire, au
journal) ; contrôlée et réduite comme les photos du terrain (un seul décodage à la fois), à
512 pixels de côté, en JPEG sans métadonnées ; enregistrée sous un nom aléatoire, jamais
montrée par son adresse de fichier (vue protégée). L'ancien fichier est effacé après la
validation de la transaction ; celui d'un compte désactivé, à la purge de la nuit.
"""

import hashlib
from datetime import date

from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q
from django.urls import reverse

from apps.core.audit import record
from apps.core.uploads import generated_name, save_upload
from apps.interventions import photos

from .employees import check_direction
from .models import Employee

LONGEST_SIDE = 512
FOLDER = "staff-photos"


def reduce(uploaded) -> photos.ReducedPhoto:
    """Photo contrôlée et réduite (ValidationError en français simple)."""
    return photos.reduce(uploaded, longest_side=LONGEST_SIDE)


def url(employee: Employee) -> str:
    """Adresse de la vue protégée ; ``v`` change avec le fichier (cache privé du navigateur)."""
    if not employee.photo:
        return ""
    version = hashlib.sha256(employee.photo.encode()).hexdigest()[:10]
    return f"{reverse('staff:photo', args=[employee.user_id])}?v={version}"


def _delete_later(name: str) -> None:
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


@transaction.atomic
def set_photo(user, photo: photos.ReducedPhoto, *, actor) -> None:
    """Remplace la photo (accord déjà vérifié par le formulaire) ; au journal."""
    check_direction(actor)
    employee, _ = Employee.objects.select_for_update().get_or_create(user=user)
    old = employee.photo
    name = save_upload(generated_name(FOLDER, photo.checked), photo.as_file())
    try:
        employee.photo = name
        employee.save(update_fields=["photo"])
        record(
            "employee.photo_set",
            actor=actor,
            object_type="account",
            object_id=user.pk,
            new_value="accord de la personne confirmé",
        )
    except Exception:
        # Jamais de fichier sans sa ligne.
        default_storage.delete(name)
        raise
    _delete_later(old)


@transaction.atomic
def remove_photo(user, *, actor) -> bool:
    """Retire la photo ; faux s'il n'y en avait pas (rien n'est écrit)."""
    check_direction(actor)
    employee = Employee.objects.select_for_update().filter(user=user).first()
    if employee is None or not employee.photo:
        return False
    old, employee.photo = employee.photo, ""
    employee.save(update_fields=["photo"])
    record("employee.photo_remove", actor=actor, object_type="account", object_id=user.pk)
    _delete_later(old)
    return True


def of_inactive(night: date | None = None):
    """Fiches d'un compte désactivé qui ont encore leur photo ; avec ``night``, celles aussi que
    cette nuit-là trouvera désactivées (dernier jour passé, D-868)."""
    closed = Q(user__is_active=False)
    if night is not None:
        closed |= Q(user__last_day__lt=night)
    return Employee.objects.filter(closed).exclude(photo="")


def purge_inactive() -> int:
    """Photos des comptes désactivés, effacées chaque nuit (FR-006) ; rend leur nombre."""
    removed = 0
    for employee in of_inactive().select_for_update(of=("self",)):
        old, employee.photo = employee.photo, ""
        employee.save(update_fields=["photo"])
        _delete_later(old)
        removed += 1
    return removed
