"""Détail de s1-10 (session principale, réunion du groupe 3) : au téléphone, la période d'une étape
tient sur une ligne, « 16.11 – 24.11.2026 », et non « Du … au … » sur deux lignes ; la phrase
entière reste écrite pour les lecteurs d'écran. Dates fixes : rien ne dépend du jour."""

from datetime import date
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from apps.worksites import states
from tests.worksites import make

pytestmark = pytest.mark.django_db

DASH = "\u00a0–\u00a0"
SITE_CSS = Path(settings.BASE_DIR) / "apps" / "core" / "static" / "core" / "site.css"


def test_the_short_period_of_a_step():
    assert states.step_span(date(2026, 11, 16), date(2026, 11, 24)) == f"16.11{DASH}24.11.2026"
    assert states.step_span(date(2026, 12, 28), date(2027, 1, 8)) == f"28.12.2026{DASH}08.01.2027"
    assert states.step_span(date(2026, 12, 14), date(2026, 12, 14)) == "14.12.2026"


def test_the_frieze_writes_the_short_period(office, bureau):
    site = make.worksite(bureau)
    make.step(site, bureau, start=date(2026, 11, 16), end=date(2026, 11, 24))
    page = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert f'<span class="stp-period" aria-hidden="true">16.11{DASH}24.11.2026</span>' in page
    assert '<span class="visually-hidden">Du 16.11.2026 au 24.11.2026</span>' in page


def test_the_period_never_breaks_after_its_dash():
    """Le tiret « – » permet une coupure juste après lui, même devant une espace insécable
    (règle LB12a d'Unicode) : la période garde sa ligne par « nowrap », pas par ses espaces."""
    assert ".stp-when, .stp-period { white-space: nowrap;" in SITE_CSS.read_text(encoding="utf-8")
