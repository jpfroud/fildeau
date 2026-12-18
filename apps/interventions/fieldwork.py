"""Le terrain : démarrer, heures, matériel, photos, compte rendu et fin (US4, D-035 à D-040).

Chaque écriture suit le même ordre, dans une transaction :

1. l'intervention est relue et verrouillée parmi celles affectées à l'intervenant ; sinon
   404, sans dire si elle existe (il a pu être retiré entre-temps) ;
2. un formulaire déjà reçu (même jeton d'envoi) n'enregistre rien de plus (D-040) ;
3. une intervention qui n'est plus « Planifiée » ni « En cours » ne se modifie plus (FR-039) ;
4. les valeurs sont contrôlées, puis écrites et journalisées avec le jeton d'envoi.

Les retraits n'ont pas de jeton : retirer deux fois ne fait rien de plus.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Role
from apps.core.audit import record

from . import attachments
from .access import interventions_assigned_to
from .appointments import long_date
from .models import (
    FIELD_OPEN,
    MAX_DAY_MINUTES,
    Assignment,
    Attachment,
    AttachmentKind,
    ContinueAccess,
    ContinueReason,
    FieldSubmission,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
)
from .planning import name_order, today

FORM_USED_ELSEWHERE = (
    "Ce formulaire a déjà servi pour un autre envoi. Rechargez la page, puis recommencez."
)
MAX_QUANTITY = Decimal("9999999.99")
CENTS = Decimal("0.01")
MAX_REPORT = 10_000
MAX_REASON = 1_000
SUGGESTIONS = 200
# Plages d'heures actives d'une personne sur un jour, toutes interventions confondues : une
# toutes les demi-heures en moyenne (T1, B1, D-156).
MAX_DAY_ENTRIES = 48
# Règles du motif de « À poursuivre » ([F160], [F162], D-035, D-151).
KIND_REQUIRED = "Choisissez le motif."
PIECE_REQUIRED = "Décrivez la pièce manquante."
ACCESS_REQUIRED = "Choisissez pourquoi l'accès est impossible."
ACCESS_OTHER_REQUIRED = "Précisez pourquoi l'accès est impossible."
OTHER_REQUIRED = "Précisez le motif."


class FieldLockedError(ValidationError):
    """L'intervention n'est plus « Planifiée » ni « En cours » : plus rien ne se modifie."""


class ReportConflictError(ValidationError):
    """Le compte rendu a changé depuis l'ouverture de l'écran (D-039) : rien n'est écrasé."""

    def __init__(self, current: Intervention):
        super().__init__(
            "Quelqu'un a modifié le compte rendu pendant que vous écriviez : rien n'est "
            "enregistré. Sa version est affichée ; votre texte est gardé : reprenez-le, puis "
            "enregistrez."
        )
        self.current = current.report
        self.updated_by = current.report_updated_by
        self.updated_at = current.report_updated_at


@dataclass(frozen=True)
class Outcome:
    """Résultat d'une écriture : faite, sans changement, ou déjà reçue (renvoi)."""

    changed: bool = True
    replayed: bool = False
    added: tuple = ()
    started_at: datetime | None = None


REPLAYED = Outcome(changed=False, replayed=True)


def locked_message(intervention) -> str:
    """Jamais un statut de facturation : l'intervenant voit « Terminée » (D-031)."""
    return (
        f"L'intervention {intervention.number} est « {intervention.field_status_display} » : "
        "vous ne pouvez plus la modifier."
    )


