"""Relecture des factures dans bexio, de nuit et au bouton (research.md R9 ; D-382, D-388).

Une passe bornée commune : les brouillons ouverts et les factures passées « Facturée » depuis
moins de 60 jours, les plus anciennement lus d'abord ; une transaction courte par ligne ; une
ligne « en préparation » abandonnée est cherchée par sa référence (revue RV3). Une panne de
bexio arrête la passe sans rien changer à la ligne en cours (FR-054) ; une seule facture que bexio
ne sait pas rendre est laissée pour la fois suivante et la passe continue (D-887) ; un 429 pose la
pause commune et arrête la passe. Seul module qui appelle les passages « système » à « Facturée ».
"""

import time
from dataclasses import dataclass
from datetime import date, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.interventions import billing
from apps.interventions.models import Intervention, Status
from apps.worksites import services as worksite_services
from apps.worksites.models import Deposit, Worksite

from . import connection as bexio_connection
from .client import BexioError, Deadline, bexio_id, bexio_status, read_amount, read_id
from .drafts import CLAIM, EXTRAS, changes, intervention_plan, worksite_plan
from .models import (
    ConnectionState,
    DepositCheck,
    DepositOutcome,
    Draft,
    DraftProblem,
    DraftState,
    Problem,
)

INVOICED_STATUSES = frozenset({8, 9, 16, 31})
DRAFT_STATUS = 7
CANCELLED_STATUS = 19
RECENT = timedelta(days=60)
STALE_SYNC = timedelta(days=1)
# Erreurs qui peuvent ne tenir qu'à une facture ; à la cinquième de suite, c'est bexio (D-887).
OWN_ERRORS = frozenset({Problem.ERROR, Problem.UNREADABLE, Problem.REFUSED})
MAX_FAILED = 5


@dataclass(frozen=True)
class Limits:
    reads: int
    seconds: float


NIGHT = Limits(reads=300, seconds=600)  # revue RV5 : 300 lectures, 10 minutes
BUTTON = Limits(reads=30, seconds=15)  # « Relire bexio maintenant »


@dataclass
class Result:
    state: str = "ok"  # « off », « renew », « paused », « ok » ; « stopped » : panne en cours
    read: int = 0  # lectures faites dans bexio, acomptes et paiements compris
    drafts: int = 0  # brouillons et factures relus (R21-9)
    invoiced: int = 0
    problems: int = 0
    unread: int = 0  # factures que bexio n'a pas su rendre, relues à la prochaine passe
    stopped_by: str = ""
    message: str = ""  # message en français d'une passe arrêtée (pause, panne, à renouveler)

    def line(self) -> str:
        """Seule sortie lue par le serveur (contracts/routes.md, « Commande et serveur »)."""
        if self.state in ("off", "renew", "paused"):
            return f"RESULT bexio {self.state}"
        problems = self.problems + self.unread
        return f"RESULT bexio read={self.read} invoiced={self.invoiced} problems={problems}"


def candidates(connection, now):
    """Lignes à relire pour l'entreprise reliée, les plus anciennement lues d'abord."""
    abandoned = Q(state=DraftState.PENDING) & (
        Q(claimed_until__isnull=True) | Q(claimed_until__lt=now)
    )
    return (
        Draft.objects.filter(company_id=connection.company_id)
        .filter(
            Q(state=DraftState.DRAFT)
            | Q(state=DraftState.INVOICED, invoiced_at__gte=now - RECENT)
            | abandoned
        )
        .order_by(F("read_at").asc(nulls_first=True), "pk")
        .values_list("pk", flat=True)
    )


def deposit_candidates(now):
    """Acomptes à rapprocher (D-383) : avec une référence, présents, sur un chantier non annulé,
    pas facturé ou facturé depuis moins de 60 jours ; les plus anciennement lus d'abord."""
    return (
        Deposit.objects.filter(removed_at__isnull=True, worksite__cancelled_at__isnull=True)
        .exclude(reference="")
        .filter(Q(worksite__invoice_reference="") | Q(worksite__invoiced_at__gte=now - RECENT))
        .order_by(F("bexio_check__read_at").asc(nulls_first=True), "pk")
        .values_list("pk", flat=True)
    )


