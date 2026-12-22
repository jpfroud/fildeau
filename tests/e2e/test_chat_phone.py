"""Groupes de discussion au téléphone et au bureau : constats de la recette finale (R53, R40).

Mesures dans la page, au doigt (« pointer: coarse ») et à toutes les largeurs des téléphones :
chaque lien et chaque bouton de l'en-tête répond seul sur toute sa surface. Même serveur et mêmes
comptes fictifs que tests/e2e/test_chat.py ; les personnes et les fichiers sont inventés.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.test_chat import (
    BASE_URL,
    TECHNICIAN,
    WATCH_CSP,
    _browser,
    _label,
    _login,
    _no_csp_violation,
    _no_horizontal_scroll,
    _send,
    _token,
)

pytestmark = pytest.mark.e2e

PHONES = (320, 360, 375, 390, 402, 412, 440)
TABLETS = (820, 1024, 1180)

# Surface de chaque lien et bouton de l'en-tête, point par point : l'élément touché doit être ce
# lien ou ce bouton, jamais son voisin (R53-1). Rend ce qui ne va pas : (nom, point, nom touché)
# ou (nom, hauteur) quand la zone fait moins de 44 px.
HEAD_TARGETS = """() => {
  const name = (el) => (el ? el.textContent.trim().replace(/\\s+/g, ' ').slice(0, 40) : 'rien');
  const problems = [];
  for (const el of document.querySelectorAll('.chat-head :is(a, button)')) {
    const box = el.getBoundingClientRect();
    if (box.height < 43.95 || box.width < 43.95) {
      problems.push([name(el), Math.round(box.width), Math.round(box.height)]);
    }
    let wrong = null;
    // À un pixel du bord : le navigateur arrondit les boîtes au pixel, la limite entre deux voisins
    // n'est à personne.
    for (let y = box.top + 1; y <= box.bottom - 1 && !wrong; y += 1) {
      for (let x = box.left + 1; x <= box.right - 1; x += 3) {
        const found = document.elementFromPoint(x, y);
        const target = found ? found.closest('a, button') : null;
        // Un coin arrondi laisse voir la carte : ce n'est pas un voisin.
        if (target && target !== el) {
          wrong = [name(el), Math.round(y - box.top), name(target)];
          break;
        }
      }
    }
    if (wrong) problems.push(wrong);
  }
  return problems;
}"""


@contextmanager
def _touch(browser: Browser, username: str, *, width=440, height=956) -> Iterator[Page]:
    """Un téléphone : écran tactile (« pointer: coarse »), avec sa propre session ; une erreur du
    script de la page fait échouer l'essai."""
    errors = []
    context = browser.new_context(
        viewport={"width": width, "height": height},
        has_touch=True,
        is_mobile=True,
        locale="fr-CH",
        timezone_id="Europe/Zurich",
    )
    context.add_init_script(WATCH_CSP)
    try:
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        _login(page, username)
        yield page
        assert not errors, errors
    finally:
        context.close()


def _group(page: Page, name: str, *members: str) -> str:
    """« Nouveau groupe » ; un groupe de chantier montre son nom, son numéro à part (R-6)."""
    page.goto(f"{BASE_URL}/discussions/nouveau/")
    page.get_by_label(_label("Nom du groupe")).fill(name)
    for member in members:
        page.get_by_label(member, exact=True).check()
    page.get_by_role("button", name="Créer le groupe").click()
    shown = name.split(" · ")[-1]
    expect(page.get_by_role("heading", name=shown, exact=True)).to_be_visible()
    return page.url


# Aperçus des photos choisies, dans l'ordre : dessinés (« data: », la CSP n'admet pas « blob: ») et
# de quelle couleur, au milieu ; [] tant que l'un d'eux n'est pas là.
# Messages envoyés l'un après l'autre par l'adresse du formulaire de la page, sans passer par le
# champ : une longue conversation en quelques secondes.
POST = """async (texts) => {
  const form = document.querySelector('[data-compose]');
  for (const text of texts) {
    const data = new FormData();
    data.append('csrfmiddlewaretoken', form.querySelector('[name=csrfmiddlewaretoken]').value);
    data.append('token', crypto.randomUUID());
    data.append('apres', '0');
    data.append('text', text);
    const headers = {Accept: 'application/json'};
    const answer = await fetch(form.action, {method: 'POST', body: data, headers});
    if (!answer.ok) throw new Error(answer.status);
  }
}"""


def _post(page: Page, url: str, first: int, last: int) -> None:
    page.goto(url)
    page.evaluate(
        POST, [f"Message {index} sur la salle de bains." for index in range(first, last + 1)]
    )


def _message(page: Page, index: int):
    return page.locator(".chat-msg", has_text=f"Message {index} sur la salle de bains.")


def _members_shown(page: Page, text: str) -> None:
    """Les données fictives n'ont que trois comptes : le nombre de membres est écrit à la main."""
    link = page.locator(".chat-head a:not(.back)")
    link.evaluate("(link, text) => link.textContent = text", text)