def fingerprint(text: str) -> str:
    """Empreinte du compte rendu affiché à l'ouverture de l'écran (D-039)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _journal(action, intervention, actor, field="", old="", new="") -> None:
    record(
        action,
        actor=actor,
        object_type="intervention",
        object_id=intervention.pk,
        field=field[:100],
        old_value=old,
        new_value=new,
    )


def _lock(intervention, actor) -> Intervention:
    current = (
        interventions_assigned_to(actor).select_for_update().filter(pk=intervention.pk).first()
    )
    if current is None:
        raise Http404("Intervention introuvable.")
    return current


def _replayed(current, actor, token) -> bool:
    sent = FieldSubmission.objects.filter(token=token).first()
    if sent is None:
        return False
    if (sent.intervention_id, sent.actor_id) != (current.pk, actor.pk):
        raise ValidationError(FORM_USED_ELSEWHERE)
    return True


def _store_token(current, actor, token) -> None:
    FieldSubmission.objects.create(token=token, intervention=current, actor=actor)


def _check_open(current) -> None:
    if current.status not in FIELD_OPEN:
        raise FieldLockedError(locked_message(current))


def _prepare(intervention, actor, token) -> tuple[Intervention, bool]:
    """Intervention verrouillée et ouverte ; vrai si ce formulaire a déjà été reçu."""
    current = _lock(intervention, actor)
    if _replayed(current, actor, token):
        return current, True
    _check_open(current)
    return current, False


def _set_status(current, status, actor, *, also=()) -> None:
    old = current.status
    current.status = status
    current.version += 1
    current.save(update_fields=["status", "version", "updated_at", *also])
    _journal("intervention.status", current, actor, "status", Status(old).label, status.label)


def _clear_starts(current) -> None:
    Assignment.objects.filter(intervention=current, started_at__isnull=False).update(
        started_at=None
    )


# Démarrer -----------------------------------------------------------------------------------


@transaction.atomic
def start(intervention, *, actor, token) -> Outcome:
    """« Démarrer » : heure notée sur l'affectation, « En cours » au premier démarrage."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    assignment = Assignment.objects.select_for_update().get(intervention=current, worker=actor)
    changed = False
    if assignment.started_at is None:
        assignment.started_at = timezone.now()
        assignment.save(update_fields=["started_at"])
        # L'heure notée est journalisée (revue de sécurité de L6, R3, D-069).
        started = f"{timezone.localtime(assignment.started_at):%H:%M}"
        _journal("assignment.start", current, actor, actor.display_name, new=started)
        changed = True
    if current.status == Status.PLANIFIEE:
        _set_status(current, Status.EN_COURS, actor)
        changed = True
    _store_token(current, actor, token)
    return Outcome(changed=changed, started_at=assignment.started_at)


# Heures -------------------------------------------------------------------------------------


def _minutes(start_time, end_time, duration) -> int:
    """Durée de la saisie, ou ValidationError si elle est incohérente (D-036)."""
    if start_time is not None or end_time is not None:
        if start_time is None or end_time is None:
            raise ValidationError("Indiquez le début et la fin, ou une durée.")
        if duration is not None:
            raise ValidationError("Indiquez le début et la fin, ou une durée, pas les deux.")
        if end_time <= start_time:
            raise ValidationError(
                "La fin doit suivre le début. Pour un travail de nuit, saisissez une durée."
            )
        return (end_time.hour - start_time.hour) * 60 + end_time.minute - start_time.minute
    if duration is None:
        raise ValidationError("Indiquez le début et la fin, ou une durée.")
    if not 1 <= duration <= MAX_DAY_MINUTES:
        raise ValidationError("Durée : entre 1 minute et 24 heures.")
    return duration


def _check_day(current, day) -> None:
    if day > today():
        raise ValidationError(
            "Ce jour n'est pas encore passé : saisissez les heures le jour même ou après."
        )
    created = timezone.localdate(current.created_at)
    if day < created:
        raise ValidationError(f"Ce jour est avant la demande, reçue le {created:%d.%m.%Y}.")


def _locked_workers(current, workers) -> list:
    """Intervenants relus et verrouillés : affectés à l'intervention et encore sur le terrain.

    Le verrou (dans l'ordre des identifiants) empêche deux saisies simultanées pour le même
    intervenant de se chevaucher, même sur deux interventions différentes (D-036).
    """
    if not workers:
        raise ValidationError("Choisissez au moins un intervenant.")
    wanted = {worker.pk: worker for worker in workers}
    fresh = {
        worker.pk: worker
        for worker in get_user_model()
        .objects.select_for_update()
        .filter(pk__in=wanted)
        .order_by("pk")
    }
    assigned = set(current.assignments.values_list("worker_id", flat=True))
    for pk, worker in wanted.items():
        found = fresh.get(pk)
        if found is None or pk not in assigned or not found.allows("field"):
            raise ValidationError(
                f"{worker.display_name} n'est pas un intervenant de cette intervention qui "
                "travaille encore sur le terrain : rien n'est enregistré."
            )
    return sorted(fresh.values(), key=name_order)