def run(limits: Limits, *, clock=time.monotonic) -> Result:
    """Une passe : rien sans activation ni compte relié, rien pendant la pause commune."""
    if not settings.BEXIO_ENABLED:
        return Result("off")
    connection = bexio_connection.load()
    if connection is None:
        return Result("off")
    if connection.state != ConnectionState.CONNECTED:
        return Result("renew")
    now = timezone.now()
    if connection.paused_until and connection.paused_until > now:
        pause = BexioError(Problem.RATE_LIMITED)
        pause.until = connection.paused_until
        return Result("paused", message=pause.message)
    start = clock()
    api = bexio_connection.Api(connection, Deadline(limits.seconds, clock=clock))
    result = Result()
    # Les brouillons d'abord (une lecture chacun), puis les acomptes (deux au plus : la facture,
    # puis ses paiements) dans ce qui reste du budget.
    jobs = [(_read, 1, pk) for pk in candidates(connection, now)[: limits.reads]]
    jobs += [(_check_deposit, 2, pk) for pk in deposit_candidates(now)[: limits.reads]]
    failed: list = []  # échecs de suite : (est un brouillon, identifiant, erreur)
    for job, cost, pk in jobs:
        if result.read + cost > limits.reads or clock() - start >= limits.seconds - 1:
            break
        try:
            job(api, pk, result)
        except BexioError as error:
            if error.kind == Problem.SLOW and clock() - start >= limits.seconds - 1:
                break  # le temps de la passe est écoulé : arrêt propre, la suite au prochain tour
            if error.kind in OWN_ERRORS:
                failed.append((job is _read, pk, error))
                if len(failed) < MAX_FAILED:
                    continue
                _put_last(failed)  # sinon les mêmes arrêteraient chaque passe
            result.message = error.message
            if error.kind == Problem.RATE_LIMITED:
                result.state = "paused"
            elif error.kind == Problem.RENEW:
                result.state = "renew"
            else:
                result.state, result.stopped_by = "stopped", error.kind
            return result
        if failed:
            # bexio répond : ces factures-là seules ne se lisent pas.
            result.unread += len(failed)
            _put_last(failed)
            failed = []
    if failed:
        if not result.read:
            _first, _pk, error = failed[0]
            result.state, result.stopped_by, result.message = "stopped", error.kind, error.message
            return result
        result.unread += len(failed)
        _put_last(failed)
    bexio_connection.mark_synced(connection)
    return result


def _put_last(failed) -> None:
    """Un essai compte comme une lecture pour l'ordre : la ligne passe après toutes les autres."""
    drafts = [pk for is_draft, pk, _error in failed if is_draft]
    Draft.objects.filter(pk__in=drafts).update(read_at=timezone.now())


def _read(api, pk, result: Result) -> None:
    draft = Draft.objects.filter(pk=pk).first()
    if draft is None:
        return
    if draft.state == DraftState.PENDING:
        _adopt(api, draft, result)
        return
    try:
        invoice = api.get(f"/2.0/kb_invoice/{int(draft.bexio_id)}", expect=dict)
    except BexioError as error:
        if error.kind != Problem.NOT_FOUND:
            raise
        invoice = None
    result.read += 1
    result.drafts += 1
    _settle(pk, invoice, result)


DEPOSIT_OUTCOMES = {
    9: DepositOutcome.PAID,
    16: DepositOutcome.PARTIAL,
    CANCELLED_STATUS: DepositOutcome.CANCELLED,
}  # tout autre état (7, 8, 31) : en attente de paiement


def _last_day(payments) -> date | None:
    days = []
    for payment in payments:
        try:
            days.append(date.fromisoformat(str(payment.get("date", ""))[:10]))
        except AttributeError, ValueError:
            continue
    return max(days, default=None)


def _payments_day(api, fields, result: Result) -> date | None:
    """Date du dernier paiement ; une facture supprimée entre les deux lectures est introuvable."""
    try:
        payments = api.get(f"/2.0/kb_invoice/{fields['bexio_id']}/payment", expect=list)
    except BexioError as error:
        if error.kind != Problem.NOT_FOUND:
            raise
        fields.update(outcome=DepositOutcome.NOT_FOUND, bexio_id=None, amount_read=None)
        payments = []
    result.read += 1
    return _last_day(payments)


