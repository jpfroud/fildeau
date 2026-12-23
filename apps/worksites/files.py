"""Photos, observations, plans et documents d'un chantier (FR-014, FR-015, FR-040 à FR-042).

Même chaîne que les pièces jointes des interventions (D-227) : contenu reconnu, 20 Mo au plus,
photos réduites à 2048 px en JPEG sans métadonnées, nom généré sous ``chantiers/…``. Le bureau
ajoute les mêmes fichiers que dans « Documents », vidéos et tableurs compris (D-694). Le
fichier est écrit avant la ligne ; si l'enregistrement échoue, il est effacé aussitôt. Un
retrait est doux (la ligne reste, B-77) et le fichier n'est effacé qu'après la validation.
Les droits (voir le chantier, auteur ou bureau) sont vérifiés par la vue.
"""

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.core import office_files
from apps.core.audit import record
from apps.core.uploads import generated_name, save_upload
from apps.interventions import attachments as attachment_chain
from apps.interventions import photos as photo_chain

from .access import can_withdraw, closed_to_subcontractors
from .models import Document, DocumentKind, Observation, Photo, Step, Worksite
from .services import FROZEN_FOR_FIELD

PHOTOS = "chantiers/photos"
DOCUMENTS = "chantiers/documents"
CANCELLED = "Ce chantier est annulé : réactivez-le d'abord."
STEP_ELSEWHERE = "Cette étape n'appartient pas à ce chantier."
STEP_GONE = "Cette étape a été retirée."
# Document envoyé par l'équipe d'une étape (lot L5, rang 17, D-488, TM-102).
NOT_IN_TEAM = "Vous n'êtes pas dans l'équipe de cette étape : choisissez une de vos étapes."
TEAM_CLOSED = "Ce chantier est terminé : le bureau seul y ajoute encore un document."
ASK_THE_OFFICE = "Demandez au bureau pour le retirer."


def locked_open(worksite: Worksite) -> Worksite:
    """Chantier verrouillé, refusé s'il est annulé (photos, observations, travaux
    supplémentaires, documents)."""
    current = Worksite.objects.select_for_update().get(pk=worksite.pk)
    if current.is_cancelled:
        raise ValidationError(CANCELLED)
    return current


def _check_open_to(actor, worksite: Worksite) -> None:
    """Sous-traitant (lot F11, FR-023) : sur un chantier terminé ou facturé, rien ne s'ajoute
    ni ne se retire (relu sous le verrou du chantier : la vue l'a déjà dit, une fin entre-temps
    est refusée)."""
    if actor.is_subcontractor and closed_to_subcontractors(worksite):
        raise ValidationError(FROZEN_FOR_FIELD)


def check_step(worksite: Worksite, step: Step | None) -> None:
    """Étape relue sous le verrou du chantier, que son retrait prend aussi
    (``services._locked_step``) : retirée pendant que la photo se préparait, elle est refusée."""
    if step is None:
        return
    if step.worksite_id != worksite.pk:
        raise ValidationError(STEP_ELSEWHERE)
    step.refresh_from_db(fields=["removed_at"])
    if step.removed_at is not None:
        raise ValidationError(STEP_GONE)


def _delete_later(name: str) -> None:
    """Fichier effacé seulement si la transaction est validée (sinon il reste, avec sa ligne)."""
    transaction.on_commit(lambda: default_storage.delete(name))


class RefusedPhoto(ValidationError):
    """Photo que le serveur n'a pas pu lire ou réduire ; ``rank`` : la combientième de l'envoi."""

    def __init__(self, error: ValidationError, rank: int):
        super().__init__(error)
        self.rank = rank


def reduce_all(uploads) -> list:
    """Photos réduites, une à une (tour de décodage commun, D-065) ; ``RefusedPhoto`` sinon."""
    reduced = []
    for rank, uploaded in enumerate(uploads, 1):
        try:
            reduced.append(photo_chain.reduce(uploaded))
        except ValidationError as error:
            raise RefusedPhoto(error, rank) from error
    return reduced


def add_photos(
    worksite: Worksite,
    reduced,
    *,
    actor,
    step: Step | None = None,
    observation=None,
    extra_work=None,
) -> list[Photo]:
    """Photos déjà réduites (``reduce_all``) ; chaque fichier écrit est effacé si la ligne ne
    l'est pas. Une photo jointe à l'observation ou au travail supplémentaire d'une étape porte
    cette étape (data-model) : elle compte comme photo de l'étape et s'affiche avec elle."""
    owner = observation or extra_work
    if owner is not None:
        step = owner.step
    saved: list[str] = []
    try:
        with transaction.atomic():
            current = locked_open(worksite)
            _check_open_to(actor, current)
            check_step(current, step)
            added = []
            for photo in reduced:
                name = save_upload(generated_name(PHOTOS, photo.checked), photo.as_file())
                saved.append(name)
                added.append(
                    Photo.objects.create(
                        worksite=current,
                        step=step,
                        observation=observation,
                        extra_work=extra_work,
                        file=name,
                        original_name=photo.checked.original_name,
                        size=photo.checked.size,
                        uploaded_by=actor,
                    )
                )
                record(
                    "worksite.photo_add",
                    actor=actor,
                    object_type="worksite",
                    object_id=current.pk,
                    field=f"step:{step.pk}" if step else "",
                    new_value=photo.checked.original_name,
                )
    except Exception:
        for name in saved:
            default_storage.delete(name)
        raise
    return added


