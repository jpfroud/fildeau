"""Ajouter, modifier et retirer un document de la rubrique (lot F8 ; D-285, FR-004 à FR-008).

Chaque geste refait ses contrôles côté serveur, même si la page a déjà prévenu, et refuse tout
compte qui n'est pas du bureau. Un envoi range tout ou rien : un seul fichier refusé et rien
n'est écrit (D-026) ; un échec après l'écriture des fichiers les efface.
"""

import logging

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.core import office_files
from apps.core.audit import record
from apps.core.uploads import save_upload
from apps.interventions.access import check_office
from apps.worksites import files as worksite_files
from apps.worksites.models import DocumentKind, Worksite

from . import targets
from .files import generated_name
from .models import MAX_LABEL, Document

# Mêmes mots sur le formulaire d'un chantier (apps/worksites/forms.py, C-G11) ; « Bureau
# seulement » est un rond, que field.js choisit dès que « Contient des prix » est coché.
PRICES_STAY_IN_OFFICE = (
    "Un document qui contient des prix reste au bureau : choisissez «\u00a0Bureau "
    "seulement\u00a0» ou décochez «\u00a0Contient des prix\u00a0»."
)
NO_FILE = "Choisissez au moins un fichier."
TOO_MANY = f"{office_files.MAX_FILES} fichiers au plus par envoi : envoyez le reste ensuite."
LABEL_FOR_ONE = (
    "Un titre se donne à un seul fichier : videz le titre, ou envoyez les fichiers un à un."
)
LABEL_TOO_LONG = f"Le libellé fait {MAX_LABEL} caractères au plus."
ALREADY_REMOVED = "Ce document était déjà retiré."
TARGET_GONE = "Ce rattachement n'existe plus : choisissez-en un autre."
YES, NO = "oui", "non"

logger = logging.getLogger(__name__)


def clean_label(label: str) -> str:
    """Libellé sur une ligne, espaces resserrés ; ValidationError s'il est trop long."""
    label = " ".join((label or "").split())
    if len(label) > MAX_LABEL:
        raise ValidationError(LABEL_TOO_LONG)
    return label


def check_visibility(*, team_visible: bool, has_prices: bool) -> None:
    if team_visible and has_prices:
        raise ValidationError(PRICES_STAY_IN_OFFICE)


def add(
    files,
    *,
    target,
    actor,
    label: str = "",
    is_plan: bool = False,
    team_visible: bool = False,
    has_prices: bool = False,
) -> list:
    """Range 1 à 10 fichiers avec ce rattachement (un objet du répertoire, une intervention ou un
    chantier ; None : l'entreprise). Tous les contrôles avant la moindre écriture ; tout ou rien.

    Un chantier garde lui-même ses plans et documents (D-289) : son propre service les range, avec
    ses contrôles et ses droits ; rien n'entre alors dans la rubrique."""
    check_office(actor)
    files = [uploaded for uploaded in files if uploaded]
    if not files:
        raise ValidationError(NO_FILE)
    if len(files) > office_files.MAX_FILES:
        raise ValidationError(TOO_MANY)
    check_visibility(team_visible=team_visible, has_prices=has_prices)
    label = clean_label(label)
    if label and len(files) > 1:
        raise ValidationError(LABEL_FOR_ONE)
    if isinstance(target, Worksite):
        return worksite_files.add_documents(
            target,
            files,
            actor=actor,
            kind=DocumentKind.PLAN if is_plan else DocumentKind.DOCUMENT,
            label=label,
            has_prices=has_prices,
            team_visible=team_visible,
        )
    attached = targets.fields(target)
    checked = office_files.check_all(files)
    for item in checked:
        office_files.check_use(item.content_type, is_plan=is_plan, team_visible=team_visible)
    written: list[str] = []
    try:
        for uploaded, item in zip(files, checked, strict=True):
            written.append(save_upload(generated_name(item.content_type), uploaded))
        with transaction.atomic():
            documents = [
                Document.objects.create(
                    file=name,
                    original_name=item.original_name,
                    content_type=item.content_type,
                    size=item.size,
                    sha256=item.sha256,
                    label=label,
                    is_plan=is_plan,
                    team_visible=team_visible,
                    has_prices=has_prices,
                    uploaded_by=actor,
                    **attached,
                )
                for name, item in zip(written, checked, strict=True)
            ]
            for document in documents:
                record(
                    "document.add",
                    actor=actor,
                    object_type="document",
                    object_id=document.pk,
                    field=targets.label(target)[:100],
                    new_value=document.title,
                )
    except Exception:
        for name in written:
            default_storage.delete(name)
        raise
    return documents


