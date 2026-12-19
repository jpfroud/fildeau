"""Suivi financier d'un chantier (spec 020, D-332 à D-334, D-338, research.md R4).

Calculs purs, en ``Decimal`` et jamais en flottant, arrondis au plus proche, la moitié vers le
haut (``ROUND_HALF_UP``) :

- reste à facturer sur le devis = devis − acomptes, jamais négatif ; au-delà, l'excédent
  s'écrit à part ; sans devis, rien à calculer ;
- main-d'œuvre = minutes × coût horaire ÷ 60, au centime ; rentabilité = devis − main-d'œuvre ;
  part du devis au dixième (aucune pour un devis à 0) ; il manque une valeur : rien de calculé ;
- budget consommé en pour cent entier ; dépassement en minutes.

Les montants s'écrivent « CHF » suivi de ``floatformat:"2g"``, comme le devis du lot F5
(« CHF 12 000,00 »), à l'écran comme dans le journal (revue technique, R3).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property

from django.db.models import Count, Q
from django.template.defaultfilters import floatformat
from django.urls import reverse
from django.utils import timezone

from .models import Deposit, ExtraWork, ExtraWorkState, Photo

TO_CLASSIFY = ExtraWorkState.TO_CLASSIFY

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
TENTH = Decimal("0.1")
UNIT = Decimal("1")
# Ce qui manque pour la rentabilité (D-334), dans l'ordre où la carte l'écrit.
MISSING_QUOTE = "le montant du devis"
MISSING_HOURS = "les heures du chantier"
MISSING_RATE = "le coût horaire moyen"


def chf(amount: Decimal) -> str:
    """« CHF 12 000,00 » : même écriture que le devis à l'écran (``floatformat:"2g"``)."""
    return f"CHF {floatformat(amount, '2g')}"


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Balance:
    """Devis, total des acomptes, reste à facturer (``None`` sans devis) et excédent."""

    quote: Decimal | None
    deposits: Decimal
    remaining: Decimal | None
    excess: Decimal


def balance(quote: Decimal | None, amounts: Iterable[Decimal]) -> Balance:
    """Reste à facturer sur le devis : jamais négatif, l'excédent des acomptes à part."""
    total = _cents(sum(amounts, ZERO))
    if quote is None:
        return Balance(quote=None, deposits=total, remaining=None, excess=ZERO)
    rest = _cents(quote - total)
    return Balance(
        quote=quote,
        deposits=total,
        remaining=max(rest, ZERO),
        excess=max(-rest, ZERO),
    )


def labour(minutes: int, rate: Decimal) -> Decimal:
    """Coût de la main-d'œuvre : minutes × coût horaire ÷ 60, au centime (la moitié monte)."""
    return _cents(Decimal(minutes) * rate / 60)


@dataclass(frozen=True)
class Profit:
    """Rentabilité d'un chantier (D-334) ; ``missing`` : ce qui manque pour la calculer."""

    labour: Decimal | None = None
    amount: Decimal | None = None
    share: Decimal | None = None  # pour cent du devis, au dixième ; aucune pour un devis à 0
    missing: tuple[str, ...] = ()

    @property
    def loss(self) -> bool:
        return self.amount is not None and self.amount < 0


def profitability(quote: Decimal | None, minutes: int | None, rate: Decimal | None) -> Profit:
    """Devis moins heures × coût horaire ; une valeur manque : ce qui manque, sans chiffre."""
    missing = tuple(
        text
        for text, value in (
            (MISSING_QUOTE, quote),
            (MISSING_HOURS, minutes),
            (MISSING_RATE, rate),
        )
        if value is None
    )
    if missing:
        return Profit(missing=missing)
    cost = labour(minutes, rate)
    amount = _cents(quote - cost)
    share = None
    if quote != 0:
        share = (amount / quote * 100).quantize(TENTH, rounding=ROUND_HALF_UP)
    return Profit(labour=cost, amount=amount, share=share)


