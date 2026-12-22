"""Carte « Suivi financier » du panneau du bureau (spec 020 ; US4, US5, US6 ; FR-014, FR-016,
FR-018 ; tâches T022, T026, T028). Écriture exacte des montants (« CHF 12'000.00 »), chaque cas
du reste, du budget et de la rentabilité, nombre de requêtes de la fiche. Données fictives."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.worksites import extras, finance, services
from apps.worksites import hours as site_hours
from apps.worksites.models import Deposit, ExtraWorkState, Worksite
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

BILLABLE, NOT_BILLABLE = ExtraWorkState.BILLABLE, ExtraWorkState.NOT_BILLABLE
# SC-001 : devis CHF 12'000.00, 96 h 30, CHF 65.00 de l'heure.
SC_MINUTES = 96 * 60 + 30


class FixedHours:
    """Fournisseur des heures du lot F6 pour les tests : un total fixe, ou rien."""

    def __init__(self, minutes):
        self.minutes = minutes

    def of(self, worksite, now):
        total = finance.hours_label(self.minutes) if self.minutes is not None else "—"
        return site_hours.WorksiteHours(total=total, minutes=self.minutes)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name="Villa du Suivi", quote_amount=Decimal("12000"))


def _detail(site) -> str:
    return reverse("worksites:detail", args=[site.number])


def _card(client, site) -> str:
    page = client.get(_detail(site)).content.decode()
    assert page.count('id="suivi-financier"') == 1
    start = page.index('id="suivi-financier"')
    return page[start : page.index('class="ws-office-actions"', start)]


def _deposit(site, actor, amount, *, days=0, reference=""):
    return finance.add_deposit(
        site,
        actor=actor,
        amount=Decimal(amount),
        day=make.today() - timedelta(days=days),
        reference=reference,
    )


def _work(site, actor, text, state=None):
    work = extras.add(site, actor=actor, text=text)
    if state:
        extras.classify(work, state, actor=actor)
    return work


# Devis, acomptes et reste (US4, T022) ------------------------------------------------------------


def test_the_card_writes_the_quote_the_deposits_and_the_rest(office, site, bureau):
    early = _deposit(site, bureau, "3000", days=14, reference="AC-1")
    _deposit(site, bureau, "2500")
    card = _card(office, site)
    assert "<dt>Devis</dt><dd>CHF 12&#x27;000.00</dd>" in card
    assert "Acomptes (2)" in card
    assert "CHF 3&#x27;000.00" in card and "réf. AC-1" in card and "CHF 2&#x27;500.00" in card
    assert card.index("CHF 3&#x27;000.00") < card.index("CHF 2&#x27;500.00")  # par date
    assert "<dt>Total des acomptes</dt><dd>CHF 5&#x27;500.00</dd>" in card
    assert "<dt>Reste à facturer sur le devis</dt><dd>CHF 6&#x27;500.00</dd>" in card
    assert f'href="{reverse("worksites:deposit_add", args=[site.number])}"' in card
    assert f'action="{reverse("worksites:deposit_remove", args=[site.number, early.pk])}"' in card
    assert card.count("Retirer<span") == 2
    assert "fin-excess" not in card


def test_deposits_beyond_the_quote_are_written_in_words(office, bureau):
    site = make.worksite(bureau, name="Villa Dépassée", quote_amount=Decimal("1000"))
    _deposit(site, bureau, "1500")
    card = _card(office, site)
    assert "<dt>Reste à facturer sur le devis</dt><dd>CHF 0.00</dd>" in card
    assert "Acomptes au-delà du devis de CHF 500.00" in card
    assert 'class="fin-excess"' in card and 'class="i-alert"' in card  # pas la couleur seule


def test_without_a_quote_the_card_says_what_is_missing(office, bureau):
    site = make.worksite(bureau, name="Villa Sans Devis", quote_amount=None)
    _deposit(site, bureau, "100")
    card = _card(office, site)
    assert "Montant du devis non saisi" in card
    assert "Saisissez le montant du devis pour le calculer." in card
    assert "<dt>Total des acomptes</dt><dd>CHF 100.00</dd>" in card


def test_a_site_without_deposits_says_so(office, site):
    card = _card(office, site)
    assert "Acomptes (0)" in card and "Aucun acompte." in card
    assert "<dt>Reste à facturer sur le devis</dt><dd>CHF 12&#x27;000.00</dd>" in card


def test_the_card_counts_works_by_state_and_the_late_ones(office, site, bureau, technicien):
    _work(site, bureau, "Vanne fictive", BILLABLE)
    _work(site, bureau, "Raccord fictif", BILLABLE)
    _work(site, bureau, "Nettoyage fictif", NOT_BILLABLE)
    gone = _work(site, bureau, "Retiré fictif", BILLABLE)
    extras.remove(gone, actor=bureau)
    make.finish(make.step(site, bureau), bureau)
    services.set_invoice(site, "FA-ESSAI-22", actor=bureau)
    _work(site, technicien, "Fuite fictive après la facture")
    card = _card(office, site)
    counts = card[card.index('class="fin-counts"') :]
    for label, count in (("À classer", 1), ("À facturer", 2), ("Non facturable", 1)):
        assert f'{label}</span> <span class="fin-count">{count}</span>' in counts, label
    assert "Dont 1 noté après la facture." in card
    assert "En plus du devis : 2 travaux supplémentaires à facturer, sans prix" in card
    assert "Vanne fictive" not in card  # ni texte ni prix : des nombres


def test_the_recap_link_comes_with_the_end_and_an_invoiced_site_freezes(office, site, bureau):
    deposit = _deposit(site, bureau, "100")
    step = make.step(site, bureau)
    recap = reverse("worksites:recap", args=[site.number])
    assert recap not in _card(office, site)
    make.finish(step, bureau)
    assert f'href="{recap}"' in _card(office, site)
    services.set_invoice(site, "FA-ESSAI-23", actor=bureau)
    card = _card(office, site)
    assert f'href="{recap}"' in card
    assert finance.CARD_FROZEN["invoiced"] in card
    assert "Ajouter un acompte" not in card and "Retirer<span" not in card
    assert reverse("worksites:deposit_remove", args=[site.number, deposit.pk]) not in card


def test_a_cancelled_site_keeps_its_card_frozen(office, site, bureau):
    _deposit(site, bureau, "100")
    services.cancel(site, actor=bureau)
    card = _card(office, site)
    assert finance.CARD_FROZEN["cancelled"] in card
    assert "Ajouter un acompte" not in card and "CHF 100.00" in card


# Budget d'heures (US5, T026) ---------------------------------------------------------------------


def _budgeted(site, hours):
    Worksite.objects.filter(pk=site.pk).update(hours_budget=hours)


def test_the_budget_line_compares_the_hours_and_writes_the_overrun(office, site):
    _budgeted(site, 80)
    with site_hours.use(FixedHours(SC_MINUTES)):
        card = _card(office, site)
    assert "<strong>96 h 30 sur 80 h</strong>" in card
    assert "121&nbsp;%" in card
    assert '<progress class="fin-budget-bar" max="100" value="121"' in card
    assert '<p class="fin-over i-alert">Dépassé de 16 h 30</p>' in card
    assert "fin-budget--over" in card


def test_within_the_budget_no_overrun_is_written(office, site):
    _budgeted(site, 100)
    with site_hours.use(FixedHours(45)):
        card = _card(office, site)
    assert "<strong>45 min sur 100 h</strong>" in card and "1&nbsp;%" in card
    assert "Dépassé" not in card and "fin-budget--over" not in card


def test_without_a_budget_no_line_and_without_hours_no_comparison(office, site):
    with site_hours.use(FixedHours(SC_MINUTES)):
        assert "Budget d'heures" not in _card(office, site)
    _budgeted(site, 80)
    for provider in (FixedHours(None), None):
        with site_hours.use(provider):
            card = _card(office, site)
        assert "Budget : 80 h." in card
        assert "Heures pas disponibles : la comparaison ne se fait pas." in card
        assert "fin-budget-bar" not in card and "Dépassé" not in card


# Rentabilité (US6, T028) -------------------------------------------------------------------------


def test_the_direction_reads_the_exact_profitability(login_client, site, direction):
    finance.set_rate(Decimal("65"), actor=direction)
    with site_hours.use(FixedHours(SC_MINUTES)):
        card = _card(login_client(direction), site)
    assert "<dt>Heures jusqu'à maintenant</dt><dd>96 h 30</dd>" in card
    assert "Main-d'œuvre à CHF 65.00 de l'heure</dt><dd>CHF 6&#x27;272.50</dd>" in card
    assert "<dt>Rentabilité</dt><dd>CHF 5&#x27;727.50" in card
    assert "· 47,7&nbsp;% du devis" in card
    assert "semaines pas encore validées y sont comprises" in card
    assert "Perte" not in card


def test_a_loss_is_written_in_words_and_colour(login_client, bureau, direction):
    site = make.worksite(bureau, name="Villa à Perte", quote_amount=Decimal("5000"))
    finance.set_rate(Decimal("65"), actor=direction)
    with site_hours.use(FixedHours(SC_MINUTES)):
        card = _card(login_client(direction), site)
    assert '<span class="fin-loss i-alert">Perte de CHF 1&#x27;272.50</span>' in card
    assert "· -25,5&nbsp;% du devis" in card and "fin-profit--loss" in card


def test_the_direction_reads_what_is_missing(login_client, bureau, direction):
    site = make.worksite(bureau, name="Villa Incomplète", quote_amount=None)
    client = login_client(direction)
    with site_hours.use(FixedHours(SC_MINUTES)):
        card = _card(client, site)
    assert "Pour la calculer, il manque le montant du devis et le coût horaire moyen." in card
    assert f'href="{reverse("hourly_cost:settings")}"' in card
    finance.set_rate(Decimal("65"), actor=direction)
    Worksite.objects.filter(pk=site.pk).update(quote_amount=Decimal("100"))
    for provider in (FixedHours(None), None):
        with site_hours.use(provider):
            card = _card(client, site)
        assert "Heures pas disponibles : la rentabilité ne se calcule pas." in card
        assert "Pour la calculer" not in card and "Régler le coût horaire" not in card
        assert "Main-d'œuvre" not in card


def test_a_quote_at_zero_gives_no_share(login_client, bureau, direction):
    site = make.worksite(bureau, name="Villa Gratuite", quote_amount=Decimal("0"))
    finance.set_rate(Decimal("65"), actor=direction)
    with site_hours.use(FixedHours(60)):
        card = _card(login_client(direction), site)
    assert "Perte de CHF 65.00" in card and "% du devis" not in card


def test_the_office_card_has_no_profitability_and_reads_no_rate(office, site, direction):
    finance.set_rate(Decimal("67.85"), actor=direction)
    with site_hours.use(FixedHours(SC_MINUTES)):
        response = office.get(_detail(site))
    card_data = response.context["sheet"].office.finance
    assert (card_data.profit, card_data.rate, card_data.minutes, card_data.rate_url) == (
        None,
        None,
        None,
        "",
    )
    page = response.content.decode()
    pages.assert_absent(
        page, ("Rentabilité", "Coût horaire", "Main-d", "67,85", "67.85", "fin-profit")
    )
    assert reverse("hourly_cost:settings") not in page


# Requêtes (T022) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["office", "field", "direction"])
def test_the_sheet_reads_a_fixed_number_of_queries(
    request, login_client, who, site, bureau, technicien, direction
):
    """50 travaux et 20 acomptes : autant de requêtes qu'avec un seul de chaque."""
    finance.set_rate(Decimal("65"), actor=direction)
    site.team.add(technicien)
    client = {
        "office": lambda: request.getfixturevalue("office"),
        "field": lambda: request.getfixturevalue("field"),
        "direction": lambda: login_client(direction),
    }[who]()

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert client.get(_detail(site)).status_code == 200
        return len(queries)

    _work(site, technicien, "Travail fictif 0", BILLABLE)
    _deposit(site, bureau, "10")
    small = count()
    for rank in range(1, 50):
        _work(site, technicien, f"Travail fictif {rank}", BILLABLE if rank % 2 else None)
    for rank in range(1, 20):
        Deposit.objects.create(
            worksite=site,
            amount=Decimal("10"),
            date=make.today() - timedelta(days=rank),
            created_by=bureau,
        )
    assert count() == small
