"""Groupes de discussion au téléphone et au bureau : constats de la recette finale (R53, R40).

Mesures dans la page, au doigt (« pointer: coarse ») et à toutes les largeurs des téléphones :
chaque lien et chaque bouton de l'en-tête répond seul sur toute sa surface. Même serveur et mêmes
comptes fictifs que tests/e2e/test_chat.py ; les personnes et les fichiers sont inventés.
"""

import io
import re
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from PIL import Image
from playwright.sync_api import Browser, Page, expect

from tests.e2e.test_chat import (
    ATTACH,
    BASE_URL,
    TECHNICIAN,
    WATCH_CSP,
    _accessible,
    _browser,
    _compose,
    _label,
    _login,
    _no_csp_violation,
    _no_horizontal_scroll,
    _send,
    _token,
    _until,
)
from tests.e2e.test_phone_targets import MEASURE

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


def _photo(name: str, colour: str) -> dict:
    """Photo unie, fabriquée ici : sa couleur dit laquelle est à l'écran."""
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 900), colour).save(buffer, format="JPEG")
    return {"name": name, "mimeType": "image/jpeg", "buffer": buffer.getvalue()}


# Aperçus des photos choisies, dans l'ordre : dessinés (« data: », la CSP n'admet pas « blob: ») et
# de quelle couleur, au milieu ; [] tant que l'un d'eux n'est pas là.
PREVIEWS = """() => {
  const images = [...document.querySelectorAll('.chat-chosen-file img')];
  if (images.some((image) => !image.complete || !image.naturalWidth)) return [];
  return images.map((image) => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const middle = image.naturalWidth / 2;
    canvas.getContext('2d').drawImage(image, middle, middle, 1, 1, 0, 0, 1, 1);
    const [red, green, blue] = canvas.getContext('2d').getImageData(0, 0, 1, 1).data;
    return red > 150 ? 'rouge' : green > 100 ? 'vert' : blue > 150 ? 'bleu' : 'noir';
  });
}"""
CHOSEN = "[...document.querySelector('.chat-compose input[type=file]').files].map((f) => f.name)"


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


def _screen(page: Page, state: str) -> None:
    """L'écran du téléphone s'éteint (« hidden ») ou se rallume (« visible »)."""
    page.evaluate(
        """(state) => {
          const get = () => state;
          Object.defineProperty(document, 'visibilityState', {configurable: true, get});
          document.dispatchEvent(new Event('visibilitychange'));
        }""",
        state,
    )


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


def test_each_chosen_photo_is_seen_and_removed_alone(browser: Browser):
    """R53-3 : une photo choisie ne se lisait que par son nom (« image.jpg » sur un iPhone) et
    « Retirer » enlevait tout. Chacune se voit avant l'envoi, avec sa croix de 44 px qui dit son
    nom ; le texte et les autres photos restent. Choisir encore ajoute (une photo après l'autre, à
    l'appareil du téléphone). Le clavier y arrive ; le groupe ne reçoit que ce qui reste."""
    with _browser(browser, "bureau.demo") as office:
        url = _group(office, f"Aperçu {_token()}", TECHNICIAN)
    with _touch(browser, "technicien.demo", width=360, height=780) as phone:
        phone.goto(url)
        _compose(phone).fill("Voici les vannes.")
        field = phone.get_by_label(_label(ATTACH))
        field.set_input_files(
            [
                _photo("photo-1.jpg", "red"),
                _photo("photo-2.jpg", "green"),
                _photo("photo-3.jpg", "blue"),
            ]
        )
        chosen = phone.locator("[data-chosen]")
        expect(chosen.get_by_text("3 fichiers joints", exact=True)).to_be_visible()
        _until(phone, lambda: phone.evaluate(PREVIEWS) == ["rouge", "vert", "bleu"])
        for index in (1, 2, 3):
            box = chosen.get_by_role("button", name=f"Retirer photo-{index}.jpg").bounding_box()
            assert box and box["width"] >= 44 and box["height"] >= 44, box
        _accessible(phone)

        chosen.get_by_role("button", name="Retirer photo-2.jpg").tap()
        assert phone.evaluate(PREVIEWS) == ["rouge", "bleu"]
        assert phone.evaluate(CHOSEN) == ["photo-1.jpg", "photo-3.jpg"]
        expect(_compose(phone)).to_have_value("Voici les vannes.")
        expect(chosen.get_by_role("button", name="Retirer photo-3.jpg")).to_be_focused()

        # Une photo de plus, par le trombone : elle s'ajoute aux autres. Deux du même nom, comme
        # sur un iPhone, disent leur rang.
        with phone.expect_file_chooser() as opened:
            phone.locator(".chat-attach").tap()
        opened.value.set_files(_photo("photo-1.jpg", "green"))
        _until(phone, lambda: phone.evaluate(PREVIEWS) == ["rouge", "bleu", "vert"])
        expect(chosen.get_by_role("button", name="Retirer photo-1.jpg (1)")).to_be_visible()
        last = chosen.get_by_role("button", name="Retirer photo-1.jpg (3)")
        last.focus()
        phone.keyboard.press("Enter")
        assert phone.evaluate(PREVIEWS) == ["rouge", "bleu"]
        assert _no_horizontal_scroll(phone)

        send = phone.get_by_role("button", name="Envoyer", exact=True)
        expect(send).to_be_enabled(timeout=15_000)
        send.tap()
        mine = phone.locator(".chat-msg--mine", has_text="Voici les vannes.")
        expect(mine.locator(".chat-photo img")).to_have_count(2)
        expect(chosen).to_be_hidden()
        assert phone.evaluate(CHOSEN) == []
        _no_csp_violation(phone)


