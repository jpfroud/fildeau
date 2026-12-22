"""Pages du technicien sur tablette (lot L3, D-400 : deux colonnes dès 768 px).

Accueil (TAB-G2) : le travail du jour à gauche, « Pas encore terminées » à droite, côte à côte ;
« Accès rapide » dessous, ses tuiles sur une rangée (TAB-F2) ; les tuiles du jour vont jusqu'au
bord droit (TAB-F1). « Mon planning » : aujourd'hui à gauche, le reste à droite ; « Ma semaine » :
deux colonnes de jours (TAB-G5, D-401). Tablette droite (820 × 1180) et couchée (1180 × 820,
menu à gauche) ; au téléphone, une seule colonne.
"""

import os
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page

from tests.e2e.test_field import TECHNICIAN
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login, _new_request, _plan, _today

pytestmark = pytest.mark.e2e

TABLETS = ((820, 1180), (1180, 820))

BLOCKS = """() => {
  const box = (selector) => {
    const el = document.querySelector(selector);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
  };
  const tops = [...document.querySelectorAll('.quick-grid > li')]
    .map((el) => Math.round(el.getBoundingClientRect().top));
  return {
    main: box('.field-main'), late: box('.field-side'), quick: box('#acces-rapide'),
    tiles: box('.mini-tiles'), last: box('.mini-tiles > li:last-child'), quickTops: tops,
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _home(page: Page, width: int, height: int, today: str, past: str) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{BASE_URL}/")
    assert page.locator(f'.field-main a[href="/mes-interventions/{today}/"]').count()
    assert page.locator(f'.field-side a[href="/mes-interventions/{past}/"]').count()
    return page.evaluate(BLOCKS)


def test_home_puts_today_and_not_finished_side_by_side_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    today = _new_request(office, _token())
    _plan(office, today, slot="Matin", check=[TECHNICIAN], day=_today())
    past = _new_request(office, _token())
    week_ago = (date.fromisoformat(_today()) - timedelta(days=7)).isoformat()
    _plan(office, past, slot="Matin", check=[TECHNICIAN], day=week_ago)
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in TABLETS:
        found = _home(page, width, height, today, past)
        main, late, quick = found["main"], found["late"], found["quick"]
        assert late["left"] >= main["right"], (width, found)
        assert late["top"] < main["bottom"], (width, found)
        assert quick["top"] >= max(main["bottom"], late["bottom"]), (width, found)
        assert len(set(found["quickTops"])) == 1, (width, found)
        assert abs(found["last"]["right"] - found["tiles"]["right"]) < 2, (width, found)
    found = _home(page, 390, 844, today, past)
    assert found["late"]["top"] >= found["main"]["bottom"], found


COLUMNS = """() => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom};
  };
  return {
    main: box(document.querySelector('.field-main')),
    side: box(document.querySelector('.field-side')),
    days: [...document.querySelectorAll('.week-day')].map(box),
  };
}"""


def test_planning_and_week_use_two_columns_on_a_tablet(new_context):
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    today = _new_request(office, _token())
    _plan(office, today, slot="Matin", check=[TECHNICIAN], day=_today())
    page = new_context(viewport={"width": 390, "height": 844}).new_page()
    _login(page, "technicien.demo")
    for width, height in (*TABLETS, (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/mes-interventions/")
        assert page.locator(f'.field-main a[href="/mes-interventions/{today}/"]').count()
        found = page.evaluate(COLUMNS)
        main, side = found["main"], found["side"]
        page.goto(f"{BASE_URL}/mes-interventions/semaine/")
        first, second = page.evaluate(COLUMNS)["days"][:2]
        if width == 390:
            assert side["top"] >= main["bottom"], (width, main, side)
            assert second["top"] >= first["bottom"], (width, first, second)
            continue
        assert side["left"] >= main["right"] and side["top"] < main["bottom"], (width, main, side)
        assert second["left"] >= first["right"], (width, first, second)
        assert abs(second["top"] - first["top"]) < 2, (width, first, second)
