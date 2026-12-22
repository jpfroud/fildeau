"""Unités du dépôt (R51-6, D-690) : accordées partout (« 3 boîtes »), et des nombres entiers pour
ce qui se compte, dits près de leur champ ; ce qui se mesure garde ses décimales. Données
fictives."""

import re
import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import escape

from apps.interventions.text import used_label
from apps.stock import display, services
from apps.stock.models import Article, Movement
from tests import factories

pytestmark = pytest.mark.django_db

WHOLE = {
    "pce": "Les pièces se comptent en nombres entiers, par exemple 2.",
    "boîte": "Les boîtes se comptent en nombres entiers, par exemple 2.",
    "rouleau": "Les rouleaux se comptent en nombres entiers, par exemple 2.",
    "sac": "Les sacs se comptent en nombres entiers, par exemple 2.",
}


def text(response, status=200) -> str:
    assert response.status_code == status
    return response.content.decode()


def field_error(html: str, name: str) -> str:
    """Refus écrit sous ce champ (le premier), vide s'il n'y en a pas."""
    found = re.search(rf'<ul class="errorlist" id="id_{name}_error">\s*<li>(.*?)</li>', html, re.S)
    return found[1] if found else ""


@pytest.fixture
def rolls(bureau):
    """« 4 rouleaux », seuil 10."""
    return factories.article(bureau, name="Téflon", unit="rouleau", quantity="4", threshold="10")


# L'accord -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("quantity", "unit", "shown"),
    [
        ("0", "rouleau", "0 rouleau"),
        ("1", "boîte", "1 boîte"),
        ("1.5", "rouleau", "1,5 rouleau"),
        ("2", "rouleau", "2 rouleaux"),
        ("3", "boîte", "3 boîtes"),
        ("-2", "sac", "−2 sacs"),
        ("2", "pièce", "2 pièces"),
        ("3", "pce", "3 pce"),
        ("12", "m", "12 m"),
    ],
)
def test_the_unit_agrees_with_its_number(quantity, unit, shown):
    assert display.amount_text(Decimal(quantity), unit) == shown


def test_the_report_agrees_too():
    """La ligne va jusqu'au rapport du client."""
    assert used_label("Collier 32 mm", "3", "boîte") == "Collier 32 mm × 3 boîtes"
    assert used_label("Collier 32 mm", "1", "boîte") == "Collier 32 mm × 1 boîte"
    assert used_label("Joint", "3", "pce") == "Joint × 3"
    assert used_label("Tube", "2,5", "m") == "Tube × 2,5 m"


def test_every_office_page_writes_the_plural(office, bureau, rolls):
    services.entry(rolls, actor=bureau, quantity=Decimal(2), unit="rouleau")
    wrong = re.compile(r"\d (?:rouleau|boîte|sac)\b(?!x|s)")
    pages = {
        name: text(office.get(reverse(f"stock:{name}", args=args)))
        for name, args in (
            ("index", []),
            ("article", [rolls.pk]),
            ("entry", [rolls.pk]),
            ("count", [rolls.pk]),
            ("movements", []),
        )
    }
    for name, html in pages.items():
        shown = re.sub(r"<[^>]+>", "", html)
        assert not wrong.search(shown), (name, wrong.search(shown)[0])
        assert "6 rouleaux" in shown, name
    assert "seuil 10 rouleaux" in pages["index"]
    assert "+2 rouleaux" in pages["movements"]
    assert "Quantité livrée (rouleaux)" in pages["entry"]
    assert 'data-stock-units="rouleaux"' in pages["entry"]


def test_the_worker_reads_the_plural(field, rolls):
    url = reverse("stock:take")
    assert "4 rouleaux" in text(field.get(url, {"q": "téflon"}))
    chosen = text(field.get(url, {"article": rolls.pk}))
    assert "Reste 4 rouleaux" in chosen and "Quantité (rouleaux)" in chosen


# Des nombres entiers --------------------------------------------------------------------------


