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
from tests.e2e.test_timesheets import _ensure_canton, _ensure_company_hours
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
HOURS_STEP = "Essais à heures précises"
DESKTOP = {"width": 1280, "height": 800}
TABLET = {"width": 1180, "height": 820}
# Un grand écran : une demi-barre rallongée pour son nom y passe 14 rem, où « Chantier » se lirait.
WIDE = {"width": 1920, "height": 1080}
# Texte vu d'une barre : ses morceaux qui se voient (un mot pour les lecteurs d'écran seulement
# ne fait qu'un pixel), dans l'ordre.
FIRST_SHOWN = """(bars) => bars.map((bar) => [...bar.querySelector('.bar-place').children]
  .filter((part) => part.getBoundingClientRect().width > 1)
  .map((part) => part.textContent).join('').trim())"""

# Heures écrites dans une barre : en entier, ni rognées par un bord ni mangées par les points de
# suspension du nom qui les suit (la ligne qui les porte déborde : son bout cède la place à « … »).
HOURS_SHOWN = """(link) => {
  const when = link.querySelector('.stp-when');
  if (!when) return 'aucune heure écrite';
  const right = when.getBoundingClientRect().right;
  let line = when.parentElement;
  while (getComputedStyle(line).display === 'inline') line = line.parentElement;
  for (let box = when.parentElement; box !== link.parentElement; box = box.parentElement) {
    const style = getComputedStyle(box);
    if (style.overflowX === 'visible') continue;
    const rect = box.getBoundingClientRect();
    let edge = rect.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight);
    const ellipsis = style.textOverflow === 'ellipsis' && box.scrollWidth > box.clientWidth + 1;
    if (box === line && ellipsis) {
      const pen = document.createElement('canvas').getContext('2d');
      pen.font = style.font;
      edge -= pen.measureText('…').width;
    }
    if (right <= edge + 0.5) continue;
    const width = (node) => node.getBoundingClientRect().width.toFixed(1);
    const icon = getComputedStyle(link, '::before').display;
    return `${when.textContent} (${width(when)} px) coupées de ${(right - edge).toFixed(1)} px`
      + ` par .${String(box.className).split(' ')[0]} (${width(box)} px ; barre`
      + ` ${width(link.parentElement)} px, icône ${icon}, « … » ${ellipsis})`;
  }
  return '';
}"""


def _add_step(page: Page, first, label: str, moment: str, times=None) -> None:
    page.get_by_role("link", name="Ajouter une étape").click()
    expect(page.get_by_role("heading", name="Nouvelle étape")).to_be_visible()
    page.get_by_label(_label("Nom de l'étape")).fill(label)
    page.get_by_label(_label("Début")).fill(first.isoformat())
    page.get_by_label(_label("Fin")).fill((first + timedelta(days=4)).isoformat())
    page.get_by_label(moment, exact=True).check()
    if times:
        page.get_by_label(_label("Heure de début")).fill(times[0])
        page.get_by_label(_label("Heure de fin")).fill(times[1])
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    _accessible(page)
    page.get_by_role("button", name="Ajouter l'étape").click()
    expect(page.get_by_text(f"Étape « {label} » ajoutée.")).to_be_visible()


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
    # connus (FR-011) : la Direction assure les horaires et un canton, comme le parcours des heures.
    # Un canton choisi ne s'efface plus (I-11, D-428) : ses jours fériés, tous décochés, restent des
    # jours de travail pour les autres parcours.
    boss = new_context(viewport=DESKTOP).new_page()
    _login(boss, "direction.demo")
    _ensure_company_hours(boss)
    _ensure_canton(boss)
    _office_then_technician(page, token, name, first)