@transaction.atomic
def remove_photo(photo: Photo, *, actor) -> bool:
    """Retrait doux d'une photo ; la photo du chantier choisie est vidée si c'était elle."""
    current = locked_open(photo.worksite)
    _check_open_to(actor, current)
    locked = Photo.objects.select_for_update().get(pk=photo.pk)
    if locked.removed_at is not None:
        return False
    locked.removed_at, locked.removed_by = timezone.now(), actor
    locked.save(update_fields=["removed_at", "removed_by"])
    if current.cover_id == locked.pk:
        current.cover = None
        current.save(update_fields=["cover", "updated_at"])
    record(
        "worksite.photo_remove",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        old_value=locked.original_name,
    )
    _delete_later(locked.file.name)
    return True


def add_observation(
    worksite: Worksite, *, actor, text: str, step: Step | None = None, reduced=()
) -> Observation:
    """Observation (et ses photos) ; aucune notification ([F146])."""
    with transaction.atomic():
        current = locked_open(worksite)
        _check_open_to(actor, current)
        check_step(current, step)
        observation = Observation.objects.create(
            worksite=current, step=step, text=text, author=actor
        )
        record(
            "worksite.observation_add",
            actor=actor,
            object_type="worksite",
            object_id=current.pk,
            field=f"step:{step.pk}" if step else "",
        )
        if reduced:
            add_photos(current, reduced, actor=actor, observation=observation)
    return observation


@transaction.atomic
def remove_observation(observation: Observation, *, actor) -> bool:
    """Retrait doux d'une observation ; ses photos restent sur le chantier."""
    current = locked_open(observation.worksite)
    _check_open_to(actor, current)
    locked = Observation.objects.select_for_update().get(pk=observation.pk)
    if locked.removed_at is not None:
        return False
    locked.removed_at, locked.removed_by = timezone.now(), actor
    locked.save(update_fields=["removed_at", "removed_by"])
    record(
        "worksite.observation_remove",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
    )
    return True


def _check_team(actor, worksite: Worksite, step: Step) -> None:
    """Envoi de l'équipe, relu sous le verrou du chantier (rang 17, TM-102) : une étape de ce
    chantier, non retirée, dont la personne est dans l'équipe ; un chantier ni facturé (au
    terrain, sans le mot), ni terminé pour un sous-traitant."""
    check_step(worksite, step)
    if worksite.is_invoiced:
        raise ValidationError(TEAM_CLOSED)
    _check_open_to(actor, worksite)
    if not step.team.filter(pk=actor.pk).exists():
        raise ValidationError(NOT_IN_TEAM)


def add_document(
    worksite: Worksite, uploaded, *, actor, kind, label, has_prices, team_visible, step=None
):
    """Un seul plan ou document ; avec ``step`` : l'envoi d'un membre de son équipe
    (``add_team_document``), contrôlé sous le verrou du chantier."""
    return add_documents(
        worksite,
        [uploaded],
        actor=actor,
        kind=kind,
        label=label,
        has_prices=has_prices,
        team_visible=team_visible,
        step=step,
    )[0]


def add_documents(
    worksite: Worksite, uploads, *, actor, kind, label, has_prices, team_visible, step=None
) -> list[Document]:
    """Plans ou documents (FR-040), tout ou rien comme dans « Documents » (C-G11) : chaque
    fichier contrôlé avant la moindre écriture, puis tous rangés ensemble ; jamais « avec prix »
    et « visible par l'équipe » ensemble (formulaire, ici et contrainte de la base). Le bureau :
    les fichiers de la rubrique (D-694) ; l'équipe d'une étape (``step``) : PDF ou image."""
    if has_prices and team_visible:
        raise ValidationError("Un document qui contient des prix n'est jamais montré à l'équipe.")
    if step is None:
        checked = office_files.check_all(uploads)
    else:
        checked = [attachment_chain.check(uploaded) for uploaded in uploads]
    for item in checked:
        office_files.check_use(
            item.content_type, is_plan=kind == DocumentKind.PLAN, team_visible=team_visible
        )
    saved: list[str] = []
    try:
        for item, uploaded in zip(checked, uploads, strict=True):
            suffix = office_files.extension(item.content_type)
            saved.append(save_upload(generated_name(DOCUMENTS, item, extension=suffix), uploaded))
        with transaction.atomic():
            current = locked_open(worksite)
            if step is not None:
                _check_team(actor, current, step)
            added = []
            for item, name in zip(checked, saved, strict=True):
                document = Document(
                    worksite=current,
                    step=step,
                    kind=kind,
                    label=label,
                    file=name,
                    original_name=item.original_name,
                    content_type=item.content_type,
                    size=item.size,
                    has_prices=has_prices,
                    team_visible=team_visible,
                    uploaded_by=actor,
                )
                document.full_clean()
                document.save()
                added.append(document)
                record(
                    "worksite.document_add",
                    actor=actor,
                    object_type="worksite",
                    object_id=current.pk,
                    field=kind,
                    new_value=document.title,
                )
    except Exception:
        for name in saved:
            default_storage.delete(name)
        raise
    return added


