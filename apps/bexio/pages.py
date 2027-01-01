"""Éléments de bexio rendus dans les pages des apps du dessous (appelés par ``notes.py``).

Chaque fonction lit ce qu'il faut une seule fois par requête (mémoire sur la requête) et rend
du HTML échappé par son gabarit. Les gabarits sont rendus sans les processeurs de contexte
(une requête de moins par élément, revue N1) ; le jeton CSRF est passé à la main où il faut.
Elles ne sont appelées qu'avec l'activation, pour le bureau.
"""

from collections import defaultdict
from dataclasses import dataclass

from django.db.models import Q
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.utils.safestring import SafeString

from apps.interventions.models import MaterialLine, Status, duration_label
from apps.worksites.finance import chf
from apps.worksites.models import Deposit

from . import connection as bexio_connection
from . import contacts, drafts, sync
from .models import DepositOutcome, Draft, DraftProblem, DraftState


def _day(value) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


DEPOSIT_TEXTS = {
    DepositOutcome.PAID: lambda day: f"payée le {_day(day)}" if day else "payée",
    DepositOutcome.PARTIAL: lambda day: (
        f"payée en partie, dernier paiement le {_day(day)}" if day else "payée en partie"
    ),
    DepositOutcome.OPEN: lambda day: "en attente de paiement",
    DepositOutcome.CANCELLED: lambda day: "facture annulée",
    DepositOutcome.NOT_FOUND: lambda day: "aucune facture de ce numéro",
    DepositOutcome.SEVERAL: lambda day: "plusieurs factures de ce numéro",
}

NOTHING = SafeString("")


HEADER_PROBLEMS = (
    DraftProblem.STATUS_DIFFERS,
    DraftProblem.REFERENCE_DUPLICATE,
    DraftProblem.MODIFIED,
)
# Après « Facturée » seulement (D-888) : avant, la ligne d'« À facturer » les dit.
INVOICED_PROBLEMS = (
    DraftProblem.CANCELLED,
    DraftProblem.DELETED,
    DraftProblem.REVERTED,
    DraftProblem.REFERENCE_DIFFERS,
)


@dataclass
class Board:
    """Brouillons d'« À facturer » et problèmes de l'en-tête, lus une fois par page (N1)."""

    drafts: dict
    problems: list
    sites: dict
    material: dict | None = None


def _board(request) -> Board:
    board = getattr(request, "_bexio_board", None)
    if board is None:
        latest, problems, sites = {}, [], {}
        pending_site = Q(
            worksite__isnull=False,
            worksite__cancelled_at__isnull=True,
            worksite__invoice_reference="",
        )
        rows = (
            Draft.objects.filter(
                Q(intervention__status=Status.TERMINEE)
                | pending_site
                | Q(problem__in=HEADER_PROBLEMS)
                | Q(problem__in=INVOICED_PROBLEMS, state=DraftState.INVOICED)
            )
            .select_related("prepared_by", "intervention", "worksite")
            .annotate(**drafts.site_now())
            .order_by("attempt", "pk")
        )
        for draft in rows:
            if drafts.freed(draft):
                draft.state = drafts.GONE[draft.problem]  # de nouveau à facturer : sa ligne le dit
            elif draft.problem in HEADER_PROBLEMS or (
                draft.state == DraftState.INVOICED and draft.problem in INVOICED_PROBLEMS
            ):
                problems.append(draft)
            if draft.intervention_id and draft.intervention.status == Status.TERMINEE:
                latest[draft.intervention_id] = draft
            site = draft.worksite
            if site is not None and site.cancelled_at is None and not site.invoice_reference:
                sites[site.number] = draft
        board = request._bexio_board = Board(latest, problems, sites)
    return board


def _material(board: Board) -> dict:
    """Le matériel des lignes qui ont un brouillon, en une seule requête pour la page."""
    if board.material is None:
        board.material = defaultdict(list)
        ids = [pk for pk, draft in board.drafts.items() if draft.state == DraftState.DRAFT]
        if ids:
            lines = MaterialLine.objects.filter(
                intervention_id__in=ids, removed_at__isnull=True
            ).order_by("pk")
            for line in lines:
                board.material[line.intervention_id].append(line)
    return board.material


def _hours_gap(draft: Draft, now: dict) -> str:
    """« Facturée 1 h 23, durée à facturer 2 h » : l'écart des heures, en clair (R21-3)."""
    sent, today = (draft.sent or {}).get("minutes") or 0, now["minutes"]
    if sent == today:
        return ""
    said = [duration_label(minutes) if minutes else "sans heures" for minutes in (sent, today)]
    return f"Facturée {said[0]}, durée à facturer {said[1]}"


