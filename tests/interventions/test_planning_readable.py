"""Planning du jour et du mois sans rien de coupé (lot L4b, I-21, FR-029, D-520).

Le mois écrit le nom entier de chaque repère (plus « Tom T. ») ; la barre d'un rendez-vous du
jour sépare la nature, la rue et le numéro, pour que la feuille de style écrive la rue en entier
sur sa propre ligne au téléphone. La mise en page elle-même est vérifiée dans le navigateur
(tests/e2e/test_planning_l4b.py, pire cas à 320 px).
"""

from datetime import UTC, date, datetime

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_the_month_writes_the_whole_name(office, bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY)
    page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    name = escape(technicien.display_name)
    assert f'<span class="chip-name">{name}</span>' in page
    short = f"{escape(technicien.first_name)} {technicien.last_name[0]}."
    assert f'<span class="chip-name">{short}</span>' not in page


def test_the_day_bar_splits_kind_street_and_number(office, bureau, technicien):
    item = factories.planned(bureau, [technicien], MONDAY)
    page = office.get(reverse("planning:day"), {"jour": "2026-12-14"}).content.decode()
    building = item.location.building
    street = escape(f"{building.street}\u00a0{building.number}")  # le numéro avec sa rue
    assert (
        f'<span class="bar-place"><span class="bar-kind">{escape(item.kind_label)}'
        f'<span class="bar-dash"> – </span></span><span class="bar-street">{street}</span></span>'
    ) in page
    assert f'<span class="visit-num">{item.number}</span>' in page