def _check_deposit(api, pk, result: Result) -> None:
    """Un acompte rapproché de la facture de même numéro (D-383) : lecture seule."""
    deposit = Deposit.objects.filter(pk=pk).first()
    if deposit is None or not deposit.reference:
        return
    found = api.post(
        "/2.0/kb_invoice/search",
        [{"field": "document_nr", "value": deposit.reference, "criteria": "="}],
        expect=list,  # toute autre forme arrête la passe comme une panne : rien n'est noté
    )
    result.read += 1
    found = [
        row for row in found if read_id(row)
    ]  # lecture seule : une ligne illisible est écartée
    fields = {"company_id": api.connection.company_id, "outcome": DepositOutcome.NOT_FOUND}
    fields.update(bexio_id=None, amount_read=None, paid_on=None)
    if len(found) > 1:
        fields["outcome"] = DepositOutcome.SEVERAL
    elif found:
        invoice = found[0]
        outcome = DEPOSIT_OUTCOMES.get(bexio_status(invoice.get("kb_item_status_id")))
        fields["outcome"] = outcome or DepositOutcome.OPEN
        fields["bexio_id"] = read_id(invoice)
        fields["amount_read"] = read_amount(invoice.get("total"))
        if outcome in (DepositOutcome.PAID, DepositOutcome.PARTIAL):
            fields["paid_on"] = _payments_day(api, fields, result)
    fields["read_at"] = timezone.now()
    DepositCheck.objects.update_or_create(deposit_id=pk, defaults=fields)


def _adopt(api, draft: Draft, result: Result) -> None:
    """Ligne « en préparation » abandonnée (RV3) : une facture de sa référence est reprise."""
    now = timezone.now()
    taken = (
        Draft.objects.filter(pk=draft.pk, state=DraftState.PENDING)
        .filter(Q(claimed_until__isnull=True) | Q(claimed_until__lt=now))
        .update(claimed_until=now + CLAIM)
    )
    if not taken:
        return
    try:
        found = api.post(
            "/2.0/kb_invoice/search",
            [{"field": "api_reference", "value": draft.api_reference, "criteria": "="}],
            expect=list,
        )
    except BexioError:
        Draft.objects.filter(pk=draft.pk).update(claimed_until=None)
        raise
    result.read += 1
    result.drafts += 1
    found = [row for row in found if isinstance(row, dict) and row.get("id")]
    fields = {"claimed_until": None, "read_at": timezone.now()}
    if found:
        invoice = min(found, key=bexio_id)
        fields.update(
            state=DraftState.DRAFT,
            bexio_id=bexio_id(invoice),
            document_nr=str(invoice.get("document_nr") or "")[:50],
            bexio_status=bexio_status(invoice.get("kb_item_status_id")),
        )
        if len(found) > 1:
            fields["problem"] = DraftProblem.DUPLICATE
            result.problems += 1
    Draft.objects.filter(pk=draft.pk).update(**fields)


@transaction.atomic
def _settle(pk, invoice: dict | None, result: Result) -> None:
    """Ce que dit bexio, appliqué à une ligne verrouillée (D-382 ; data-model.md, « Problèmes »)."""
    draft = Draft.objects.select_for_update().select_related("prepared_by").get(pk=pk)
    if draft.state not in (DraftState.DRAFT, DraftState.INVOICED):
        return
    status = bexio_status(invoice.get("kb_item_status_id")) if invoice else None
    was, draft.bexio_status = draft.bexio_status, status
    draft.read_at = timezone.now()
    before = draft.problem
    if invoice is None or status == CANCELLED_STATUS:
        draft.problem = DraftProblem.DELETED if invoice is None else DraftProblem.CANCELLED
        if draft.state == DraftState.DRAFT:
            draft.state = DraftState.DELETED if invoice is None else DraftState.CANCELLED
    elif draft.state == DraftState.INVOICED:
        if status == DRAFT_STATUS:
            if was != DRAFT_STATUS:  # dit une fois : « C'est vu » reste vu (D-888)
                draft.problem = DraftProblem.REVERTED
        elif status in INVOICED_STATUSES and draft.problem in (
            DraftProblem.REVERTED,
            DraftProblem.CANCELLED,
        ):
            draft.problem = ""
    elif _closed(draft):
        draft.problem = DraftProblem.STATUS_DIFFERS
    else:
        if draft.problem == DraftProblem.STATUS_DIFFERS:
            draft.problem = ""  # l'objet est rouvert ; un écart qui dure est redit dessous
        if status in INVOICED_STATUSES:
            number = str(invoice.get("document_nr") or draft.document_nr)
            draft.document_nr = number[:50]
            _invoice_object(draft, number, result)
    draft.save(
        update_fields=["read_at", "bexio_status", "problem", "state", "document_nr", "invoiced_at"]
    )
    if draft.problem and draft.problem != before:
        result.problems += 1