@dataclass(frozen=True)
class BudgetUse:
    """Budget d'heures comparé aux heures du chantier (D-333)."""

    hours: int
    minutes: int
    percent: int
    over_minutes: int

    @property
    def over(self) -> bool:
        return self.over_minutes > 0


def budget_use(minutes: int | None, hours: int | None) -> BudgetUse | None:
    """Part consommée en pour cent entier (la moitié monte) et dépassement ; rien sans budget
    ou sans les heures du chantier."""
    if hours is None or minutes is None:
        return None
    planned = hours * 60
    percent = int((Decimal(minutes) * 100 / planned).quantize(UNIT, rounding=ROUND_HALF_UP))
    return BudgetUse(
        hours=hours, minutes=minutes, percent=percent, over_minutes=max(0, minutes - planned)
    )


# Récapitulatif (US3, D-331) -----------------------------------------------------------------

RECAP_LATER = (
    "Le récapitulatif se fait à la fin du chantier : toutes ses étapes doivent être terminées."
)


def works_label(count: int) -> str:
    return "travail supplémentaire" if count == 1 else "travaux supplémentaires"


@dataclass(frozen=True)
class RecapPhoto:
    name: str
    url: str
    thumb_url: str


@dataclass(frozen=True)
class RecapWork:
    text: str
    author: str
    at: datetime
    step_label: str
    after_invoice: bool
    photos: tuple


@dataclass(frozen=True)
class DepositLine:
    """Un acompte écrit comme à l'écran : « CHF 3 000,00 du 05.12.2026, réf. … »."""

    pk: int
    amount: Decimal
    day: date
    reference: str
    remove_url: str = ""  # carte du bureau seulement

    @property
    def amount_text(self) -> str:
        return chf(self.amount)


def deposit_lines(worksite, *, removable: bool = False) -> list[DepositLine]:
    """Acomptes non retirés, par date puis par saisie (une requête)."""
    deposits = Deposit.objects.filter(worksite=worksite, removed_at__isnull=True).order_by(
        "date", "created_at", "pk"
    )
    return [
        DepositLine(
            pk=deposit.pk,
            amount=deposit.amount,
            day=deposit.date,
            reference=deposit.reference,
            remove_url=reverse("worksites:deposit_remove", args=[worksite.number, deposit.pk])
            if removable
            else "",
        )
        for deposit in deposits
    ]


@dataclass(frozen=True)
class Recap:
    """Contenu du récapitulatif (FR-008) : travaux groupés par état, du plus ancien au plus
    récent, avec leurs photos ; acomptes, total et reste à facturer. Jamais la rentabilité."""

    billable: tuple
    not_billable: tuple
    to_classify: tuple
    deposits: tuple
    balance: Balance

    @property
    def after_invoice(self) -> int:
        return sum(1 for work in self.to_classify if work.after_invoice)


def recap(worksite) -> Recap:
    """Récapitulatif d'un chantier, en trois requêtes quel que soit le nombre de travaux et
    d'acomptes (travaux, leurs photos, acomptes)."""
    number = worksite.number
    works = list(
        ExtraWork.objects.filter(worksite=worksite, removed_at__isnull=True)
        .select_related("author", "step")
        .order_by("created_at", "pk")
    )
    photos: dict[int, list] = {}
    for photo in Photo.objects.filter(
        worksite=worksite, removed_at__isnull=True, extra_work__in=[work.pk for work in works]
    ).order_by("uploaded_at", "pk"):
        photos.setdefault(photo.extra_work_id, []).append(
            RecapPhoto(
                name=photo.original_name,
                url=reverse("worksites:photo", args=[number, photo.pk]),
                thumb_url=reverse("worksites:photo_thumb", args=[number, photo.pk]),
            )
        )
    grouped: dict[str, list] = {state: [] for state in ExtraWorkState.values}
    for work in works:
        grouped[work.state].append(
            RecapWork(
                text=work.text,
                author=work.author.display_name,
                at=timezone.localtime(work.created_at),
                step_label=work.step.label if work.step else "",
                after_invoice=work.after_invoice,
                photos=tuple(photos.get(work.pk, ())),
            )
        )
    deposits = deposit_lines(worksite)
    return Recap(
        billable=tuple(grouped[ExtraWorkState.BILLABLE]),
        not_billable=tuple(grouped[ExtraWorkState.NOT_BILLABLE]),
        to_classify=tuple(grouped[ExtraWorkState.TO_CLASSIFY]),
        deposits=tuple(deposits),
        balance=balance(worksite.quote_amount, (line.amount for line in deposits)),
    )