def _check_worker_day(worker, day, start_time, end_time, minutes, *, exclude=None) -> None:
    """Pas de chevauchement, ni plus de 24 heures, ni plus de ``MAX_DAY_ENTRIES`` plages ce
    jour-là ; ``exclude`` : la ligne corrigée (une correction remplace, elle n'ajoute pas)."""
    others = TimeEntry.objects.filter(worker=worker, day=day, removed_at__isnull=True)
    if exclude is not None:
        others = others.exclude(pk=exclude)
    if others.count() >= MAX_DAY_ENTRIES:
        raise ValidationError(
            f"{worker.display_name} a déjà {MAX_DAY_ENTRIES} plages d'heures le "
            f"{long_date(day)} : rien n'est enregistré. Regroupez des plages, ou retirez celles "
            "en trop."
        )
    if start_time is not None:
        clash = (
            others.filter(start_time__lt=end_time, end_time__gt=start_time)
            .order_by("start_time")
            .first()
        )
        if clash is not None:
            # Les heures en cause, jamais l'autre intervention (FR-005).
            raise ValidationError(
                f"{worker.display_name} a déjà des heures de {clash.start_time:%H:%M} à "
                f"{clash.end_time:%H:%M} le {long_date(day)} : rien n'est enregistré."
            )
    if sum(entry.minutes for entry in others) + minutes > MAX_DAY_MINUTES:
        raise ValidationError(
            f"{worker.display_name} aurait plus de 24 heures le {long_date(day)} : "
            "rien n'est enregistré."
        )


@transaction.atomic
def record_hours(
    intervention,
    *,
    actor,
    token,
    day,
    workers,
    start_time=None,
    end_time=None,
    duration_minutes=None,
    from_timer=False,
) -> Outcome:
    """Heures pour soi et, avec les mêmes heures, pour des collègues affectés (FR-037, D-036)."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    minutes = _minutes(start_time, end_time, duration_minutes)
    _check_day(current, day)
    chosen = _locked_workers(current, workers)
    for worker in chosen:
        _check_worker_day(worker, day, start_time, end_time, minutes)
    entries = []
    for worker in chosen:
        entry = TimeEntry.objects.create(
            intervention=current,
            worker=worker,
            day=day,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=None if start_time is not None else duration_minutes,
            entered_by=actor,
        )
        _journal("time_entry.add", current, actor, worker.display_name, new=entry.label)
        entries.append(entry)
    if current.status == Status.PLANIFIEE:
        _set_status(current, Status.EN_COURS, actor)
    if from_timer:
        Assignment.objects.filter(intervention=current, worker=actor).update(started_at=None)
    _store_token(current, actor, token)
    return Outcome(added=tuple(entries))


def minutes_of(worker, day) -> int:
    """Minutes saisies pour cet intervenant ce jour-là, toutes interventions confondues.

    Tuile « Heures du jour » de son accueil : ses propres heures, jamais un prix (FR-004).
    """
    entries = TimeEntry.objects.filter(worker=worker, day=day, removed_at__isnull=True)
    return sum(entry.minutes for entry in entries)


@transaction.atomic
def remove_time_entry(intervention, entry_id, *, actor) -> bool:
    """Retrait par l'auteur de la saisie ou par l'intervenant concerné ; la ligne reste."""
    current = _lock(intervention, actor)
    entry = (
        TimeEntry.objects.select_for_update()
        .filter(Q(entered_by=actor) | Q(worker=actor), pk=entry_id, intervention=current)
        .first()
    )
    if entry is None:
        raise Http404("Heures introuvables.")
    _check_open(current)
    if entry.is_removed:
        return False
    entry.removed_at = timezone.now()
    entry.removed_by = actor
    entry.save(update_fields=["removed_at", "removed_by"])
    _journal("time_entry.remove", current, actor, entry.worker.display_name, old=entry.label)
    return True


# Matériel -----------------------------------------------------------------------------------


def _check_material(quantity, unit, label) -> tuple[Decimal, str, str]:
    quantity = Decimal(quantity)
    if not quantity.is_finite():
        raise ValidationError("Quantité : un nombre, par exemple 2 ou 1,5.")
    if quantity <= 0:
        raise ValidationError("La quantité doit être plus grande que 0.")
    if quantity > MAX_QUANTITY:
        raise ValidationError("Cette quantité est trop grande.")
    if quantity != quantity.quantize(CENTS):
        raise ValidationError("Quantité : deux décimales au plus.")
    unit = " ".join(str(unit).split())
    label = " ".join(str(label).split())
    if not unit or len(unit) > 20:
        raise ValidationError("Indiquez l'unité (pce, m, kg…), 20 caractères au plus.")
    if not label or len(label) > 200:
        raise ValidationError("Indiquez le libellé du matériel, 200 caractères au plus.")
    return quantity, unit, label


@transaction.atomic
def add_material(intervention, *, actor, token, quantity, unit, label) -> Outcome:
    """Une ligne de matériel : quantité, unité et libellé, jamais de prix (FR-038, D-037)."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    quantity, unit, label = _check_material(quantity, unit, label)
    line = MaterialLine.objects.create(
        intervention=current, quantity=quantity, unit=unit, label=label, added_by=actor
    )
    _journal("material.add", current, actor, label, new=str(line))
    _store_token(current, actor, token)
    return Outcome(added=(line,))


