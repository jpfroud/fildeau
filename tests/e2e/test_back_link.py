"""« ‹ » revient à la liste d'où l'on vient, avec sa recherche, sa page et sa hauteur (liste C2,
R45-8, R22-7, D-669)."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, _login, _new_request
from tests.e2e.test_stabilisation import _token

pytestmark = pytest.mark.e2e


def test_back_returns_to_the_list_one_came_from(page: Page):
    _login(page, "bureau.demo")
    token = _token()
    number = _new_request(page, token)
    page.goto(f"{BASE_URL}/suivi/?q={token}")
    page.locator("main").get_by_role("link", name=re.compile(re.escape(number))).first.click()
    expect(page).to_have_url(re.compile(re.escape(number)))
    page.locator("a.back").first.click()
    expect(page).to_have_url(re.compile(rf"/suivi/\?q={token}$"))
    # Le retour du navigateur : la liste revient telle qu'elle était, à la même hauteur.
    kind = page.evaluate("performance.getEntriesByType('navigation')[0].type")
    assert kind == "back_forward"
