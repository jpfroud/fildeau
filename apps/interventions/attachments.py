"""Pièces jointes : ajout, visibilité et retrait (FR-025 à FR-028, D-020, D-026).

Chaque action est journalisée sur l'intervention (le journal d'une demande se lit d'une seule
requête). Le fichier est écrit sous un nom généré ; si l'enregistrement échoue ensuite, il
est effacé aussitôt. Un retrait efface le fichier seulement après la validation de la
transaction : en cas d'échec, la pièce et son fichier restent intacts.
"""

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.uploads import CheckedFile, check_file, generated_name, save_upload

from .access import interventions_visible_to
from .models import MAX_ATTACHMENT_SIZE, Attachment, AttachmentKind, PhotoLabel

FOLDER = "pieces-jointes"
MAX_FILES = 10
YES_NO = {True: "oui", False: "non"}
# Étiquette d'une photo (F1, D-197) : « Avant », « Pendant », « Après », ou aucune (par défaut).
LABELS = {"": "Aucune", **dict(PhotoLabel.choices)}
UNKNOWN_LABEL = "Choisissez « Avant », « Pendant », « Après » ou aucune étiquette."


def check(uploaded) -> CheckedFile:
    """Contenu reconnu (PDF ou image JPEG, PNG, WebP) et 20 Mo au plus, ou ValidationError.
    Une image perd sa position et les informations du téléphone : l'envoi en est changé."""
    return check_file(uploaded, max_size=MAX_ATTACHMENT_SIZE, strip_details=True)


def attachments_visible_to(user):
    """Pièces jointes que cette personne peut ouvrir.

    Le bureau : toutes celles des demandes qu'il voit. Un intervenant : seulement celles
    marquées « visible par le technicien », non retirées, des interventions planifiées qui lui
    sont affectées (D-020, D-031).
    """
    queryset = Attachment.objects.filter(intervention__in=interventions_visible_to(user))
    if user.is_authenticated and user.allows("office"):
        return queryset
    return queryset.filter(visible_to_field=True, removed_at__isnull=True)


PRICES_STAY = "Un document qui contient des prix reste au bureau."


def _visible(kind, shown, has_prices) -> bool:
    """Bon et autres documents « Bureau seulement » d'avance, photos montrées (D-020, D-643) ;
    un document qui contient des prix n'est jamais montré au technicien."""
    if has_prices:
        return False
    if shown is None:
        return kind == AttachmentKind.PHOTO
    return bool(shown)


def add_attachment(
    intervention, uploaded, *, kind, actor, checked=None, label="", shown=None, has_prices=False
) -> Attachment:
    checked = checked or check(uploaded)
    if label not in LABELS or (label and kind != AttachmentKind.PHOTO):
        raise ValidationError(UNKNOWN_LABEL)
    name = save_upload(generated_name(FOLDER, checked), uploaded)
    try:
        with transaction.atomic():
            attachment = Attachment.objects.create(
                intervention=intervention,
                file=name,
                original_name=checked.original_name,
                content_type=checked.content_type,
                size=checked.size,
                sha256=checked.sha256,
                kind=kind,
                visible_to_field=_visible(kind, shown, has_prices),
                has_prices=has_prices,
                uploaded_by=actor,
                label=label,
            )
            record(
                "attachment.add",
                actor=actor,
                object_type="intervention",
                object_id=intervention.pk,
                field=kind,
                new_value=checked.original_name,
            )
    except Exception:
        default_storage.delete(name)
        raise
    return attachment


def add_all(
    intervention, checked_files, *, actor, label="", shown=None, has_prices=False
) -> list[Attachment]:
    """Fichiers déjà contrôlés ; un échec efface aussi ceux de cet envoi déjà écrits. « Montré au
    technicien » et « Contient des prix » valent pour les autres documents de l'envoi, jamais
    pour le bon ni une photo (D-643)."""
    added: list[Attachment] = []
    try:
        for kind, uploaded, checked in checked_files:
            chosen = (
                {"shown": shown, "has_prices": has_prices}
                if kind == AttachmentKind.DOCUMENT
                else {}
            )
            added.append(
                add_attachment(
                    intervention,
                    uploaded,
                    kind=kind,
                    actor=actor,
                    checked=checked,
                    label=label,
                    **chosen,
                )
            )
    except Exception:
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    return added


@transaction.atomic
def set_visibility(attachment, visible: bool, *, actor) -> bool:
    """Case « visible par le technicien » (D-020) ; journalisée avec avant et après."""
    attachment = Attachment.objects.select_for_update().get(pk=attachment.pk)
    if attachment.is_removed or attachment.visible_to_field == visible:
        return False
    if visible and attachment.has_prices:
        return False  # « Contient des prix » : il reste au bureau (D-643)
    before = attachment.visible_to_field
    attachment.visible_to_field = visible
    attachment.save(update_fields=["visible_to_field"])
    record(
        "attachment.visibility",
        actor=actor,
        object_type="intervention",
        object_id=attachment.intervention_id,
        field=attachment.original_name[:100],
        old_value=YES_NO[before],
        new_value=YES_NO[visible],
    )
    return True


@transaction.atomic
def set_label(attachment, label: str, *, actor) -> bool:
    """Étiquette d'une photo (F1, D-197, FR-023) ; journalisée avec avant et après. Faux si
    rien ne change. L'appelant a déjà vérifié les droits et que c'est une photo active."""
    if label not in LABELS:
        raise ValidationError(UNKNOWN_LABEL)
    attachment = Attachment.objects.select_for_update().get(pk=attachment.pk)
    if attachment.is_removed or attachment.kind != AttachmentKind.PHOTO:
        raise ValidationError(UNKNOWN_LABEL)
    if attachment.label == label:
        return False
    before = attachment.label
    attachment.label = label
    attachment.save(update_fields=["label"])
    record(
        "attachment.label",
        actor=actor,
        object_type="intervention",
        object_id=attachment.intervention_id,
        field=attachment.original_name[:100],
        old_value=LABELS[before],
        new_value=LABELS[label],
    )
    return True


@transaction.atomic
def remove_attachment(attachment, *, actor) -> bool:
    """Retrait d'une pièce ajoutée par erreur (FR-028) : la ligne et le journal restent."""
    attachment = Attachment.objects.select_for_update().get(pk=attachment.pk)
    if attachment.is_removed:
        return False
    attachment.removed_at = timezone.now()
    attachment.removed_by = actor
    attachment.save(update_fields=["removed_at", "removed_by"])
    record(
        "attachment.remove",
        actor=actor,
        object_type="intervention",
        object_id=attachment.intervention_id,
        field=attachment.kind,
        new_value=attachment.original_name,
    )
    name = attachment.file.name
    transaction.on_commit(lambda: default_storage.delete(name))
    return True