@transaction.atomic
def remove_material(intervention, line_id, *, actor) -> bool:
    """Retrait d'une ligne par son auteur seulement ; la ligne reste, marquée retirée."""
    current = _lock(intervention, actor)
    line = (
        MaterialLine.objects.select_for_update()
        .filter(pk=line_id, intervention=current, added_by=actor)
        .first()
    )
    if line is None:
        raise Http404("Matériel introuvable.")
    _check_open(current)
    if line.is_removed:
        return False
    line.removed_at = timezone.now()
    line.removed_by = actor
    line.save(update_fields=["removed_at", "removed_by"])
    _journal("material.remove", current, actor, line.label, old=str(line))
    return True


def material_suggestions(user) -> list[str]:
    """Libellés proposés, sans rien d'une autre intervention (D-037).

    Ceux que des comptes Technicien ont employés sur au moins deux interventions différentes,
    plus ceux de la personne ; les lignes retirées ne comptent pas. Le texte seul : ni numéro,
    ni lieu, ni quantité, ni auteur. Un libellé écrit par le bureau ou la Direction, même sur
    l'écran du terrain, n'est jamais proposé aux autres : il pourrait contenir un montant
    (revue de sécurité de L6, R1, D-068).
    """
    rows = (
        MaterialLine.objects.filter(removed_at__isnull=True)
        .values("label")
        .annotate(
            uses=Count("intervention", distinct=True, filter=Q(added_by__role=Role.TECHNICIEN)),
            mine=Count("pk", filter=Q(added_by=user)),
        )
        .filter(Q(uses__gte=2) | Q(mine__gte=1))
        .order_by("-uses", "label")[:SUGGESTIONS]
    )
    return [row["label"] for row in rows]


# Photos -------------------------------------------------------------------------------------


def add_photos_from(intervention, reduce, *, actor, token) -> Outcome:
    """Photos décodées seulement pour un formulaire neuf et une intervention ouverte (D-065).

    ``reduce`` décode et réduit les photos (``PhotoForm.reduce``) : il n'est appelé qu'après
    ces deux contrôles, faits sous verrou (revue de sécurité de L6, M1). Appelé hors d'une
    transaction (la vue des photos), le décodage se fait verrou rendu ; ``add_photos`` refait
    les contrôles à l'enregistrement.
    """
    with transaction.atomic():
        if _prepare(intervention, actor, token)[1]:
            return REPLAYED
    return add_photos(intervention, reduce(), actor=actor, token=token)