def add_team_document(worksite: Worksite, uploaded, *, actor, step: Step, label: str):
    """Document envoyé par un membre de l'équipe d'une étape (lot L5, rang 17, D-488,
    TM-102) : la chaîne du bureau (taille, type reconnu sur le contenu, nom généré), rangé
    dans « Documents », lié à l'étape, montré à l'équipe et jamais « Contient des prix » ; le
    bureau le cache, le reclasse ou le retire ensuite (``update_document``)."""
    return add_document(
        worksite,
        uploaded,
        actor=actor,
        kind=DocumentKind.DOCUMENT,
        label=label,
        has_prices=False,
        team_visible=True,
        step=step,
    )


DOCUMENT_FIELDS = {
    "kind": "Classement",
    "label": "Libellé",
    "has_prices": "Contient des prix",
    "team_visible": "Montré à l'équipe",
}
YES_NO = {True: "oui", False: "non"}


def _shown(name: str, value) -> str:
    if isinstance(value, bool):
        return YES_NO[value]
    if name == "kind":
        return dict(Document._meta.get_field("kind").flatchoices).get(value, value)
    return str(value)


@transaction.atomic
def update_document(document: Document, *, actor, **values) -> list[str]:
    """Libellé, classement et cases d'un document ; au journal, élément par élément."""
    current = locked_open(document.worksite)
    locked = Document.objects.select_for_update().get(pk=document.pk)
    if locked.removed_at is not None:
        raise ValidationError("Ce document a été retiré.")
    before = {name: getattr(locked, name) for name in values if name in DOCUMENT_FIELDS}
    for name, value in values.items():
        if name not in DOCUMENT_FIELDS:
            raise ValueError(name)
        setattr(locked, name, value)
    office_files.check_use(
        locked.content_type,
        is_plan=locked.kind == DocumentKind.PLAN,
        team_visible=locked.team_visible,
    )
    locked.full_clean()
    locked.save()
    changed = []
    for name, old in before.items():
        new = getattr(locked, name)
        if old == new:
            continue
        record(
            "worksite.document_update",
            actor=actor,
            object_type="worksite",
            object_id=current.pk,
            field=name,
            old_value=f"{locked.title} : {_shown(name, old)}",
            new_value=f"{locked.title} : {_shown(name, new)}",
        )
        changed.append(DOCUMENT_FIELDS[name])
    return changed


@transaction.atomic
def withdraw_document(document: Document, *, actor) -> bool:
    """L'ouvrier retire le document qu'il a envoyé (R34-2, D-804) : l'équipe ne le voit plus, rien
    n'est effacé, le bureau le garde. Droit et jour relus sous le verrou ; ``False`` s'il n'était
    déjà plus montré."""
    current = locked_open(document.worksite)
    locked = Document.objects.select_for_update().get(pk=document.pk)
    if locked.removed_at is not None or not locked.team_visible:
        return False
    if not can_withdraw(actor, current, locked):
        raise ValidationError(ASK_THE_OFFICE)
    locked.team_visible = False
    locked.save(update_fields=["team_visible"])
    record(
        "worksite.document_withdraw",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        field=f"document:{locked.pk}",
        old_value=locked.title,
    )
    return True


@transaction.atomic
def remove_document(document: Document, *, actor) -> bool:
    """Retrait doux d'un plan ou d'un document ; fichier effacé après la validation."""
    current = locked_open(document.worksite)
    locked = Document.objects.select_for_update().get(pk=document.pk)
    if locked.removed_at is not None:
        return False
    locked.removed_at, locked.removed_by = timezone.now(), actor
    locked.save(update_fields=["removed_at", "removed_by"])
    record(
        "worksite.document_remove",
        actor=actor,
        object_type="worksite",
        object_id=current.pk,
        old_value=locked.title,
    )
    _delete_later(locked.file.name)
    return True