def test_ten_chosen_files_fit_the_smallest_phone(browser: Browser):
    """R53-3 : dix fichiers, le plus grand nombre, défilent sur une seule rangée à 320 px sans
    faire déborder la page ; un PDF au nom long et une vidéo se lisent par leur nom."""
    with _browser(browser, "bureau.demo") as office:
        url = _group(office, f"Dix {_token()}")
        photos = [_photo(f"photo-{index}.jpg", "blue") for index in range(1, 9)]
        long_name = f"Plan des colonnes montantes W{'m' * 29} indice C.pdf"
        others = [
            {"name": long_name, "mimeType": "application/pdf", "buffer": b"%PDF-1.4"},
            {"name": "IMG_4512.mp4", "mimeType": "video/mp4", "buffer": b"video"},
        ]
        office.set_viewport_size({"width": 320, "height": 640})
        office.goto(url)
        office.get_by_label(_label(ATTACH)).set_input_files([*photos, *others])
        chosen = office.locator("[data-chosen]")
        expect(chosen.get_by_text("10 fichiers joints", exact=True)).to_be_visible()
        expect(chosen.locator("li")).to_have_count(10)
        assert _no_horizontal_scroll(office)
        height = chosen.bounding_box()
        assert height and height["height"] < 130, height
        document = chosen.locator("li", has_text="indice C.pdf")
        document.scroll_into_view_if_needed()
        expect(document).to_be_in_viewport()
        expect(document).to_contain_text("PDF")
        expect(chosen.locator("li", has_text="IMG_4512.mp4")).to_contain_text("Vidéo")
        remove = document.get_by_role("button", name=f"Retirer {long_name}")
        box, tile = remove.bounding_box(), document.bounding_box()
        assert box and tile and box["x"] + box["width"] <= tile["x"] + tile["width"] + 1
        _no_csp_violation(office)