@transaction.atomic
def add_photos(intervention, photos, *, actor, token) -> Outcome:
    """Photos déjà réduites (``photos.reduce``), visibles du bureau et des affectés (D-038)."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    if not photos:
        raise ValidationError("Choisissez au moins une photo.")
    if len(photos) > attachments.MAX_FILES:
        raise ValidationError(f"Envoyez {attachments.MAX_FILES} photos au plus à la fois.")
    added = attachments.add_all(
        current,
        [(AttachmentKind.PHOTO, photo.as_file(), photo.checked) for photo in photos],
        actor=actor,
    )
    try:
        _store_token(current, actor, token)
    except Exception:
        # Jamais de fichier sans sa ligne : ceux de cet envoi sont effacés aussitôt.
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    return Outcome(added=tuple(added))


@transaction.atomic
def remove_photo(intervention, attachment_id, *, actor) -> bool:
    """Retrait d'une photo par son auteur ; le fichier est effacé, la ligne reste (FR-028).

    Une photo que le bureau a masquée n'existe plus pour le terrain (D-020) : 404. La ligne est
    verrouillée, comme dans ``attachments.set_visibility``, pour que les deux ne se croisent pas.
    """
    current = _lock(intervention, actor)
    photo = (
        Attachment.objects.select_for_update()
        .filter(
            pk=attachment_id,
            intervention=current,
            kind=AttachmentKind.PHOTO,
            uploaded_by=actor,
            visible_to_field=True,
        )
        .first()
    )
    if photo is None:
        raise Http404("Photo introuvable.")
    _check_open(current)
    return attachments.remove_attachment(photo, actor=actor)


# Compte rendu -------------------------------------------------------------------------------


def clean_report(text) -> str:
    return str(text).replace("\r\n", "\n").replace("\r", "\n").strip()


@transaction.atomic
def save_report(intervention, *, actor, token, text, base) -> Outcome:
    """Compte rendu commun ; jamais écrasé si quelqu'un l'a changé entre-temps (D-039)."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    if base != fingerprint(current.report):
        raise ReportConflictError(current)
    text = clean_report(text)
    if len(text) > MAX_REPORT:
        raise ValidationError(f"Le compte rendu fait {MAX_REPORT} caractères au plus.")
    if text == current.report:
        _store_token(current, actor, token)
        return Outcome(changed=False)
    before = current.report
    current.report = text
    current.report_updated_at = timezone.now()
    current.report_updated_by = actor
    current.version += 1
    current.save(
        update_fields=["report", "report_updated_at", "report_updated_by", "version", "updated_at"]
    )
    _journal("intervention.update", current, actor, "report", before, text)
    _store_token(current, actor, token)
    return Outcome()


# Fin de l'intervention ----------------------------------------------------------------------


def end_warnings(intervention, actor) -> list[str]:
    """Avertissements de « Fin de l'intervention » (D-035) : ils n'empêchent rien."""
    warnings = []
    with_hours = set(
        intervention.time_entries.filter(removed_at__isnull=True).values_list(
            "worker_id", flat=True
        )
    )
    # « Terminée » et « À poursuivre » effacent les démarrages de tous : chacun est signalé,
    # celui d'un collègue compris (revue de la PR 11).
    starts = (
        Assignment.objects.filter(intervention=intervention, started_at__isnull=False)
        .exclude(worker_id__in=with_hours)
        .select_related("worker")
        .order_by("started_at")
    )
    for assignment in starts:
        at = f"{timezone.localtime(assignment.started_at):%H:%M}"
        if assignment.worker_id == actor.pk:
            warnings.append(
                f"Vous avez démarré à {at} sans saisir vos heures : "
                "« Terminer », sur la fiche, les prépare."
            )
        else:
            warnings.append(
                f"{assignment.worker.display_name} a démarré à {at} sans saisir ses heures : "
                "saisissez-les avant de terminer, sinon l'heure de démarrage sera perdue."
            )
    if not with_hours:
        warnings.append("Aucune heure n'est saisie.")
    if not intervention.report.strip():
        warnings.append("Le compte rendu est vide.")
    return warnings


@transaction.atomic
def finish(intervention, *, actor, token) -> Outcome:
    """« Intervention terminée » : ensuite, plus rien ne se modifie sur le terrain."""
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    _set_status(current, Status.TERMINEE, actor)
    _clear_starts(current)
    _store_token(current, actor, token)
    return Outcome()


def _reason_label(kind) -> str:
    return ContinueReason(kind).label if kind else ""


def _access_label(access) -> str:
    return ContinueAccess(access).label if access else ""