def _office_then_technician(page: Page, token: str, name: str, first) -> None:
    _login(page, "bureau.demo")
    number = _create(page, token, name)
    _add_step(page, first, STEP, "Matin")

    # Bureau : la barre de l'étape sur la semaine, puis l'après-midi libre au jour (US2).
    _bars_week(page, first, re.compile(re.escape(f"{name} – {STEP}")))
    # Une demi-barre du matin commence par le chantier, jamais par « Chantier », à toute largeur,
    # même rallongée pour son nom (décision 28 ; réunion de 024 et de 025) : le mot et le moment
    # restent lus par les lecteurs d'écran et dans l'infobulle.
    shown = page.viewport_size or DESKTOP
    for size in (shown, WIDE):
        page.set_viewport_size(size)
        bars = page.locator(".planning li.ws-bar").filter(has_text=f"{name} – {STEP}")
        texts = bars.evaluate_all(FIRST_SHOWN)
        assert texts and all(text.startswith(name) for text in texts), (size, texts[:3])
    page.set_viewport_size(shown)
    _free_afternoon(page, first, number)

    # Technicien : le moment dans sa semaine (US3), le message dans sa cloche (US5).
    logout(page)
    _login(page, "technicien.demo")
    for week in range(WEEKS_SEARCHED):
        monday = first + timedelta(weeks=week)
        page.goto(f"{BASE_URL}/mes-interventions/semaine/?semaine={monday.isoformat()}")
        card = page.locator(".ws-job", has_text=STEP).first
        if card.count():
            # Le « · » est dessiné par « {% dot %} » devant le moment (D-407).
            expect(card.locator(".ws-job-moment")).to_have_text("Matin")
            break
    else:
        pytest.fail("L'étape du matin n'est pas dans la semaine du technicien.")
    page.goto(f"{BASE_URL}/notifications/")
    row = page.locator(".ntf-item", has_text=f"Ajout à une étape, chantier n° {number}").first
    expect(row).to_contain_text(STEP)
    expect(row).not_to_contain_text(name)
    expect(row).not_to_contain_text(f"Chemin {token}")
    _accessible(page)


def test_precise_hours_stay_whole_on_a_narrow_office_bar(page: Page, new_context):
    """Regression: ISSUE-001 — heures précises coupées (« 10:00–15:3… ») dans une barre étroite
    Found by /qa on 2026-12-22
    Report: .local/qa/run-20261222T100200Z/qa-report-localhost-8807-2026-12-22.md

    Une barre d'un jour d'une étape « Heures précises » écrit ses heures en entier quand elles
    tiennent dans la barre (contracts/ui.md : des heures précises restent écrites) : le nom du
    chantier, après elles, prend seul les points de suspension, et l'icône leur cède la place.
    À 1180 × 820 (tablette en paysage), la semaine compte six jours (samedi des horaires de
    l'E2E) : avant la correction, la police de la CI les coupait de 18 px. À 1024 px et six
    jours, la barre est trop étroite pour elles dans cette police : elle les coupe alors à leur
    tour, par des points de suspension (limite notée au rapport de QA). Cinq jours d'heures, une
    barre par jour : une fermeture de l'entreprise n'en retire qu'une."""
    boss = new_context(viewport=DESKTOP).new_page()
    _login(boss, "direction.demo")
    _ensure_company_hours(boss)
    token = "".join(secrets.choice(string.ascii_uppercase) for _ in range(6))
    name = f"Villa Horaire {token}"
    first = _next_monday()
    page.set_viewport_size(TABLET)
    _login(page, "bureau.demo")
    _create(page, token, name)
    _add_step(page, first, HOURS_STEP, "Heures précises", times=("10:00", "15:30"))
    _bars_week(page, first, re.compile(re.escape(f"{name} – {HOURS_STEP}")))
    bars = page.locator(".planning a.bar-link").filter(has_text=f"{name} – {HOURS_STEP}")
    assert bars.count(), "aucune barre de l'étape à heures précises"
    shown = bars.evaluate_all(f"(links) => links.map({HOURS_SHOWN})")
    cut = [problem for problem in shown if problem]
    assert not cut, f"heures précises coupées à 1180 × 820 : {cut[:3]}"