def test_each_control_of_the_head_answers_alone(browser: Browser):
    """R53-1 (bloquant) : de 360 à 412 px, « Couper les notifications » passait à la ligne sous
    « 3 membres » et sa zone de toucher le recouvrait ; toucher « 3 membres » coupait les
    notifications sans le dire. Sur toute la surface de chaque lien et bouton de l'en-tête, c'est
    lui qui répond : groupe de chantier ou nom de 60 caractères, 2 ou 12 membres, notifications
    coupées ou non, du plus petit téléphone à la tablette couchée."""
    token = _token()[:7]
    long_name = f"Rénovation des colonnes montantes, immeubles du Parc {token}"
    assert len(long_name) == 60
    names = (long_name, f"CH-2026-903 · Résidence du Préau, bâtiment nord {token}")
    with _browser(browser, "bureau.demo") as office:
        urls = [_group(office, name, TECHNICIAN) for name in names]
    with _touch(browser, "technicien.demo") as phone:
        found = []
        for url in urls:
            phone.goto(url)
            for now in ("Couper", "Rétablir"):
                button = phone.get_by_role("button", name=f"{now} les notifications de ce groupe")
                expect(button).to_be_visible()
                for people in ("2 membres", "12 membres"):
                    _members_shown(phone, people)
                    for width in (*PHONES, *TABLETS):
                        phone.set_viewport_size({"width": width, "height": 900})
                        problems = phone.evaluate(HEAD_TARGETS)
                        if problems:
                            found.append((width, now, people, problems))
                        assert _no_horizontal_scroll(phone), f"{url} à {width} px"
                button.tap()
            expect(phone.get_by_role("button", name=re.compile("^Couper les"))).to_be_visible()
        assert not found, "\n".join(map(str, found))

        # Le geste du constat : toucher le bas de « 2 membres » ouvre la liste, rien d'autre.
        phone.set_viewport_size({"width": 360, "height": 780})
        phone.goto(urls[1])
        phone.evaluate("window.scrollTo(0, 0)")
        box = phone.locator(".chat-head a:not(.back)").bounding_box()
        assert box
        phone.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] - 3)
        expect(phone).to_have_url(f"{urls[1]}membres/")
        phone.goto(urls[1])
        expect(phone.get_by_role("button", name=re.compile("^Couper les"))).to_be_visible()
        _no_csp_violation(phone)


def test_muting_stays_where_one_is_and_shows_it(browser: Browser):
    """R53-2 : au téléphone, « Couper les notifications » rechargeait la page, qui redescendait au
    dernier message ; la phrase et le bouton changé restaient hors de l'écran. On reste où l'on
    est : le bouton change et la phrase se lit, sans recharger ; un échec se dit au même endroit.
    Au bureau, le message qu'on lit au milieu de la conversation ne bouge pas."""
    with _browser(browser, "bureau.demo") as office:
        url = _group(office, f"Coupure {_token()}", TECHNICIAN)
        for index in range(1, 13):
            _send(office, f"Message {index} pour une longue conversation.")
    with _touch(browser, "technicien.demo") as phone:
        phone.goto(url)
        phone.evaluate("window.scrollTo(0, 0)")
        phone.evaluate("window.sameDocument = true")
        button = phone.locator(".chat-mute button")
        steps = (
            ("Rétablir", "Notifications coupées pour ce groupe"),
            ("Couper", "Notifications de ce groupe rétablies."),
        )
        for word, said in steps:
            button.tap()
            expect(button).to_have_text(f"{word} les notifications de ce groupe")
            expect(phone.locator("main").get_by_text(said).first).to_be_in_viewport()
            expect(button).to_be_in_viewport()
            assert phone.evaluate("window.scrollY") == 0
            assert phone.evaluate("window.sameDocument === true")
        phone.route(
            "**/discussions/*/notifications/", lambda route: route.fulfill(status=500, body="panne")
        )
        button.tap()
        failed = phone.locator("main").get_by_text("Le changement n'a pas abouti : réessayez.")
        expect(failed.first).to_be_in_viewport()
        expect(button).to_have_text("Couper les notifications de ce groupe")
        phone.unroute("**/discussions/*/notifications/")
        button.tap()
        expect(button).to_have_text("Rétablir les notifications de ce groupe")
        phone.reload()  # bien enregistré ; et aucun message en retard sur la page suivante
        expect(button).to_have_text("Rétablir les notifications de ce groupe")
        expect(phone.locator(".messages")).to_have_count(0)
        _no_csp_violation(phone)

    with _browser(browser, "bureau.demo", viewport={"width": 1280, "height": 600}) as office:
        office.goto(url)
        office.evaluate("window.scrollBy(0, -200)")
        read = office.locator(".chat-msg", has_text="Message 9 pour")
        button = office.locator(".chat-mute button")
        before, place = read.bounding_box(), button.bounding_box()
        assert place
        # À la souris, sans « click() » : Playwright ferait défiler la page jusqu'au bouton collé.
        office.mouse.click(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
        expect(button).to_have_text("Rétablir les notifications de ce groupe")
        after = read.bounding_box()
        assert before and after and abs(before["y"] - after["y"]) <= 1, (before, after)
        _no_csp_violation(office)


# Place du champ d'écriture, du dernier message et des onglets (R53-5).
# Le clavier de Safari : posé sur la page, qui garde sa hauteur ; seul « visualViewport » le dit.
# Compte les défilements demandés par la page (``window.moves``).
# Bulles atteintes par un point de l'écran, du haut jusqu'au bas de l'en-tête et sur toute la
# largeur de la conversation (R53-4).
