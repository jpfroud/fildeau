"""Un grand nombre se lit d'un coup (recette R22-9, D-799) : « 25'000 interventions », « 1'135 »,
l'apostrophe entre les milliers comme dans un montant. Une seule fonction, partout."""

import re
from html import unescape
from pathlib import Path

import pytest
from django.core.paginator import Paginator
from django.template import Context, Template
from django.urls import reverse
from django.utils.functional import SimpleLazyObject

from apps.core.templatetags.french import count_text
from apps.tables import stats
from apps.tables.columns import days_text, minutes_text
from apps.tables.listings import LISTINGS
from apps.worksites import sheets

APPS = Path(__file__).resolve().parents[2] / "apps"
# Les totaux d'une liste, écrits sans le filtre : « 25000 interventions ».
RAW_TOTAL = re.compile(
    r"\{\{ (?:[\w.]*paginator\.(?:count|num_pages)|group\.total|page\.total"
    r"|results\.\w+_total|family\.\w+_total) \}\}"
    r'|class="count">\{\{ [\w.]+ \}\}'  # les tuiles des accueils
)


@pytest.mark.parametrize(
    ("value", "text"),
    [(0, "0"), (7, "7"), (999, "999"), (1135, "1'135"), (25000, "25'000"), (1234567, "1'234'567")],
)
def test_thousands_are_separated(value, text):
    assert count_text(value) == text
    # Dans un gabarit, sans rien charger ; l'apostrophe est échappée, le navigateur la montre.
    assert unescape(Template("{{ n|count_text }}").render(Context({"n": value}))) == text


@pytest.mark.parametrize("value", [None, ""])
def test_no_number_writes_nothing(value):
    assert count_text(value) == ""


def test_a_count_read_only_when_shown_and_anything_else():
    """Le compte d'un onglet est paresseux ; un texte revient tel quel, sans erreur de page."""
    assert count_text(SimpleLazyObject(lambda: 1135)) == "1'135"
    assert count_text(-2325) == "-2'325"
    assert count_text("plus de 99") == "plus de 99" and count_text(2.5) == "2.5"


def test_the_same_writing_in_python():
    assert stats.count_text is count_text
    listing = next(iter(LISTINGS.values()))
    assert listing.count_text(25000, ("ligne", "lignes")) == "25'000 lignes"
    assert sheets.count_text(1200) == "1'200 chantiers" and sheets.count_text(1) == "1 chantier"
    assert days_text(2325) == "2'325 jours"
    assert minutes_text(1964 * 60 + 19) == "1'964 h 19"


def test_no_template_writes_a_raw_total():
    raw = {
        str(path.relative_to(APPS)): found
        for path in APPS.rglob("*.html")
        if (found := RAW_TOTAL.findall(path.read_text(encoding="utf-8")))
    }
    assert raw == {}


@pytest.mark.django_db
def test_the_lists_of_the_office(login_client, bureau, monkeypatch):
    from tests import factories

    job = factories.intervention(bureau)
    factories.force_status(job, "terminee")
    monkeypatch.setattr(Paginator, "count", 25000)
    client = login_client(bureau)
    page = unescape(client.get(reverse("billing:tracking"), {"etat": "toutes"}).content.decode())
    assert "<strong>25'000 interventions</strong>" in page
    assert "toute la liste filtrée (25'000 interventions)" in page
    page = unescape(client.get(reverse("billing:to_invoice")).content.decode())
    assert "Interventions terminées (25'000)" in page