def test_one_arrives_at_the_first_unread_message(browser: Browser):
    """R40-2 : dix non-lus ouvraient tout en bas, sans dire où ils commençaient. On arrive au
    premier, sous la ligne « Nouveaux messages » ; tout lu, au dernier, comme avant ; une
    conversation courte garde son en-tête à l'écran. Au retour sur une page restée ouverte
    (téléphone verrouillé), pareil ; page visible, les messages arrivent en bas, comme avant."""
    with (
        _browser(browser, "bureau.demo") as office,
        _touch(browser, "technicien.demo", width=390, height=844) as phone,
    ):
        url = _group(office, f"Non lus {_token()}", TECHNICIAN)
        _post(office, url, 1, 2)
        phone.goto(url)
        line = phone.locator(".chat-new")
        expect(line).to_have_text("Nouveaux messages")
        assert phone.evaluate("window.scrollY") == 0  # courte : tout est à l'écran
        _post(office, url, 3, 25)
        phone.goto(url)
        phone.goto(url)  # tout est lu
        expect(line).to_have_count(0)
        expect(_message(phone, 25)).to_be_in_viewport()

        _post(office, url, 26, 40)
        phone.goto(url)
        expect(line).to_have_count(1)
        top, first = line.bounding_box(), _message(phone, 26).bounding_box()
        assert top and first and 0 <= top["y"] <= 40, top
        assert 0 <= first["y"] - (top["y"] + top["height"]) <= 24, (top, first)
        # Le bas vide du message d'avant peut dépasser d'un ou deux pixels, au-dessus de la ligne.
        expect(_message(phone, 25)).not_to_be_in_viewport(ratio=0.05)
        expect(_message(phone, 40)).not_to_be_in_viewport()

        # Téléphone verrouillé, tout en bas ; quinze messages plus tard, il est rallumé.
        phone.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        _screen(phone, "hidden")
        _post(office, url, 41, 55)
        _screen(phone, "visible")
        expect(_message(phone, 55)).to_be_attached()
        expect(line).to_have_count(1)
        top, first = line.bounding_box(), _message(phone, 41).bounding_box()
        assert top and first and 0 <= top["y"] <= 40, top
        assert 0 <= first["y"] - (top["y"] + top["height"]) <= 24, (top, first)
        _no_csp_violation(phone)

        # Plus de cinquante non-lus : la ligne remonte avec les messages précédents.
        _post(office, url, 56, 115)
        phone.goto(url)
        expect(_message(phone, 66)).to_be_in_viewport()
        phone.get_by_role("link", name="Messages précédents").tap()
        expect(_message(phone, 56)).to_be_attached()
        expect(line).to_have_count(1)
        order = "(line) => line.nextElementSibling.textContent"
        assert "Message 56 sur" in line.evaluate(order)

    with _browser(browser, "bureau.demo", viewport={"width": 1280, "height": 600}) as office:
        # Au bureau, l'en-tête reste en haut : la ligne s'arrête sous lui.
        with _touch(browser, "technicien.demo") as phone:
            phone.goto(url)
            phone.evaluate(
                POST, [f"Message {index} sur la salle de bains." for index in range(116, 131)]
            )
        office.goto(url)
        head, top = (
            office.locator(".chat-head").bounding_box(),
            office.locator(".chat-new").bounding_box(),
        )
        assert head and top and 0 <= top["y"] - (head["y"] + head["height"]) <= 40, (head, top)
        _no_csp_violation(office)


# Place du champ d'écriture, du dernier message et des onglets (R53-5).
FIELD = """() => {
  const field = document.querySelector('.chat-compose').getBoundingClientRect();
  const newest = document.querySelector('[data-messages]').lastElementChild;
  const tabs = document.querySelector('.tabbar');
  return {
    below: Math.round(window.innerHeight - field.bottom),
    hidden: Math.round(newest.getBoundingClientRect().bottom - field.top),
    tabs: tabs.checkVisibility()
      ? Math.round(tabs.getBoundingClientRect().top - field.bottom) : null,
  };
}"""


# Le clavier de Safari : posé sur la page, qui garde sa hauteur ; seul « visualViewport » le dit.
# Compte les défilements demandés par la page (``window.moves``).
KEYBOARD = """(height) => {
  if (window.moves === undefined) {
    const scroll = window.scrollTo.bind(window);
    window.scrollTo = (...where) => { window.moves += 1; scroll(...where); };
  }
  window.moves = 0;
  Object.defineProperty(window.visualViewport, 'height', {configurable: true, value: height});
  window.visualViewport.dispatchEvent(new Event('resize'));
}"""