def _yes_no(value: bool) -> str:
    return YES if value else NO


def _visibility(*, team_visible: bool, has_prices: bool) -> str:
    if has_prices:
        return "bureau seulement, contient des prix"
    return "montré à l'équipe" if team_visible else "bureau seulement"


def update(
    document,
    *,
    actor,
    target,
    label: str = "",
    is_plan: bool = False,
    team_visible: bool = False,
    has_prices: bool = False,
) -> Document:
    """Corrige le libellé, « C'est un plan », le rattachement ou la visibilité (FR-008).

    La ligne est verrouillée ; un document retiré entre-temps n'est plus modifié ; chaque
    champ changé passe au journal avec sa valeur d'avant et d'après."""
    check_office(actor)
    check_visibility(team_visible=team_visible, has_prices=has_prices)
    label = clean_label(label)
    if target is not None and not type(target).objects.filter(pk=target.pk).exists():
        raise ValidationError(TARGET_GONE)
    with transaction.atomic():
        current = Document.objects.select_for_update().get(pk=document.pk)
        if current.is_removed:
            raise ValidationError(ALREADY_REMOVED)
        office_files.check_use(current.content_type, is_plan=is_plan, team_visible=team_visible)
        before = {
            "label": current.title,
            "is_plan": _yes_no(current.is_plan),
            "target": targets.label(current.target),
            "visibility": _visibility(
                team_visible=current.team_visible, has_prices=current.has_prices
            ),
        }
        current.label = label
        current.is_plan = is_plan
        for name, value in targets.fields(target).items():
            setattr(current, name, value)
        current.team_visible = team_visible
        current.has_prices = has_prices
        after = {
            "label": current.title,
            "is_plan": _yes_no(is_plan),
            "target": targets.label(target),
            "visibility": _visibility(team_visible=team_visible, has_prices=has_prices),
        }
        current.save(
            update_fields=[
                "label",
                "is_plan",
                "building",
                "location",
                "intervention",
                "team_visible",
                "has_prices",
            ]
        )
        for name, old in before.items():
            if after[name] != old:
                record(
                    "document.update",
                    actor=actor,
                    object_type="document",
                    object_id=current.pk,
                    field=name,
                    old_value=old,
                    new_value=after[name],
                )
    return current


def remove(document, *, actor) -> Document:
    """Retire le document (FR-008, FR-027) : la ligne et le journal restent ; le fichier est
    effacé une fois le retrait enregistré. Deux retraits en même temps : un seul passe, l'autre
    reçoit ``ALREADY_REMOVED``."""
    check_office(actor)
    with transaction.atomic():
        current = Document.objects.select_for_update().get(pk=document.pk)
        if current.is_removed:
            raise ValidationError(ALREADY_REMOVED)
        current.removed_at = timezone.now()
        current.removed_by = actor
        current.save(update_fields=["removed_at", "removed_by"])
        record(
            "document.remove",
            actor=actor,
            object_type="document",
            object_id=current.pk,
            field=targets.label(current.target)[:100],
            old_value=current.title,
        )
        name = current.file.name
        transaction.on_commit(lambda: erase(name), robust=True)
    return current


def erase(name: str) -> bool:
    """Efface le fichier d'un document retiré ; un échec est noté pour l'exploitation (le
    retrait reste : le fichier n'est plus servi, la ligne étant retirée)."""
    try:
        default_storage.delete(name)
    except OSError:
        logger.warning("Fichier d'un document retiré non effacé : %s", name, exc_info=True)
        return False
    return True