def _sheet_note(request, intervention, connection):
    """La fiche et « Facturer » connaissent bexio comme la liste (R21-1) : « Préparer », le
    brouillon et ce qui a changé ; une fois facturée, l'écart que le bureau n'a pas vu."""
    rows = Draft.objects.filter(intervention=intervention)
    draft = rows.select_related("prepared_by", "intervention").last()
    if draft is not None and drafts.freed(draft):
        draft.state = drafts.GONE[draft.problem]
    finished = intervention.status == Status.TERMINEE
    gap = draft is not None and draft.problem == DraftProblem.MODIFIED
    if not finished and not gap:
        return NOTHING
    changed, hours = [], ""
    if draft is not None and (gap or draft.state == DraftState.DRAFT):
        now = drafts.intervention_plan(intervention).sent
        changed, hours = drafts.changes(draft, now), _hours_gap(draft, now)
    context = {
        "intervention": intervention,
        "draft": draft,
        "gap": gap,
        "changed": changed,
        "hours": hours,
        "others": [name for name in changed if name != drafts.HOURS],
        "usable": bexio_connection.usable(connection),
        "csrf_token": get_token(request),
    }
    return render_to_string("bexio/_sheet_note.html", context)


def intervention_note(request, intervention, part="below"):
    """Note d'une ligne d'« À facturer » (FR-024, FR-025) : « Préparer » à côté de « Facturer »
    (« action »), le brouillon et ses signaux dessous (« below ») ; ou celle de la fiche."""
    connection = bexio_connection.current(request)
    if connection is None:
        return NOTHING
    if part == "sheet":
        return _sheet_note(request, intervention, connection)
    board = _board(request)
    draft = board.drafts.get(intervention.pk)
    # Un brouillon, ou ce qu'il est devenu dans bexio, a sa ligne ; « Préparer », jamais seul.
    told = draft is not None and draft.state != DraftState.PENDING
    if part == "below" and not told:
        return NOTHING
    changed = []
    if part == "below" and draft.state == DraftState.DRAFT:
        kept = getattr(intervention, "kept_hours", None)
        if kept is None:
            kept = [entry for entry in intervention.time_entries.all() if entry.removed_at is None]
        now = drafts.intervention_summary(
            intervention, kept, _material(board).get(intervention.pk, [])
        )
        changed = drafts.changes(draft, now)
    context = {
        "intervention": intervention,
        "draft": draft,
        "changed": changed,
        "usable": bexio_connection.usable(connection),
    }
    name = "_intervention_action" if part == "action" else "_intervention_note"
    note = render_to_string(f"bexio/{name}.html", context)
    return note if note.strip() else NOTHING


def invoice_header(request):
    """En-tête d'« À facturer » : connexion à renouveler, « À vérifier dans bexio »."""
    connection = bexio_connection.current(request)
    if connection is None:
        return NOTHING
    context = {
        "connection": connection,
        "usable": bexio_connection.usable(connection),
        "problems": _board(request).problems,
        "old": sync.last_sync_is_old(connection),
        "csrf_token": get_token(request),
    }
    return render_to_string("bexio/_invoice_header.html", context)


def worksite_note(request, number):
    """Note d'un chantier terminé d'« À facturer » (US5, FR-024, FR-025)."""
    connection = bexio_connection.current(request)
    if connection is None:
        return NOTHING
    draft = _board(request).sites.get(number)
    changed = []
    if draft is not None and draft.state == DraftState.DRAFT:
        now = drafts.worksite_summary(
            draft.worksite,
            drafts.extra_texts(draft.extras_now),
            drafts.deposit_texts(zip(draft.deposit_days, draft.deposit_refs, strict=True)),
        )
        changed = drafts.changes(draft, now)
    context = {
        "number": number,
        "draft": draft,
        "changed": changed,
        "usable": bexio_connection.usable(connection),
    }
    return render_to_string("bexio/_worksite_note.html", context)


def deposit_note(request, deposit_pk):
    """Note d'un acompte de la carte « Suivi financier » (US7, FR-042, D-383) : la dernière lecture
    gardée, sans appel à bexio ; une seule requête pour tous les acomptes du chantier."""
    connection = bexio_connection.current(request)
    if connection is None:
        return NOTHING
    known = getattr(request, "_bexio_deposits", None)
    if known is None or deposit_pk not in known:
        rows = Deposit.objects.filter(worksite__deposits__pk=deposit_pk).select_related(
            "bexio_check"
        )
        known = {row.pk: row for row in rows}
        request._bexio_deposits = known
    deposit = known.get(deposit_pk)
    check = getattr(deposit, "bexio_check", None)
    if check is None or check.company_id != connection.company_id:
        return NOTHING
    differs = check.amount_read is not None and check.amount_read != deposit.amount
    context = {
        "text": DEPOSIT_TEXTS[check.outcome](check.paid_on),
        "check": check,
        "amount_read": chf(check.amount_read) if differs else "",
    }
    return render_to_string("bexio/_deposit_note.html", context)


def quotes_block(request):
    """Bloc « Devis acceptés dans bexio » de « Nouveau chantier », chargé après la page (R10)."""
    if not bexio_connection.usable(bexio_connection.current(request)):
        return NOTHING
    return render_to_string("bexio/_quotes_block.html", {})


def requester_block(request, requester):
    """Encadré « Contact bexio » de la fiche d'un demandeur (US3, FR-010 à FR-014)."""
    connection = bexio_connection.current(request)
    link, other_company = contacts.current_link(requester, connection)
    context = {
        "requester": requester,
        "link": link,
        "other_company": other_company,
        "usable": bexio_connection.usable(connection),
        "csrf_token": get_token(request),
        "request": request,  # adresse de la page, pour « Annuler » (core/_cancel.html)
    }
    return render_to_string("bexio/_requester_block.html", context)
