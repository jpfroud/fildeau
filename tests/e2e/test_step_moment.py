"""Parcours du moment d'une étape (spec 024, T039 ; US1, US2, US3, US5 ; contracts/ui.md).

Le bureau crée un chantier et une étape « Matin » pour les deux techniciens de démonstration ;
la semaine du bureau montre la barre de l'étape, le jour dit le technicien « Disponible »
l'après-midi ; le technicien lit le moment dans sa semaine et le message dans sa cloche, sans
le nom ni la rue du chantier (D-495). Données fictives, jours cherchés dès le lundi suivant
(une fermeture de l'entreprise n'est jamais occupée, D-271).
"""

import re
import secrets
import string
from datetime import timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout
from tests.e2e.test_timesheets import _ensure_company_hours, _set_canton
from tests.e2e.test_worksites import (  # noqa: F401 (fixture automatique)
    BASE_URL,
    TEAM,
    WEEKS_SEARCHED,
    _accessible,
    _bars_week,
    _create,
    _label,
    _login,
    _next_monday,
    _no_horizontal_scroll,
    _server_configured,
    _sideways,
)

pytestmark = pytest.mark.e2e

STEP = "Dépose du matin"
DESKTOP = {"width": 1280, "height": 800}


def _add_morning_step(page: Page, first) -> None:
    page.get_by_role("link", name="Ajouter une étape").click()
    expect(page.get_by_role("heading", name="Nouvelle étape")).to_be_visible()
    page.get_by_label(_label("Libellé de l'étape")).fill(STEP)
    page.get_by_label(_label("Début")).fill(first.isoformat())
    page.get_by_label(_label("Fin")).fill((first + timedelta(days=4)).isoformat())
    page.get_by_label("Matin", exact=True).check()
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    _accessible(page)
    page.get_by_role("button", name="Ajouter l'étape").click()
    expect(page.get_by_text(f"Étape « {STEP} » ajoutée.")).to_be_visible()


def _technician_row(page: Page):
    return page.locator("ul.availability > li").filter(
        has=page.locator("p.who strong", has_text=re.compile(f"^{re.escape(TEAM[0])}$"))
    )


def _free_afternoon(page: Page, first, number: str) -> None:
    """Un jour de l'étape où la ligne du technicien dit « Sur chantier le matin » puis
    « Disponible » (FR-011, SC-002). Un jour où un autre parcours lui a donné un rendez-vous
    l'après-midi est passé : l'étape dure cinq jours."""
    for offset in range(WEEKS_SEARCHED * 7):
        day = first + timedelta(days=offset)
        page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
        row = _technician_row(page)
        if not row.get_by_role("link", name=number).count():
            continue
        expect(row).to_contain_text("Sur chantier le matin : ")
        available = row.locator("li.available")
        if available.count() and re.match(r"^Disponible ", available.first.inner_text()):
            assert _no_horizontal_scroll(page), _sideways(page)
            return
    pytest.fail("Aucun jour de l'étape du matin ne laisse le technicien « Disponible ».")


def test_a_morning_step_from_the_office_to_the_technician(page: Page, new_context):
    token = "".join(secrets.choice(string.ascii_uppercase) for _ in range(6))
    name = f"Villa Matinale {token}"
    first = _next_monday()
    # « Disponible » demande les horaires de l'entreprise, les absences tenues et les jours fériés
    # connus (FR-011) : la Direction assure les horaires, choisit un canton le temps du parcours
    # et remet celui d'avant, même après un échec (comme le parcours des heures).
    boss = new_context(viewport=DESKTOP).new_page()
    _login(boss, "direction.demo")
    _ensure_company_hours(boss)
    canton = _set_canton(boss, "GE")
    try:
        _office_then_technician(page, token, name, first)
    finally:
        _set_canton(boss, canton)


def _office_then_technician(page: Page, token: str, name: str, first) -> None:
    _login(page, "bureau.demo")
    number = _create(page, token, name)
    _add_morning_step(page, first)

    # Bureau : la barre de l'étape sur la semaine, puis l'après-midi libre au jour (US2).
    _bars_week(page, first, re.compile(re.escape(f"{name} – {STEP}")))
    _free_afternoon(page, first, number)

    # Technicien : le moment dans sa semaine (US3), le message dans sa cloche (US5).
    logout(page)
    _login(page, "technicien.demo")
    for week in range(WEEKS_SEARCHED):
        monday = first + timedelta(weeks=week)
        page.goto(f"{BASE_URL}/mes-interventions/semaine/?semaine={monday.isoformat()}")
        card = page.locator(".ws-job", has_text=STEP).first
        if card.count():
            expect(card.locator(".ws-job-moment")).to_have_text("· Matin")
            break
    else:
        pytest.fail("L'étape du matin n'est pas dans la semaine du technicien.")
    page.goto(f"{BASE_URL}/notifications/")
    row = page.locator(".ntf-item", has_text=f"Ajout à une étape, chantier n° {number}").first
    expect(row).to_contain_text(STEP)
    expect(row).not_to_contain_text(name)
    expect(row).not_to_contain_text(f"Chemin {token}")
    _accessible(page)
