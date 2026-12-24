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

from apps.worksites import extras, files, services
from apps.worksites.models import (
    Deposit,
    ExtraWork,
    ExtraWorkState,
    LabourCost,
    Photo,
    Worksite,
)
from tests import files as test_files
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

DEPOSIT_AMOUNT = Decimal("3172.45")
HOURLY_RATE = Decimal("67.85")
# Au-delà des numéros de rue de la fabrique : dans la suite entière, le chantier de l'essai a reçu
# l'adresse « Chemin des Essais 4371 », et l'essai prenait ce numéro pour le budget d'heures.
HOURS_BUDGET = 94371
EXTRA_TEXT = "Remplacement d'une vanne d'arrêt"
# Mots du lot (R9) : aucun ne paraît dans une page du terrain.
LOT_WORDS = (
    "À facturer",
    "Non facturable",
    "À classer",
    "À décider",
    "Noté après la facture",
    "ompris dans la facture",
    "Classer",
    "Acompte",
    "Budget",
    "Rentabilité",
    "Coût horaire",
    "Suivi financier",
    "Récapitulatif",
    "CHF",
)
# Valeurs machine des états et préfixe des classes du bureau (TM-080).
MACHINE_VALUES = ("to_classify", "billable", "not_billable", "included", "after_invoice", "fin-")
SEPARATORS = ("", " ", "'", "&#x27;", "’", "\u00a0", "\u202f")  # &#x27; : HTML (D-391)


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
    for rank, state in enumerate(ExtraWorkState.values, start=1):
        classified = {} if state == ExtraWorkState.TO_CLASSIFY else {"classified_at": now}
        ExtraWork.objects.create(
            worksite=site,
            text=f"{EXTRA_TEXT} n° {rank}",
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
    yield reverse("worksites:extra_add", args=[number])
    yield reverse("worksites:extra_add", args=[number]) + f"?etape={step.pk}"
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
    for text in (
        "3172",
        "3 172",
        "3'172",
        "3’172",
        "3\u00a0172",
        "3172,45",
        "3'172.45",
        "3&#x27;172.45",
    ):
        assert text in texts
    assert amount_texts(Decimal("67.85")) == ("67,85", "67.85")


def test_no_field_page_shows_the_lot(field, site, step, bureau, technicien):
    finance_data(site, bureau)
    for url in _field_pages(site, step):
        response = field.get(url)
        assert response.status_code == 200, url
        assert_field_safe(response.content.decode(), url)


def test_no_field_page_shows_the_lot_on_an_invoiced_site(field, site, step, bureau, technicien):
    """Un travail noté après la facture, sur un chantier facturé (D-331) : rien au terrain."""
    make.finish(step, bureau)
    services.set_invoice(site, "FA-ESSAI-9", actor=bureau)
    finance_data(site, bureau)
    extras.add(site, actor=technicien, text=f"{EXTRA_TEXT} après la facture")
    for url in _field_pages(site, step):
        response = field.get(url)
        assert response.status_code == 200, url
        assert_field_safe(response.content.decode(), url)


def test_field_answers_about_a_work_show_nothing(field, site, step, bureau, technicien):
    """Envoi refusé, photos d'un travail et retrait refusé après le classement (T013)."""
    finance_data(site, bureau)
    reduced = files.reduce_all([test_files.image()])
    work = extras.add(site, actor=technicien, text=EXTRA_TEXT, step=step, reduced=reduced)
    page = field.get(_detail(site)).content.decode()
    assert "Retirer<span" in page  # son auteur peut encore le retirer
    refused = field.post(reverse("worksites:extra_add", args=[site.number]), {"text": " "})
    assert refused.status_code == 200
    assert_field_safe(refused.content.decode(), "envoi refusé")
    photo = Photo.objects.get(extra_work=work)
    for name in ("worksites:photo", "worksites:photo_thumb"):
        response = field.get(reverse(name, args=[site.number, photo.pk]))
        assert (response.status_code, response["Content-Type"]) == (200, "image/jpeg"), name
    extras.classify(work, ExtraWorkState.BILLABLE, actor=bureau)
    url = reverse("worksites:extra_remove", args=[site.number, work.pk])
    page = field.post(url, follow=True).content.decode()
    assert_field_safe(page, "retrait refusé")
    assert extras.NO_LONGER_REMOVABLE in page


def test_a_technician_outside_the_team_gets_nothing_of_a_work(
    login_client, site, step, bureau, technicien_b
):
    reduced = files.reduce_all([test_files.image()])
    work = extras.add(site, actor=bureau, text=EXTRA_TEXT, step=step, reduced=reduced)
    photo = Photo.objects.get(extra_work=work)
    outsider = login_client(technicien_b)
    for url in (
        _detail(site),
        reverse("worksites:extra_add", args=[site.number]),
        reverse("worksites:photo", args=[site.number, photo.pk]),
        reverse("worksites:photo_thumb", args=[site.number, photo.pk]),
    ):
        assert outsider.get(url).status_code == 404, url


def _office_addresses(site, deposit, work) -> list[tuple[str, dict]]:
    """Chaque adresse du bureau et de la Direction du lot, avec un envoi qui changerait tout."""
    number = site.number
    today = f"{make.today():%Y-%m-%d}"
    return [
        (reverse("worksites:extra_classify", args=[number, work.pk]), {"state": "billable"}),
        (reverse("worksites:deposit_add", args=[number]), {"amount": "10", "day": today}),
        (reverse("worksites:deposit_remove", args=[number, deposit.pk]), {}),
        (reverse("worksites:recap", args=[number]), {}),
        (reverse("hourly_cost:settings"), {"hourly_rate": "99"}),
    ]


def _state(site) -> tuple:
    return (
        list(Deposit.objects.filter(worksite=site).values_list("pk", "removed_at")),
        list(ExtraWork.objects.filter(worksite=site).order_by("pk").values_list("state")),
        list(LabourCost.objects.values_list("hourly_rate", flat=True)),
    )


def test_every_office_address_of_the_lot_refuses_the_field(field, site, step, bureau, technicien):
    """T024 : 403 sur chaque adresse du bureau du lot, en lecture comme en envoi ; rien ne
    change et la réponse ne dit rien du lot."""
    finance_data(site, bureau)
    make.finish(step, bureau)
    deposit = Deposit.objects.get(worksite=site)
    work = ExtraWork.objects.filter(worksite=site, state=ExtraWorkState.TO_CLASSIFY).first()
    before = _state(site)
    for url, data in _office_addresses(site, deposit, work):
        for response in (field.get(url), field.post(url, data)):
            assert response.status_code == 403, url
            assert_field_safe(response.content.decode(), url)
    assert _state(site) == before


def test_the_office_never_receives_the_profitability_or_the_rate(office, site, step, bureau):
    """FR-019 : ni la fiche, ni le récapitulatif, ni « À facturer », ni l'accueil ne disent la
    rentabilité ou le coût horaire au Bureau ; sa page lui répond 403."""
    finance_data(site, bureau)
    make.finish(step, bureau)
    urls = [
        *(_detail(site, tab) for tab in ("", "etapes", "photos", "plans", "documents")),
        reverse("worksites:recap", args=[site.number]),
        reverse("billing:to_invoice"),
        reverse("home"),
        reverse("worksites:list"),
    ]
    secret = ("Rentabilité", "Coût horaire", "Main-d", *amount_texts(HOURLY_RATE))
    for url in urls:
        response = office.get(url)
        assert response.status_code == 200, url
        pages.assert_absent(response.content.decode(), secret, url)
    assert office.get(reverse("hourly_cost:settings")).status_code == 403
    assert office.post(reverse("hourly_cost:settings"), {"hourly_rate": "1"}).status_code == 403
    assert list(LabourCost.objects.values_list("hourly_rate", flat=True)) == [HOURLY_RATE]
