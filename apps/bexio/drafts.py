"""Brouillons de factures dans bexio (research.md R7, R8 ; D-381, D-384, D-387).

Seul module qui connaît le résumé envoyé (``Draft.sent``) : minutes facturables, nombre et
empreinte du matériel, des travaux et des acomptes, destinataire ; jamais un prix ni un montant.

Sans doublon : une seule ligne ouverte par objet (contrainte de la base) ; le geste la réserve
60 secondes par une mise à jour conditionnelle, sans verrou pendant les appels ; avant toute
création, la référence Fildeau (``api_reference``) est cherchée dans bexio : une réponse perdue
est reprise au geste suivant, jamais recréée.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.contrib.postgres.expressions import ArraySubquery
from django.db import IntegrityError, transaction
from django.db.models import Max, OuterRef, Q
from django.utils import timezone
from django.utils.formats import date_format

from apps.core.audit import record
from apps.interventions.counted import billable
from apps.interventions.models import Status
from apps.worksites import states
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState, Worksite

from .client import BexioError, bexio_id, bexio_status, creating
from .connection import Api
from .models import OPEN_DRAFT_STATES, ContactLink, Draft, DraftProblem, DraftState, Problem

CLAIM = timedelta(seconds=60)
TEXT_MAX = 1000  # H-11
LINES_MAX = 150  # R8
EXTRAS = "travaux supplémentaires"
HOURS = "heures facturables"  # ce qui a changé depuis la préparation (« changes »)


class DraftRefused(Exception):
    """Le brouillon ne peut pas être préparé ; ``message`` dit pourquoi et quoi faire."""

    def __init__(self, message: str, *, contact_missing=None):
        super().__init__(message)
        self.message = message
        self.contact_missing = contact_missing  # demandeur à relier, le cas échéant


@dataclass
class Plan:
    """Ce qui partira dans bexio, calculé à partir de Fildeau."""

    kind: str  # "i" (intervention) ou "c" (chantier)
    obj: object
    title: str
    recipient: object
    recall: str
    minutes: int = 0
    texts: list[str] = field(default_factory=list)
    sent: dict = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.minutes and not self.texts


def _cut(text: str) -> str:
    return text if len(text) <= TEXT_MAX else text[: TEXT_MAX - 1] + "…"


def _digest(lines) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]


def quantity_text(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text.replace(".", ",") if "." in text else text


def _days(days) -> str:
    days = sorted(set(days))
    if not days:
        return ""
    first, last = days[0], days[-1]
    if first == last:
        return date_format(first, "d.m.Y")
    return f"du {date_format(first, 'd.m.Y')} au {date_format(last, 'd.m.Y')}"


def material_texts(lines) -> list[str]:
    """Une ligne de texte par ligne de matériel encore présente (« 2 pce Joint 1/2\" »)."""
    return [f"{quantity_text(line.quantity)} {line.unit} {line.label}" for line in lines]


def intervention_summary(intervention, kept, lines) -> dict:
    """Résumé gardé à la préparation et recalculé ensuite (D-381) : jamais un prix."""
    material = material_texts(lines)
    return {
        "minutes": billable(kept, intervention.counted_minutes).billable,
        "material": len(material),
        "material_digest": _digest(material),
        "recipient": intervention.bill_to.pk,
    }


def intervention_plan(intervention) -> Plan:
    """Contenu du brouillon d'une intervention (R8) : rappel, heures, matériel en texte."""
    kept = [entry for entry in intervention.time_entries.all() if entry.removed_at is None]
    lines = list(intervention.material_lines.filter(removed_at__isnull=True).order_by("pk"))
    minutes = billable(kept, intervention.counted_minutes).billable
    material = material_texts(lines)
    place = intervention.location
    address = f"{place.building}" if place else ""
    dates = _days(entry.day for entry in kept)
    recall = " · ".join(
        part for part in (f"Intervention {intervention.number}", address, dates) if part
    )
    recipient = intervention.bill_to
    plan = Plan(
        kind="i",
        obj=intervention,
        title=f"Intervention {intervention.number}",
        recipient=recipient,
        recall=recall,
        minutes=minutes,
        texts=material,
    )
    plan.sent = intervention_summary(intervention, kept, lines)
    return plan


# Chantiers (US5, R8 ; FR-022) ---------------------------------------------------------------


def extras_query(worksite):
    """Travaux supplémentaires classés « À facturer » et présents, dans l'ordre de la fiche ;
    ``worksite`` peut être un ``OuterRef`` (« À facturer », une seule requête)."""
    return ExtraWork.objects.filter(
        worksite=worksite, state=ExtraWorkState.BILLABLE, removed_at__isnull=True
    ).order_by("created_at", "pk")


def deposits_query(worksite):
    return Deposit.objects.filter(worksite=worksite, removed_at__isnull=True).order_by("date", "pk")


def extra_texts(texts) -> list[str]:
    return [f"Travail supplémentaire : {text}" for text in texts]


def deposit_texts(rows) -> list[str]:
    """« Acompte du 05.12.2026, réf. AC-1 » : la date et la référence, jamais le montant."""
    found = []
    for day, reference in rows:
        line = f"Acompte du {date_format(day, 'd.m.Y')}"
        found.append(f"{line}, réf. {reference}" if reference else line)
    return found


def worksite_summary(worksite, extras: list[str], deposits: list[str]) -> dict:
    """Résumé gardé à la préparation d'un chantier (D-381) : nombres et empreintes."""
    return {
        "extras": len(extras),
        "extras_digest": _digest(extras),
        "deposits": len(deposits),
        "deposits_digest": _digest(deposits),
        "recipient": worksite.requester_id,
    }


def site_now() -> dict:
    """Travaux et acomptes du moment, lus avec les brouillons d'« À facturer » (revue N1)."""
    site = OuterRef("worksite_id")
    deposits = deposits_query(site)
    return {
        "extras_now": ArraySubquery(extras_query(site).values("text")),
        "deposit_days": ArraySubquery(deposits.values("date")),
        "deposit_refs": ArraySubquery(deposits.values("reference")),
    }


def worksite_plan(worksite) -> Plan:
    """Contenu du brouillon d'un chantier (R8) : rappel, travaux à facturer, acomptes."""
    extras = extra_texts(extras_query(worksite).values_list("text", flat=True))
    deposits = deposit_texts(deposits_query(worksite).values_list("date", "reference"))
    quote = f"devis {worksite.quote_reference}" if worksite.quote_reference else ""
    recall = " · ".join(
        part for part in (f"Chantier {worksite.number}", worksite.name, quote) if part
    )
    plan = Plan(
        kind="c",
        obj=worksite,
        title=f"Chantier {worksite.number}",
        recipient=worksite.requester,
        recall=recall,
        texts=extras + deposits,
    )
    plan.sent = worksite_summary(worksite, extras, deposits)
    return plan


def worksite_open(worksite) -> bool:
    """Chantier terminé, ni annulé ni facturé : les règles de la saisie à la main (lot F7)."""
    today = timezone.localdate()
    row = Worksite.objects.with_progress(today).get(pk=worksite.pk)
    return states.summary(row, today).state == states.FINISHED


def open_to_invoice(plan: Plan) -> bool:
    if plan.kind == "i":
        return plan.obj.status == Status.TERMINEE
    return worksite_open(plan.obj)


def positions(plan: Plan, article: dict | None) -> list[dict]:
    """Lignes du brouillon : texte de rappel, heures sur l'article, puis les lignes de texte."""
    lines = [{"type": "KbPositionText", "text": _cut(plan.recall), "show_pos_nr": False}]
    if plan.minutes:
        lines.append(
            {
                "type": "KbPositionArticle",
                "article_id": bexio_id(article),
                "amount": f"{Decimal(plan.minutes) / 60:.2f}",
                "unit_id": article.get("unit_id"),
                "unit_price": article.get("sale_price"),
                "tax_id": article.get("tax_id"),
            }
        )
    room = LINES_MAX - len(lines)
    where = "le rapport" if plan.kind == "i" else "le récapitulatif"
    texts = list(plan.texts)
    if len(texts) > room:
        rest = len(texts) - (room - 1)
        texts = texts[: room - 1] + [
            f"… et {rest} autres lignes : voir {where} dans Fildeau ({plan.title})."
        ]
    lines.extend(
        {"type": "KbPositionText", "text": _cut(text), "show_pos_nr": False} for text in texts
    )
    return lines


def changes(draft: Draft, now: dict) -> list[str]:
    """Ce qui a changé dans Fildeau depuis la préparation (D-381) : signalé, jamais réécrit."""
    sent = draft.sent or {}
    found = []
    if sent.get("minutes") != now.get("minutes"):
        found.append(HOURS)
    if sent.get("material_digest") != now.get("material_digest"):
        found.append("matériel")
    if sent.get("extras_digest") != now.get("extras_digest"):
        found.append(EXTRAS)
    if sent.get("deposits_digest") != now.get("deposits_digest"):
        found.append("acomptes")
    if sent.get("recipient") != now.get("recipient"):
        found.append("destinataire de la facture")
    return found


def open_draft(obj, kind: str) -> Draft | None:
    lookup = {"intervention": obj} if kind == "i" else {"worksite": obj}
    found = (
        Draft.objects.filter(state__in=OPEN_DRAFT_STATES, **lookup)
        .select_related("prepared_by", "intervention", "worksite")
        .first()
    )
    return None if found is not None and freed(found) else found


# La facture n'existe plus dans bexio : l'état que prend alors sa ligne.
GONE = {
    DraftProblem.CANCELLED: DraftState.CANCELLED,
    DraftProblem.DELETED: DraftState.DELETED,
}


def freed(draft: Draft) -> bool:
    """Facture annulée ou supprimée après « Facturée », et son objet est de nouveau à facturer : la
    ligne ne retient plus la place, une autre facture se prépare (D-888)."""
    if draft.state != DraftState.INVOICED or draft.problem not in GONE:
        return False
    if draft.intervention_id:
        return draft.intervention.status == Status.TERMINEE
    return not draft.worksite.invoice_reference and draft.worksite.cancelled_at is None


@transaction.atomic
def mark_seen(obj, kind: str, *, actor) -> bool:
    """Le bureau a vu ce que la relecture signale d'une facture passée « Facturée » (D-840, D-888) ;
    vrai si c'était encore à voir. Une facture qui n'existe plus n'est plus relue."""
    lookup = {"intervention": obj} if kind == "i" else {"worksite": obj}
    rows = Draft.objects.select_for_update().filter(state=DraftState.INVOICED, **lookup)
    seen = False
    for draft in rows.exclude(problem=""):
        if draft.problem in GONE:
            draft.state = GONE[draft.problem]
        else:
            draft.problem = ""
        draft.save(update_fields=["state", "problem"])
        seen = True
    if seen:
        record(
            "bexio.seen",
            actor=actor,
            object_type="intervention" if kind == "i" else "worksite",
            object_id=obj.pk,
        )
    return seen


def contact_for(plan: Plan, connection) -> ContactLink:
    link = ContactLink.objects.filter(
        requester=plan.recipient, company_id=connection.company_id
    ).first()
    if link is None:
        raise DraftRefused(
            f"« {plan.recipient.name} », destinataire de la facture, n'est relié à aucun contact "
            "bexio : reliez-le ou créez-le, puis préparez la facture.",
            contact_missing=plan.recipient,
        )
    return link


def _claim(plan: Plan, connection, actor) -> Draft:
    """La ligne « en préparation » réservée à ce geste (60 s), ou un refus clair."""
    now = timezone.now()
    lookup = {"intervention": plan.obj} if plan.kind == "i" else {"worksite": plan.obj}
    existing = Draft.objects.filter(state__in=OPEN_DRAFT_STATES, **lookup).first()
    if existing is not None and existing.company_id != connection.company_id:
        # Préparé dans une autre entreprise bexio : jamais repris ici, sinon la ligne garderait
        # la première entreprise et la relecture ne la lirait plus (revue GStack du lot F13).
        raise DraftRefused(OTHER_COMPANY)
    if existing is not None and freed(existing):
        Draft.objects.filter(pk=existing.pk).update(state=GONE[existing.problem])
        existing = None
    if existing is None:
        attempt = (Draft.objects.filter(**lookup).aggregate(top=Max("attempt"))["top"] or 0) + 1
        try:
            with transaction.atomic():
                return Draft.objects.create(
                    **lookup,
                    attempt=attempt,
                    api_reference=f"fildeau-{plan.kind}{plan.obj.pk}-{attempt}",
                    company_id=connection.company_id,
                    state=DraftState.PENDING,
                    claimed_until=now + CLAIM,
                    prepared_by=actor,
                    prepared_at=now,
                    sent=plan.sent,
                )
        except IntegrityError:
            raise DraftRefused(BUSY) from None
    if existing.state != DraftState.PENDING:
        raise DraftRefused(f"Déjà préparée dans bexio : brouillon n° {existing.document_nr}.")
    taken = (
        Draft.objects.filter(pk=existing.pk, state=DraftState.PENDING)
        .filter(Q(claimed_until__isnull=True) | Q(claimed_until__lt=now))
        .update(claimed_until=now + CLAIM, prepared_by=actor, prepared_at=now)
    )
    if not taken:
        raise DraftRefused(BUSY)
    existing.refresh_from_db()
    return existing


BUSY = "La préparation de cette facture est déjà en cours. Attendez une minute, puis rechargez."
OTHER_COMPANY = (
    "Cette facture a été préparée dans une autre entreprise bexio que celle reliée aujourd'hui : "
    "rien n'a été créé. Saisissez la référence de la facture à la main."
)


def prepare(plan: Plan, *, connection, actor) -> Draft:
    """Prépare le brouillon sans doublon (R7) ; rend la ligne « brouillon »."""
    if not open_to_invoice(plan):
        raise DraftRefused(
            "Seule une intervention « Terminée » se facture."
            if plan.kind == "i"
            else "Seul un chantier terminé, ni annulé ni facturé, se prépare dans bexio."
        )
    link = contact_for(plan, connection)
    if plan.minutes and not connection.labour_article_id:
        raise DraftRefused(
            "Aucun article de main-d'œuvre n'est choisi : la Direction le choisit dans "
            "Paramètres, onglet « bexio »."
        )
    draft = _claim(plan, connection, actor)
    api = Api(connection)
    try:
        found = api.post(
            "/2.0/kb_invoice/search",
            [{"field": "api_reference", "value": draft.api_reference, "criteria": "="}],
            expect=list,
        )
        found = [row for row in found if isinstance(row, dict) and row.get("id")]
        if found:
            invoice = min(found, key=bexio_id)
            problem = DraftProblem.DUPLICATE if len(found) > 1 else ""
        else:
            article = None
            if plan.minutes:
                try:
                    article = api.get(
                        f"/2.0/article/{int(connection.labour_article_id)}", expect=dict
                    )
                except BexioError as error:
                    if error.kind == Problem.NOT_FOUND:
                        raise DraftRefused(
                            "L'article de main-d'œuvre n'existe plus dans bexio : la Direction "
                            "en choisit un autre dans Paramètres, onglet « bexio »."
                        ) from None
                    raise
            # Le résumé suit ce qui part vraiment : une facture retrouvée garde le sien, et ce qui a
            # changé depuis se signale (D-887).
            lines = positions(plan, article)
            Draft.objects.filter(pk=draft.pk).update(sent=plan.sent)
            with creating():
                invoice = api.post(
                    "/2.0/kb_invoice",
                    {
                        "contact_id": link.contact_id,
                        "user_id": connection.bexio_user_id,
                        "title": plan.title,
                        "api_reference": draft.api_reference,
                        "positions": lines,
                    },
                    expect=dict,
                )
                bexio_id(invoice)
            problem = ""
        invoice_id = bexio_id(invoice)
    except BexioError, DraftRefused:
        Draft.objects.filter(pk=draft.pk).update(claimed_until=None)
        raise
    Draft.objects.filter(pk=draft.pk).update(
        state=DraftState.DRAFT,
        claimed_until=None,
        bexio_id=invoice_id,
        document_nr=str(invoice.get("document_nr") or "")[:50],
        contact_id=link.contact_id,
        bexio_status=bexio_status(invoice.get("kb_item_status_id")),
        read_at=timezone.now(),
        problem=problem,
    )
    draft.refresh_from_db()
    record(
        "bexio.draft",
        actor=actor,
        object_type="intervention" if plan.kind == "i" else "worksite",
        object_id=plan.obj.pk,
        new_value=draft.document_nr,
    )
    return draft