def test_the_field_rests_on_the_keyboard(browser: Browser):
    """R53-5 : clavier ouvert, 73 px restaient vides entre le champ et le clavier, à la place des
    onglets. Pendant qu'on écrit, le champ touche le bas de l'écran, que le clavier réduise la
    fenêtre (440 × 560) ou qu'il la recouvre (Safari : la page garde sa hauteur) ; le dernier
    message reste au-dessus de lui, même quand il grandit ; « Envoyer » répond au premier toucher ;
    puis les onglets reviennent sous le champ. À la souris, dans une fenêtre étroite, au premier
    clic aussi."""
    with _browser(browser, "bureau.demo", viewport={"width": 440, "height": 700}) as office:
        url = _group(office, f"Clavier {_token()}", TECHNICIAN)
        _post(office, url, 1, 20)
        office.goto(url)
        _compose(office).click()
        _compose(office).fill("Fenêtre étroite, à la souris.")
        send = office.get_by_role("button", name="Envoyer", exact=True).bounding_box()
        assert send
        office.mouse.move(send["x"] + 24, send["y"] + 24)
        office.mouse.down()
        # Bouton de la souris encore enfoncé : la page a eu le temps de bouger, et ne bouge pas.
        office.evaluate(
            "() => new Promise((done) => setTimeout(() => requestAnimationFrame(done)))"
        )
        office.mouse.up()
        sent = office.locator(".chat-msg--mine", has_text="Fenêtre étroite, à la souris.")
        expect(sent).to_be_visible()
        _until(office, lambda: office.evaluate(FIELD)["tabs"] in (0, 1, -1))
    with _touch(browser, "technicien.demo") as phone:
        phone.goto(url)
        phone.goto(url)  # tout est lu : au dernier message
        for height, text in ((956, "Clavier par-dessus."), (560, "Fenêtre réduite.")):
            _compose(phone).tap()
            phone.set_viewport_size({"width": 440, "height": height})
            _until(phone, lambda: phone.evaluate(FIELD)["hidden"] <= 1)
            seen = phone.evaluate(FIELD)
            assert abs(seen["below"]) <= 1 and seen["tabs"] is None, seen
            _compose(phone).fill(f"{text}\nDeuxième ligne.\nTroisième ligne.")
            _until(phone, lambda: phone.evaluate(FIELD)["hidden"] <= 1)
            phone.get_by_role("button", name="Envoyer", exact=True).tap()
            expect(phone.locator(".chat-msg--mine", has_text=text)).to_be_visible()
            expect(phone.locator(".tabbar")).to_be_visible()
            phone.set_viewport_size({"width": 440, "height": 956})
            phone.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            seen = phone.evaluate(FIELD)
            assert abs(seen["tabs"]) <= 1 and seen["hidden"] <= 1, seen
        # Une photo choisie : sa case prend 90 px au-dessus du champ, jamais sur le dernier message.
        files = phone.get_by_label(_label(ATTACH))
        files.set_input_files([_photo("vanne.jpg", "blue")])
        expect(phone.locator(".chat-chosen-file img")).to_be_visible()
        _until(phone, lambda: phone.evaluate(FIELD)["hidden"] <= 1)
        files.set_input_files([])
        expect(phone.locator(".chat-chosen-file")).to_have_count(0)
        # Clavier de Safari : il fait glisser la page lui-même ; un défilement de plus cacherait le
        # champ derrière lui. Le dernier message revient au-dessus du champ quand il se ferme.
        _compose(phone).tap()
        phone.evaluate(KEYBOARD, 560)
        _compose(phone).fill("Une ligne.\nDeux lignes.\nTrois lignes.")
        phone.touchscreen.tap(4, 300)
        expect(phone.locator(".tabbar")).to_be_visible()
        phone.evaluate("() => new Promise((done) => setTimeout(() => requestAnimationFrame(done)))")
        assert phone.evaluate("window.moves") == 0 and phone.evaluate(FIELD)["hidden"] > 40
        phone.evaluate(KEYBOARD, 956)
        _until(phone, lambda: phone.evaluate(FIELD)["hidden"] <= 1)
        _no_csp_violation(phone)


# Bulles atteintes par un point de l'écran, du haut jusqu'au bas de l'en-tête et sur toute la
# largeur de la conversation (R53-4).
ABOVE = """() => {
  const thread = document.querySelector('.chat-thread').getBoundingClientRect();
  const head = document.querySelector('.chat-head').getBoundingClientRect();
  const seen = [];
  for (let y = 0; y <= head.bottom; y += 3) {
    for (let x = thread.left; x < thread.right; x += 6) {
      const found = document.elementFromPoint(x, y);
      if (found && found.closest('.chat-messages')) seen.push([Math.round(x), Math.round(y)]);
    }
  }
  return seen.slice(0, 5);
}"""


def test_no_bubble_passes_beside_or_above_the_head(browser: Browser):
    """R53-4 : en lisant au bureau, l'en-tête s'arrêtait 100 à 200 px avant les messages ; les
    bulles bleues passaient à sa droite et au-dessus de lui. L'en-tête est sur un fond plein, de
    toute la largeur de la conversation, avec la cloche et le compte à sa droite ; rien ne se lit
    non plus sous le champ d'écriture."""
    with _browser(browser, "bureau.demo") as office:
        url = _group(office, f"Fond {_token()}")  # personne d'autre : rien à lire pour personne
        _post(office, url, 1, 30)
        for width, height in ((1024, 768), (1180, 820), (1280, 800), (1440, 900)):
            office.set_viewport_size({"width": width, "height": height})
            office.goto(url)
            for step in range(4):
                office.evaluate(f"window.scrollBy(0, -{120 + 7 * step})")
                assert office.evaluate(ABOVE) == [], f"{width} × {height}, pas {step}"
            expect(office.locator(".topbar .bell")).to_be_in_viewport()
            expect(office.locator(".topbar .account-chip")).to_be_in_viewport()
            field = office.locator(".chat-compose").bounding_box()
            assert field
            under = {
                "x": field["x"],
                "y": field["y"] + field["height"] + 1,
                "width": field["width"],
                "height": height - field["y"] - field["height"] - 1,
            }
            strip = Image.open(io.BytesIO(office.screenshot(clip=under))).convert("L")
            assert strip.getextrema()[1] < 30, f"{width} × {height} : une bulle sous le champ"
        _no_csp_violation(office)


