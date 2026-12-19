"""Calculs du suivi financier (spec 020, research.md R4, D-338) : en ``Decimal``, arrondis au
plus proche, la moitié vers le haut. Valeurs fictives ; cas du critère SC-001 en tête."""

from decimal import Decimal

from apps.worksites import finance


def test_sc001_case():
    """Devis CHF 12 000,00, 96 h 30, CHF 65,00 de l'heure ; acomptes 3 000,00 et 2 500,00."""
    profit = finance.profitability(Decimal("12000.00"), 96 * 60 + 30, Decimal("65.00"))
    assert profit.labour == Decimal("6272.50")
    assert profit.amount == Decimal("5727.50")
    assert profit.share == Decimal("47.7")
    assert profit.missing == () and not profit.loss
    balance = finance.balance(Decimal("12000.00"), [Decimal("3000.00"), Decimal("2500.00")])
    assert balance.deposits == Decimal("5500.00")
    assert balance.remaining == Decimal("6500.00")
    assert balance.excess == Decimal("0.00")


def test_remaining_never_negative_and_excess_written_apart():
    balance = finance.balance(Decimal("1000.00"), [Decimal("800.00"), Decimal("450.50")])
    assert balance.remaining == Decimal("0.00")
    assert balance.excess == Decimal("250.50")


def test_remaining_without_quote_or_with_quote_at_zero():
    missing = finance.balance(None, [Decimal("100.00")])
    assert missing.remaining is None and missing.excess == Decimal("0.00")
    assert missing.deposits == Decimal("100.00")
    zero = finance.balance(Decimal("0.00"), [])
    assert zero.remaining == Decimal("0.00") and zero.deposits == Decimal("0.00")
    assert finance.balance(Decimal("0.00"), [Decimal("5.00")]).excess == Decimal("5.00")


def test_labour_rounded_to_the_cent_half_up():
    assert finance.labour(1, Decimal("0.30")) == Decimal("0.01")  # 0,005 : la moitié monte
    assert finance.labour(1, Decimal("0.29")) == Decimal("0.00")
    assert finance.labour(0, Decimal("65.00")) == Decimal("0.00")
    assert finance.labour(61, Decimal("999.99")) == Decimal("1016.66")


def test_share_to_the_tenth_half_up_and_none_for_a_quote_at_zero():
    profit = finance.profitability(Decimal("1000.00"), 60, Decimal("999.50"))
    assert profit.amount == Decimal("0.50")
    assert profit.share == Decimal("0.1")  # 0,05 % : la moitié monte
    zero = finance.profitability(Decimal("0.00"), 60, Decimal("65.00"))
    assert zero.amount == Decimal("-65.00") and zero.share is None and zero.loss


def test_loss():
    profit = finance.profitability(Decimal("1000.00"), 20 * 60, Decimal("65.00"))
    assert profit.labour == Decimal("1300.00")
    assert profit.amount == Decimal("-300.00")
    assert profit.share == Decimal("-30.0")
    assert profit.loss


def test_missing_values_compute_nothing():
    for quote, minutes, rate, missing in [
        (None, 60, Decimal("65.00"), (finance.MISSING_QUOTE,)),
        (Decimal("1000.00"), 60, None, (finance.MISSING_RATE,)),
        (Decimal("1000.00"), None, Decimal("65.00"), (finance.MISSING_HOURS,)),
        (None, None, None, (finance.MISSING_QUOTE, finance.MISSING_HOURS, finance.MISSING_RATE)),
    ]:
        profit = finance.profitability(quote, minutes, rate)
        assert profit.missing == missing
        assert profit.labour is None and profit.amount is None and profit.share is None
        assert not profit.loss


def test_budget_consumed_in_whole_percent_and_overrun():
    use = finance.budget_use(96 * 60 + 30, 80)
    assert use.percent == 121  # 120,625 %
    assert use.over_minutes == 16 * 60 + 30
    assert use.over
    under = finance.budget_use(30 * 60, 80)
    assert under.percent == 38 and under.over_minutes == 0 and not under.over  # 37,5 %
    assert finance.budget_use(80 * 60, 80).over_minutes == 0


def test_budget_percent_half_up():
    assert finance.budget_use(3, 10).percent == 1  # 0,5 % : la moitié monte
    assert finance.budget_use(2, 10).percent == 0


def test_budget_without_budget_or_without_hours():
    assert finance.budget_use(600, None) is None
    assert finance.budget_use(None, 80) is None


def test_amounts_written_like_the_quote():
    """« CHF » suivi de ``floatformat:"2g"`` (R4) : virgule décimale, milliers séparés par une
    espace insécable, comme le devis du lot F5."""
    assert finance.chf(Decimal("12000")) == "CHF 12\xa0000,00"
    assert finance.chf(Decimal("3000.5")) == "CHF 3\xa0000,50"
    assert finance.chf(Decimal("-300.00")) == "CHF -300,00"
