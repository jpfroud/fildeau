"""Documents d'un employé : contrat, permis, attestation, certificat de formation (lot L6,
spec 010, US8, FR-027 à FR-032, D-422, D-423), et fiches de salaire (US11, D-864).

Deux lecteurs seulement, contrôlés à chaque adresse : la Direction (elle ajoute, ouvre et
retire) et la personne elle-même (elle ouvre les siens). Le Bureau n'en sait rien, pas même le
nombre. Jamais un document de santé : aucune sorte ne lui correspond et la page le dit.

Les fiches de salaire ont leurs propres fonctions (``payslips_of``, ``add_payslip``,
``remove_payslip``) : le Bureau et la Direction les rangent, la personne ouvre les siennes. Les
fonctions des documents ne les rendent jamais, et l'inverse : le Bureau n'atteint donc aucun
autre document par elles.

Contrôle du fichier et enregistrement communs de l'application (``core.uploads``) : type reconnu
sur le contenu, image sans la position ni les informations du téléphone (D-554), nom aléatoire,
adresse protégée, sans cache. Ajout, ouverture et retrait au journal, avec la sorte et l'employé,
jamais le nom du fichier.
"""

import logging
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse
from django.utils import timezone

from apps.core.audit import record
from apps.core.models import AuditEntry
from apps.core.uploads import (
    PDF,
    UNKNOWN_TYPE,
    check_file,
    generated_name,
    private_file,
    save_upload,
)
from apps.interventions.access import check_office

from .employees import check_direction
from .models import DOCUMENT_MAX_SIZE, PAPER_KINDS, DocumentKind, Employee, EmployeeDocument

FOLDER = "staff-documents"
NO_HEALTH = "Pas de certificat médical ni de document de santé."
UNKNOWN_KIND = "Choisissez une sorte de document de la liste."
NOT_A_PDF = "Une fiche de salaire se dépose en PDF : choisissez un fichier PDF."
FUTURE_MONTH = "Ce mois n'a pas commencé : choisissez un mois de la liste."

logger = logging.getLogger(__name__)


def of(user):
    """Documents de cette personne, le plus récent d'abord, sans ses fiches de salaire. L'appelant
    a contrôlé les droits : page de la Direction, ou page de la personne elle-même."""
    return _all_of(user).exclude(kind=DocumentKind.SALAIRE)


def payslips_of(user):
    """Fiches de salaire de cette personne, le mois le plus récent d'abord. L'appelant a contrôlé
    les droits : page du bureau, ou page de la personne elle-même."""
    return (
        _all_of(user).filter(kind=DocumentKind.SALAIRE).order_by("-period", "-uploaded_at", "-pk")
    )


def _all_of(user):
    return EmployeeDocument.objects.filter(employee=user).select_related("uploaded_by")


def _journal(action: str, document: EmployeeDocument, actor) -> None:
    """Qui, quand, de quel employé, quelle sorte, quel mois (FR-030) ; jamais le nom du fichier."""
    month = f" period={document.period:%Y-%m}" if document.period else ""
    record(
        f"employee_document.{action}",
        actor=actor,
        object_type="employee_document",
        object_id=document.pk,
        new_value=f"employee={document.employee_id} kind={document.kind}{month}",
    )


def add(user, *, kind: str, uploaded, actor) -> EmployeeDocument:
    """Range un document de cette personne (Direction, FR-027) ; jamais une fiche de salaire."""
    check_direction(actor)
    if kind not in dict(PAPER_KINDS):
        raise ValidationError(UNKNOWN_KIND)
    return _store(user, kind=kind, uploaded=uploaded, actor=actor)


def add_payslip(user, *, month: date, uploaded, actor) -> EmployeeDocument:
    """Range la fiche de salaire d'un mois (Bureau et Direction, FR-043) : un PDF, d'un mois
    commencé. Un mois peut en avoir plusieurs (13e salaire) : la page le dit, sans bloquer."""
    check_office(actor)
    month = month.replace(day=1)
    if month > timezone.localdate():
        raise ValidationError(FUTURE_MONTH)
    return _store(user, kind=DocumentKind.SALAIRE, uploaded=uploaded, actor=actor, period=month)


def _checked(uploaded, *, pdf_only: bool):
    try:
        checked = check_file(uploaded, max_size=DOCUMENT_MAX_SIZE, strip_details=True)
    except ValidationError as error:
        if pdf_only and getattr(error, "code", None) == UNKNOWN_TYPE:
            raise ValidationError(NOT_A_PDF) from None
        raise
    if pdf_only and checked.content_type != PDF:
        raise ValidationError(NOT_A_PDF)
    return checked