# « À facturer » (US3, D-331 ; revue technique, constats 2.3 et 4.1) ---------------------------


@dataclass(frozen=True)
class InvoiceLine:
    """Un chantier terminé de « À facturer » : sa carte, ses nombres de travaux, son lien."""

    card: object
    billable: int
    to_classify: int
    recap_url: str

    @property
    def extras_text(self) -> str:
        """« 1 travail supplémentaire à facturer · 2 à classer » ; vide sans travail."""
        parts = []
        if self.billable:
            parts.append(f"{self.billable} {works_label(self.billable)} à facturer")
        if self.to_classify:
            named = "" if parts else f" {works_label(self.to_classify)}"
            parts.append(f"{self.to_classify}{named} à classer")
        return " · ".join(parts)


@dataclass(frozen=True)
class AfterInvoice:
    """Un chantier facturé qui a des travaux notés après la facture encore « À classer »."""

    number: str
    name: str
    count: int

    @property
    def url(self) -> str:
        return reverse("worksites:detail", args=[self.number])

    @property
    def text(self) -> str:
        noted = "noté" if self.count == 1 else "notés"
        return f"{self.count} {works_label(self.count)} {noted} après la facture, à classer"


class InvoiceLines:
    """Lignes de « À facturer », lues au rendu de la boîte seulement (constat 4.1) : le
    tableau de bord reçoit la boîte sans l'afficher et ne fait donc aucune requête pour elle.
    Une seule requête groupée : les nombres de travaux des chantiers terminés et les chantiers
    facturés qui ont un travail noté après la facture encore « À classer »."""

    def __init__(self, finished):
        self._finished = list(finished)  # (pk, carte) des chantiers terminés

    @cached_property
    def _counts(self) -> list[dict]:
        ids = [pk for pk, _card in self._finished]
        pending = Q(worksite_id__in=ids, state__in=[ExtraWorkState.BILLABLE, TO_CLASSIFY])
        late = Q(worksite__cancelled_at__isnull=True, after_invoice=True, state=TO_CLASSIFY) & ~Q(
            worksite__invoice_reference=""
        )
        return list(
            ExtraWork.objects.filter(removed_at__isnull=True)
            .filter(pending | late)
            .values(
                "worksite_id",
                "worksite__number",
                "worksite__name",
                "worksite__invoice_reference",
                "state",
            )
            .annotate(count=Count("pk"))
            .order_by("worksite__number", "state")
        )

    @cached_property
    def rows(self) -> list[InvoiceLine]:
        found: dict[int, dict[str, int]] = {}
        for item in self._counts:
            if not item["worksite__invoice_reference"]:
                found.setdefault(item["worksite_id"], {})[item["state"]] = item["count"]
        return [
            InvoiceLine(
                card=card,
                billable=found.get(pk, {}).get(ExtraWorkState.BILLABLE, 0),
                to_classify=found.get(pk, {}).get(TO_CLASSIFY, 0),
                recap_url=reverse("worksites:recap", args=[card.number]),
            )
            for pk, card in self._finished
        ]

    @cached_property
    def after_invoice(self) -> list[AfterInvoice]:
        return [
            AfterInvoice(item["worksite__number"], item["worksite__name"], item["count"])
            for item in self._counts
            if item["worksite__invoice_reference"]
        ]