def _invoice_object(draft: Draft, number: str, result: Result) -> None:
    """« Facturée » par les règles de la saisie à la main ; jamais une saisie écrasée. Ce qui a
    changé depuis le brouillon ne se perd pas avec lui : un point à vérifier (R21-3, D-840), pour
    un chantier aussi (D-889), sauf ses travaux : un travail noté après le brouillon reste à
    facturer (D-673)."""
    _pass_to_invoiced(draft, number, result)
    if draft.state != DraftState.INVOICED or draft.problem:
        return
    if draft.intervention_id:
        now = intervention_plan(Intervention.objects.get(pk=draft.intervention_id)).sent
        found = changes(draft, now)
    else:
        now = worksite_plan(Worksite.objects.get(pk=draft.worksite_id)).sent
        found = [name for name in changes(draft, now) if name != EXTRAS]
    if found:
        draft.problem = DraftProblem.MODIFIED


def _pass_to_invoiced(draft: Draft, number: str, result: Result) -> None:
    if draft.intervention_id:
        item = Intervention.objects.get(pk=draft.intervention_id)
        if item.status == Status.TERMINEE:
            try:
                outcome = billing.invoice_by_system(item, number)
            except ValidationError:
                draft.problem = DraftProblem.REFERENCE_DIFFERS
                return
            if outcome.changed:
                result.invoiced += 1
            draft.state, draft.invoiced_at = DraftState.INVOICED, timezone.now()
            if outcome.duplicates or _used_by_worksite(number, None):
                draft.problem = DraftProblem.REFERENCE_DUPLICATE
            return
        if item.status == Status.FACTUREE:
            draft.state, draft.invoiced_at = DraftState.INVOICED, timezone.now()
            if item.invoice_ref.casefold() != number.casefold():
                draft.problem = DraftProblem.REFERENCE_DIFFERS
            return
        draft.problem = DraftProblem.STATUS_DIFFERS
        return
    site = Worksite.objects.get(pk=draft.worksite_id)
    if site.invoice_reference:
        draft.state, draft.invoiced_at = DraftState.INVOICED, timezone.now()
        if site.invoice_reference.casefold() != number.casefold():
            draft.problem = DraftProblem.REFERENCE_DIFFERS
        return
    try:
        changed = worksite_services.invoice_by_system(
            site, number, prepared_by=draft.prepared_by, prepared_at=draft.prepared_at
        )
    except ValidationError:
        draft.problem = DraftProblem.STATUS_DIFFERS
        return
    if changed:
        result.invoiced += 1
    draft.state, draft.invoiced_at = DraftState.INVOICED, timezone.now()
    if (
        _used_by_worksite(number, site.pk)
        or Intervention.objects.filter(invoice_ref__iexact=number).exists()
    ):
        draft.problem = DraftProblem.REFERENCE_DUPLICATE


def _closed(draft: Draft) -> bool:
    """Intervention annulée ou « Non facturable », chantier annulé : rien ne change (D-382)."""
    if draft.intervention_id:
        status = Intervention.objects.filter(pk=draft.intervention_id).values_list(
            "status", flat=True
        )
        return status.first() in (Status.ANNULEE, Status.NON_FACTURABLE)
    return Worksite.objects.filter(pk=draft.worksite_id, cancelled_at__isnull=False).exists()


def _used_by_worksite(number: str, own_pk) -> bool:
    return Worksite.objects.filter(invoice_reference__iexact=number).exclude(pk=own_pk).exists()


def last_sync_is_old(connection) -> bool:
    """Avertissement « Dernière relecture il y a plus d'un jour » (R9), compte relié seulement.

    Sans relecture encore, le jour se compte depuis la connexion : rien juste après « Relier
    bexio », l'avertissement vient si la première nuit n'aboutit pas.
    """
    if connection is None or connection.state != ConnectionState.CONNECTED:
        return False
    last = connection.last_sync_at or connection.connected_at
    return timezone.now() - last > STALE_SYNC