def _store(user, *, kind: str, uploaded, actor, period: date | None = None) -> EmployeeDocument:
    """Tous les contrôles avant la moindre écriture ; le fichier est effacé si sa ligne ne
    s'enregistre pas. L'appelant a contrôlé le rôle."""
    checked = _checked(uploaded, pdf_only=kind == DocumentKind.SALAIRE)
    name = save_upload(generated_name(FOLDER, checked), uploaded)
    try:
        with transaction.atomic():
            # La fiche porte la date de départ dont dépend la conservation (FR-032).
            Employee.objects.get_or_create(user=user)
            document = EmployeeDocument.objects.create(
                employee=user,
                kind=kind,
                period=period,
                file=name,
                original_name=checked.original_name,
                content_type=checked.content_type,
                size=checked.size,
                sha256=checked.sha256,
                uploaded_by=actor,
            )
            _journal("add", document, actor)
    except Exception:
        default_storage.delete(name)
        raise
    return document


def opened(document: EmployeeDocument, *, actor) -> FileResponse:
    """Le fichier, sans cache (FR-029), et son ouverture au journal ; 404 s'il a disparu."""
    response = private_file(
        document.file, content_type=document.content_type, filename=document.original_name
    )
    _journal("open", document, actor)
    return response


def remove(user, document_id: int, *, actor) -> bool:
    """Retire un document (Direction, FR-031) ; une fiche de salaire n'y existe pas."""
    check_direction(actor)
    return _remove(of(user), document_id, actor=actor)


def remove_payslip(user, document_id: int, *, actor) -> bool:
    """Retire une fiche de salaire (Bureau et Direction) ; un autre document n'y existe pas."""
    check_office(actor)
    return _remove(payslips_of(user), document_id, actor=actor)


@transaction.atomic
def _remove(found, document_id: int, *, actor) -> bool:
    """Efface la ligne, puis le fichier une fois le retrait enregistré (FR-031) ; faux si le
    document n'existe plus (deux retraits en même temps : un seul passe)."""
    document = found.select_for_update(of=("self",)).filter(pk=document_id).first()
    if document is None:
        return False
    _journal("remove", document, actor)
    _delete([document])
    return True


def _delete(documents: list[EmployeeDocument]) -> None:
    names = [document.file.name for document in documents]
    EmployeeDocument.objects.filter(pk__in=[document.pk for document in documents]).delete()
    for name in names:
        transaction.on_commit(lambda name=name: erase(name), robust=True)


def erase(name: str) -> bool:
    """Efface un fichier retiré ; un échec est noté pour l'exploitation (le nom enregistré est
    aléatoire : il ne dit rien du document)."""
    try:
        default_storage.delete(name)
    except OSError:
        logger.warning("Document d'employé retiré, fichier non effacé : %s", name, exc_info=True)
        return False
    return True


def mark_departures(today: date) -> None:
    """Tient ``Employee.inactive_since`` à jour, chaque nuit : le lendemain de la désactivation
    notée au journal, au plus tard ce passage ; vide dès que le compte est de nouveau actif. Un
    compte fermé avant que cette date existe garde ainsi son vrai départ, et aucune heure de base
    ne lui est comptée depuis. La date de sortie d'un employé archivé passe avant (D-868)."""
    archived = Employee.objects.filter(user__is_active=False, user__last_day__isnull=False)
    for pk, known, last_day in list(archived.values_list("pk", "inactive_since", "user__last_day")):
        if known != last_day + timedelta(days=1):
            Employee.objects.filter(pk=pk).update(inactive_since=last_day + timedelta(days=1))
    gone = Employee.objects.filter(user__is_active=False, inactive_since__isnull=True)
    for pk, user_id in list(gone.values_list("pk", "user_id")):
        last = (
            AuditEntry.objects.filter(
                object_type="account",
                object_id=str(user_id),
                action__in=("account.deactivate", "account.reactivate"),
            )
            .order_by("-at", "-pk")
            .first()
        )
        since = today
        if last is not None and last.action == "account.deactivate":
            since = min(today, timezone.localdate(last.at) + timedelta(days=1))
        Employee.objects.filter(pk=pk).update(inactive_since=since)
    Employee.objects.filter(user__is_active=True, inactive_since__isnull=False).update(
        inactive_since=None
    )


def departed_before(limit: date):
    """Documents d'un compte désactivé avant ``limit`` et ajoutés avant elle (FR-032, D-423), ses
    fiches de salaire comprises (D-864) : ce que la conservation efface, et ce que sa page annonce
    avant (D-711)."""
    return EmployeeDocument.objects.filter(
        employee__is_active=False,
        employee__employee__inactive_since__lt=limit,
        uploaded_at__date__lt=limit,
    )


def purge_departed(limit: date) -> int:
    """Efface ces documents ; rend leur nombre. L'appelant tient la transaction et le journal."""
    documents = list(departed_before(limit).select_for_update(of=("self",)))
    _delete(documents)
    return len(documents)