def continue_problems(kind, access, reason) -> dict[str, str]:
    """Règles du motif de « À poursuivre » ([F160], [F162], D-151), par champ du formulaire ;
    vide si le motif est complet. ``reason`` est déjà nettoyée ; ``access`` ne compte que pour
    « Accès impossible ». Le formulaire et ``to_continue`` appliquent les mêmes."""
    if kind not in ContinueReason.values:
        return {"kind": KIND_REQUIRED}
    if kind == ContinueReason.ACCES_IMPOSSIBLE:
        if access not in ContinueAccess.values:
            return {"access": ACCESS_REQUIRED}
        if access == ContinueAccess.AUTRE and not reason:
            return {"reason": ACCESS_OTHER_REQUIRED}
    elif not reason:
        piece = kind == ContinueReason.PIECE_MANQUANTE
        return {"reason": PIECE_REQUIRED if piece else OTHER_REQUIRED}
    if len(reason) > MAX_REASON:
        return {"reason": f"Le motif fait {MAX_REASON} caractères au plus."}
    return {}


def _checked_reason(kind, access, reason) -> tuple[str, str]:
    """Raison d'accès et précision retenues ; ValidationError par champ si une règle manque."""
    reason = clean_report(reason)
    access = access if kind == ContinueReason.ACCES_IMPOSSIBLE else ""
    problems = continue_problems(kind, access, reason)
    if problems:
        raise ValidationError({field: [message] for field, message in problems.items()})
    return access, reason


def to_continue_from(intervention, reduce, *, actor, token, kind, access="", reason="") -> Outcome:
    """« À poursuivre » avec une photo : décodée seulement pour un formulaire neuf, une
    intervention ouverte et un motif complet (D-065, comme ``add_photos_from``).

    ``reduce`` rend la photo réduite (``EndForm.reduce``) ou None. Appelé hors d'une
    transaction (vue de fin), le décodage se fait verrou rendu ; ``to_continue`` refait tout.
    """
    with transaction.atomic():
        if _prepare(intervention, actor, token)[1]:
            return REPLAYED
        _checked_reason(kind, access, reason)
    return to_continue(
        intervention,
        actor=actor,
        token=token,
        kind=kind,
        access=access,
        reason=reason,
        photo=reduce(),
    )


@transaction.atomic
def to_continue(intervention, *, actor, token, kind, access="", reason="", photo=None) -> Outcome:
    """« À poursuivre » avec un motif (US4-9, D-151) ; le bureau la reprogrammera (L4).

    ``photo`` (facultative, déjà réduite par ``photos.reduce``) rejoint les photos de
    l'intervention et reste liée au motif ; sans photo, l'ancienne n'est plus liée (elle reste
    parmi les photos).
    """
    current, replayed = _prepare(intervention, actor, token)
    if replayed:
        return REPLAYED
    access, reason = _checked_reason(kind, access, reason)
    added = []
    if photo is not None:
        added = attachments.add_all(
            current, [(AttachmentKind.PHOTO, photo.as_file(), photo.checked)], actor=actor
        )
    try:
        _write_reason(current, actor, kind, access, reason, added[0] if added else None)
        _clear_starts(current)
        _store_token(current, actor, token)
    except Exception:
        # Jamais de fichier sans sa ligne : la photo de cet envoi est effacée aussitôt.
        for attachment in added:
            default_storage.delete(attachment.file.name)
        raise
    return Outcome(added=tuple(added))


def _write_reason(current, actor, kind, access, reason, photo) -> None:
    before = (
        current.continue_reason_kind,
        current.continue_access,
        current.continue_reason,
        current.continue_photo if current.continue_photo_id else None,
    )
    current.continue_reason_kind = kind
    current.continue_access = access
    current.continue_reason = reason
    current.continue_photo = photo
    _set_status(
        current,
        Status.A_POURSUIVRE,
        actor,
        also=("continue_reason_kind", "continue_access", "continue_reason", "continue_photo"),
    )
    changes = (
        ("continue_reason_kind", _reason_label(before[0]), _reason_label(kind)),
        ("continue_access", _access_label(before[1]), _access_label(access)),
        ("continue_reason", before[2], reason),
    )
    for field, old, new in changes:
        if old != new:
            _journal("intervention.update", current, actor, field, old, new)
    # Photos comparées par pièce jointe : deux photos peuvent porter le même nom.
    old_photo = before[3]
    if getattr(old_photo, "pk", None) != getattr(photo, "pk", None):
        _journal(
            "intervention.update",
            current,
            actor,
            "continue_photo",
            old_photo.original_name if old_photo else "",
            photo.original_name if photo else "",
        )