@pytest.mark.parametrize("unit", WHOLE)
@pytest.mark.parametrize("typed", ["1,5", "0,5", "deux", ""])
def test_a_take_of_a_part_is_refused_near_the_quantity(field, bureau, unit, typed):
    article = factories.article(bureau, name="Article d'essai", unit=unit, quantity="10")
    data = {
        "token": str(uuid.uuid4()),
        "article": article.pk,
        "unit": unit,
        "quantity": typed,
        "pour": "rien",
    }
    html = text(field.post(reverse("stock:take"), data))
    assert field_error(html, "quantity") == WHOLE[unit]
    assert 'inputmode="numeric"' in html
    article.refresh_from_db()
    assert article.quantity == 10 and Movement.objects.count() == 1


@pytest.mark.parametrize("unit", ["m", "kg", "l"])
def test_what_is_measured_keeps_its_decimals(field, bureau, unit):
    article = factories.article(bureau, name="Article d'essai", unit=unit, quantity="10")
    page = text(field.get(reverse("stock:take"), {"article": article.pk}))
    assert 'inputmode="decimal"' in page
    data = {
        "token": str(uuid.uuid4()),
        "article": article.pk,
        "unit": unit,
        "quantity": "1,5",
        "pour": "rien",
    }
    assert field.post(reverse("stock:take"), data).status_code == 302
    article.refresh_from_db()
    assert article.quantity == Decimal("8.5")


@pytest.mark.parametrize("page", ["entry", "count"])
def test_an_entry_and_a_count_are_whole(office, rolls, page):
    url = reverse(f"stock:{page}", args=[rolls.pk])
    form = office.get(url).context["form"]
    data = {name: form[name].value() or "" for name in form.fields} | {"quantity": "2,5"}
    html = text(office.post(url, data))
    assert field_error(html, "quantity") == WHOLE["rouleau"]
    rolls.refresh_from_db()
    assert rolls.quantity == 4 and Movement.objects.count() == 1


def test_a_new_article_starts_with_whole_numbers(office, bureau):
    family = factories.family(bureau, name="Consommables")
    data = {
        "token": str(uuid.uuid4()),
        "family": family.pk,
        "name": "Rouleau d'essai",
        "unit": "rouleau",
        "quantity": "4,5",
        "threshold": "1,5",
        "location": "",
    }
    url = reverse("stock:article_new")
    html = text(office.post(url, data))
    assert field_error(html, "quantity") == WHOLE["rouleau"]
    assert field_error(html, "threshold") == WHOLE["rouleau"]
    assert not Article.objects.exists()
    # Le même en mètres : « 4,5 m » est un stock normal.
    assert office.post(url, data | {"unit": "m"}).status_code == 302
    assert Article.objects.get().quantity == Decimal("4.5")


def test_the_threshold_of_a_counted_article_is_whole(office, rolls):
    url = reverse("stock:article_edit", args=[rolls.pk])
    form = office.get(url).context["form"]
    data = {name: form[name].value() or "" for name in form.fields} | {"threshold": "2,5"}
    html = text(office.post(url, data))
    assert field_error(html, "threshold") == WHOLE["rouleau"]
    rolls.refresh_from_db()
    assert rolls.threshold == 10


def test_the_service_refuses_too(bureau, technicien, rolls):
    """Une page d'avant, ou un autre appelant : le service a le dernier mot."""
    with pytest.raises(ValidationError) as refused:
        services.take(
            actor=technicien, article=rolls, quantity="1,5", unit="rouleau", token=uuid.uuid4()
        )
    assert refused.value.messages == [WHOLE["rouleau"]]
    with pytest.raises(ValidationError) as refused:
        services.count(rolls, actor=bureau, counted=Decimal("2.5"), unit="rouleau", seen=0)
    assert refused.value.message_dict == {"quantity": [WHOLE["rouleau"]]}


def test_an_old_part_stays_until_the_next_count(field, office, bureau):
    """Un stock déjà à « 10,5 pce » se lit et se prend encore ; l'inventaire suivant le corrige."""
    article = factories.article(bureau, name="Siphon d'essai", quantity="10.5")
    assert "10,5 pce" in text(office.get(reverse("stock:article", args=[article.pk])))
    data = {
        "token": str(uuid.uuid4()),
        "article": article.pk,
        "unit": "pce",
        "quantity": "2",
        "pour": "rien",
    }
    assert field.post(reverse("stock:take"), data).status_code == 302
    article.refresh_from_db()
    assert article.quantity == Decimal("8.5")
    assert escape("8,5 pce") in text(office.get(reverse("stock:index")))
