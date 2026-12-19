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
from decimal import ROUND_HALF_UP, Decimal

from django.template.defaultfilters import floatformat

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
