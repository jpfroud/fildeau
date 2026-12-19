"""Droits du suivi financier (spec 020, FR-019, FR-020, TM-080 à TM-082, research.md R9).

Chaque page servie au terrain est relue : aucun mot du lot, aucune valeur machine d'un état,
aucune classe ``fin-`` (réservée aux parties du bureau), aucun montant distinctif, quelle que
soit son écriture suisse. Le Bureau ne reçoit jamais la rentabilité ni le coût horaire.
Données fictives : montants, budget et coût horaire choisis pour ne paraître nulle part ailleurs.
"""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.worksites.models import (
    Deposit,
    ExtraWork,
    ExtraWorkState,
    LabourCost,
    Worksite,
)
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

DEPOSIT_AMOUNT = Decimal("3172.45")
HOURLY_RATE = Decimal("67.85")
HOURS_BUDGET = 4371
EXTRA_TEXT = "Remplacement d'une vanne d'arrêt"
# Mots du lot (R9) : aucun ne paraît dans une page du terrain.
LOT_WORDS = (
    "À facturer",
    "Non facturable",
    "À classer",
    "Noté après la facture",
    "Acompte",
    "Budget",
    "Rentabilité",
    "Coût horaire",
    "Suivi financier",
    "Récapitulatif",
    "CHF",
)
# Valeurs machine des états et préfixe des classes du bureau (TM-080).
MACHINE_VALUES = ("to_classify", "billable", "not_billable", "after_invoice", "fin-")
SEPARATORS = ("", " ", "'", "’", "\u00a0", "\u202f")


def amount_texts(value: Decimal) -> tuple[str, ...]:
    """Toutes les écritures suisses d'un montant : milliers séparés ou non, point ou virgule."""
    whole, _, cents = f"{value:.2f}".partition(".")
    texts = set()
    for separator in SEPARATORS:
        grouped = f"{int(whole):,}".replace(",", separator)
        if len(whole) > 3:
            texts.add(grouped)
        texts.update({f"{grouped},{cents}", f"{grouped}.{cents}"})
    return tuple(sorted(texts))


def forbidden() -> tuple[str, ...]:
    """Tout ce qu'une page du terrain ne contient jamais (le devis du lot F5 compris)."""
    return (
        *LOT_WORDS,
        *MACHINE_VALUES,
        *make.QUOTE_AMOUNT_TEXTS,
        make.QUOTE_REFERENCE,
        *amount_texts(DEPOSIT_AMOUNT),
        *amount_texts(HOURLY_RATE),
        *(f"{HOURS_BUDGET:,}".replace(",", separator) for separator in SEPARATORS),
    )


def assert_field_safe(page: str, where) -> None:
    pages.assert_absent(page, forbidden(), where)
    pages.assert_absent(page, [word.lower() for word in LOT_WORDS], where, ignore_case=True)


def finance_data(site: Worksite, actor) -> None:
    """Le chantier porte tout ce que le lot ajoute : travaux dans chaque état (un noté après la
    facture), un acompte, un budget, un coût horaire réglé."""
    now = timezone.now()
    for state in ExtraWorkState.values:
        classified = {} if state == ExtraWorkState.TO_CLASSIFY else {"classified_at": now}
        ExtraWork.objects.create(
            worksite=site,
            text=f"{EXTRA_TEXT} ({state})",
            author=actor,
            state=state,
            classified_by=actor if classified else None,
            after_invoice=state == ExtraWorkState.TO_CLASSIFY,
            **classified,
        )
    Deposit.objects.create(
        worksite=site,
        amount=DEPOSIT_AMOUNT,
        date=make.today(),
        reference="AC-777",
        created_by=actor,
    )
    Worksite.objects.filter(pk=site.pk).update(hours_budget=HOURS_BUDGET)
    LabourCost.objects.update_or_create(
        pk=1, defaults={"hourly_rate": HOURLY_RATE, "updated_by": actor}
    )


def _detail(site, tab="") -> str:
    url = reverse("worksites:detail", args=[site.number])
    return f"{url}?onglet={tab}" if tab else url


def _field_pages(site, step) -> Iterator[str]:
    """Pages du terrain d'un chantier ; chaque histoire du lot y ajoute les siennes."""
    number = site.number
    for tab in ("", "etapes", "photos", "plans", "documents"):
        yield _detail(site, tab)
    yield reverse("worksites:photo_add", args=[number])
    yield reverse("worksites:observation_add", args=[number])
    yield reverse("worksites:observation_add", args=[number]) + f"?etape={step.pk}"
    yield reverse("worksites:list")
    yield reverse("field:planning")


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def test_amount_texts_cover_every_swiss_writing():
    texts = amount_texts(Decimal("3172.45"))
    for text in ("3172", "3 172", "3'172", "3’172", "3\u00a0172", "3172,45", "3'172.45"):
        assert text in texts
    assert amount_texts(Decimal("67.85")) == ("67,85", "67.85")


def test_no_field_page_shows_the_lot(field, site, step, bureau, technicien):
    finance_data(site, bureau)
    for url in _field_pages(site, step):
        response = field.get(url)
        assert response.status_code == 200, url
        assert_field_safe(response.content.decode(), url)