def test_every_control_of_the_groups_reaches_44_px(browser: Browser):
    """R53-6 : « ••• » faisait 32 px, « Retirer » 36 à 40 px. Au doigt, chaque lien, bouton et case
    des groupes fait 44 px de haut au moins, sans recouvrir son voisin : la liste, une conversation
    (ses messages et ceux des autres, une photo, un PDF, un pouce), les membres, un nouveau groupe ;
    du plus petit téléphone à la tablette."""
    name = f"Cibles {_token()}"
    pdf = {
        "name": "Plan des colonnes montantes, sous-sol et rez, indice C.pdf",
        "mimeType": "application/pdf",
        "buffer": b"%PDF-1.4\n%%EOF\n",
    }
    with _touch(browser, "technicien.demo") as phone, _browser(browser, "bureau.demo") as office:
        url = _group(office, name, TECHNICIAN)
        office.get_by_label(_label(ATTACH)).set_input_files([_photo("nourrice.jpg", "red"), pdf])
        _send(office, "Voici la nourrice et le plan.")
        phone.goto(url)
        phone.locator(".chat-thumb").first.tap()
        expect(phone.locator('.chat-thumb[aria-pressed="true"]')).to_be_visible()
        phone.get_by_label(_label(ATTACH)).set_input_files([_photo("vanne.jpg", "blue"), pdf])
        _send(phone, "Vu, je passe demain.")
        phone.locator(".chat-actions > summary").tap()
        expect(phone.locator(".chat-actions[open]")).to_be_visible()
        office.goto(url)
        for width in (320, 440, 820):
            phone.set_viewport_size({"width": width, "height": 900})
            for path in ("", "membres/", "../"):
                if path or width != 320:  # à 320 px, le menu « ••• » est ouvert
                    phone.goto(f"{url}{path}")
                found = phone.evaluate(MEASURE)
                assert found["count"] and not found["small"], (width, path, found["small"])
                assert not found["overlaps"], (width, path, found["overlaps"])
        _no_csp_violation(phone)
    with _touch(browser, "bureau.demo") as phone:
        for width in (320, 440, 820):
            phone.set_viewport_size({"width": width, "height": 900})
            for path in (f"{url}membres/", f"{BASE_URL}/discussions/nouveau/"):
                phone.goto(path)
                found = phone.evaluate(MEASURE)
                assert found["count"] and not found["small"], (width, path, found["small"])
                assert not found["overlaps"], (width, path, found["overlaps"])


def test_a_refused_new_name_is_read_on_its_card(browser: Browser):
    """D-710 : la Direction renomme pendant que le Bureau écrit un autre nom au téléphone. Le refus
    se lit sur la carte du nom, sous toute la liste des personnes, et non en haut de la page ; la
    saisie est là. Enregistré, « Groupe renommé. » se lit en haut."""
    token = _token()
    with (
        _touch(browser, "bureau.demo") as phone,
        _browser(browser, "direction.demo") as boss,
    ):
        url = f"{_group(phone, f'Noms {token}')}membres/"
        for page in (phone, boss):
            page.goto(url)
        for page, name in ((boss, f"Direction {token}"), (phone, f"Bureau {token}")):
            page.get_by_label(_label("Nom du groupe")).fill(name)
            page.get_by_role("button", name="Enregistrer", exact=True).click()
        expect(boss.get_by_text("Groupe renommé.")).to_be_in_viewport()
        refusal = phone.get_by_role("alert").filter(has_text="Cette page a changé")
        expect(refusal).to_be_in_viewport()
        expect(phone.get_by_label(_label("Nom du groupe"))).to_have_value(f"Bureau {token}")
        assert _no_horizontal_scroll(phone)
        refusal.get_by_role("link", name="Ouvrir la dernière version").click()
        expect(phone.get_by_label(_label("Nom du groupe"))).to_have_value(f"Direction {token}")
        phone.get_by_label(_label("Nom du groupe")).fill(f"Bureau {token}")
        phone.get_by_role("button", name="Enregistrer", exact=True).tap()
        expect(phone.get_by_text("Groupe renommé.")).to_be_in_viewport()
        _no_csp_violation(phone)
