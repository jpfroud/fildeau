"""Socle des formulaires et de l'en-tête (lot L2 : D-364 à D-368).

Au téléphone (390 × 844) et au bureau (1280 × 800) :

- un seul gabarit de champ (D-364) : libellé sans deux-points, « (facultatif) » après le libellé,
  puis le champ, son aide et ses erreurs dessous ; choix groupés : le message d'une saisie refusée
  puis l'aide sous le titre du groupe, avant les choix (D-609) ; case à cocher à gauche de son
  texte ;
- un seul en-tête (D-365) : bouton carré « ‹ », icône de la rubrique, titre ; plus aucun lien
  « ← », y compris sur les pages qui n'avaient pas de retour ;
- le bouton principal en pilule (D-366) : pleine largeur au téléphone, largeur naturelle au bureau ;
- fichiers et photos (D-367) : une grande tuile au lieu du bouton du navigateur, qui dit ce qui est
  choisi ;
- le formulaire dans une carte, jamais de cadre dans un cadre, et un champ qui ne sert pas reste
  caché (D-368) ; dès 1280 px, une demande se remplit sur deux colonnes.

Boîtes lues dans le navigateur, avec les polices de la CI. Même serveur et mêmes comptes fictifs
que tests/e2e/test_access.py ; rien n'est enregistré, sauf la demande à planifier du dernier essai.
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_documents import _pdf
from tests.e2e.test_planning import BASE_URL, VIEWPORTS, _login, _new_request
from tests.e2e.test_search import _token

pytestmark = pytest.mark.e2e

# Libellés, légendes et aides du formulaire principal, dans l'ordre du code, avec leur boîte.
FIELDS = """() => {
  const form = document.querySelector('main form[method="post"]:not(.actions)');
  const box = (el) => el.getBoundingClientRect();
  const follows = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const out = {colons: [], helps: [], errors: []};
  for (const el of form.querySelectorAll('label, legend')) {
    const text = el.innerText.replace(/\\s+/g, ' ').trim();
    if (/:\\s*$/.test(text)) out.colons.push(text);
  }
  for (const help of form.querySelectorAll('.field .helptext')) {
    const field = help.closest('.field');
    // Choix groupés (gabarit de D-364) : l'aide suit le titre du groupe, avant les choix.
    const group = help.parentElement.matches('fieldset')
      && help.parentElement.querySelector(':scope > legend');
    const control = group || field.querySelector(
      'input:not([type=hidden]), select, textarea, .file-tile');
    if (!control || help.closest('fieldset') && !control.closest('fieldset')) continue;
    const top = (control.closest('.file-tile') || control);
    out.helps.push({help: help.innerText.trim().slice(0, 40), after: follows(control, help),
                    gap: Math.round(box(help).top - box(top).bottom)});
  }
  for (const list of form.querySelectorAll('.field .errorlist')) {
    const field = list.closest('.field');
    // Choix groupés (D-609) : le message suit le titre du groupe, avant les choix.
    const group = list.parentElement.matches('fieldset')
      && list.parentElement.querySelector(':scope > legend');
    const control = group || field.querySelector(
      'input:not([type=hidden]):not([type=file]), select, textarea, .file-tile');
    if (control) out.errors.push({after: follows(control, list),
                                  below: box(list).top >= box(control).bottom - 1});
  }
  const style = getComputedStyle(form);
  const frame = '.card, section, dl.details, fieldset.section, div.section';
  out.card = {border: parseFloat(style.borderTopWidth), background: style.backgroundColor,
              image: style.backgroundImage,
              framed: !!form.parentElement.closest(frame),
              width: Math.round(box(form).width)};
  out.sideways = document.documentElement.scrollWidth - window.innerWidth;
  return out;
}"""

# En-tête de la page : bouton de retour, icône du titre, liens « ← » restants.
HEAD = """() => {
  const head = document.querySelector('main .page-head');
  const back = head && head.querySelector(':scope > a.back');
  const title = document.querySelector('main h1');
  const r = back ? back.getBoundingClientRect() : null;
  const icon = getComputedStyle(title, '::before');
  const size = icon.content !== 'none' ? Math.round(parseFloat(icon.width) || 0) : 0;
  const links = [...document.querySelectorAll('main a')].map((a) => a.innerText.trim());
  return {
    back: r ? {width: Math.round(r.width), height: Math.round(r.height)} : null,
    icon: size,
    title: title.innerText.trim(),
    arrows: links.filter((t) => t.startsWith('←')),
  };
}"""


def _primary(page: Page, name: str) -> dict:
    """Bouton principal : classe, largeur, largeur de son formulaire (intérieur de la carte)."""
    button = page.locator("main form").get_by_role("button", name=name, exact=True)
    return button.evaluate(
        """(b) => { const f = b.closest('form'); const s = getComputedStyle(f);
        const inner = f.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
        const width = Math.round(b.getBoundingClientRect().width);
        return {cta: b.classList.contains('cta'), width, inner: Math.round(inner)}; }"""
    )


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_one_field_template_tile_and_card(page: Page, screen: str):
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/documents/ajouter/")
    expect(page.get_by_role("heading", name="Ajouter un document")).to_be_visible()

    fields = page.evaluate(FIELDS)
    assert fields["sideways"] <= 0, fields
    assert not fields["colons"], fields["colons"]  # « Libellé », jamais « Libellé : »
    assert fields["helps"] and all(h["after"] and h["gap"] >= 0 for h in fields["helps"]), fields
    # La carte : le formulaire lui-même, sans cadre autour (D-368) ; son fond est le dégradé des
    # cartes (--card), une image de fond pour le navigateur.
    card = fields["card"]
    assert card["border"] >= 1, card
    assert card["image"] != "none" or card["background"] not in ("rgba(0, 0, 0, 0)", "transparent")
    assert not card["framed"], card
    if screen == "bureau":
        assert card["width"] <= 46 * 16 + 1, card  # 46 rem, carte comprise

    # « (facultatif) » invariable après le libellé (D-364).
    optional = page.locator("main form label", has_text="Titre").locator(".optional")
    expect(optional).to_have_text("(facultatif)")

    # Case à cocher à gauche de son texte, sur la même ligne.
    box = page.get_by_label("Contient des prix").bounding_box()
    text = page.locator("main form label", has_text="Contient des prix").bounding_box()
    assert box and text and box["x"] + box["width"] <= text["x"] + 1
    assert abs((box["y"] + box["height"] / 2) - (text["y"] + text["height"] / 2)) <= 6

    # La recherche de « Rattaché à » : seulement avec son rond (D-368, D-692).
    search = page.get_by_label("Numéro, rue ou nom", exact=True)
    expect(page.get_by_label("Notre entreprise", exact=True)).to_be_checked()
    expect(search).to_be_hidden()
    page.get_by_label("Intervention, chantier ou immeuble", exact=True).check()
    expect(search).to_be_visible()

    # La tuile (D-367) : le champ du navigateur reste dedans, invisible ; elle dit le choix ; son
    # libellé ne porte que le nom du champ, comme celui de tout champ (D-364).
    tile = page.locator("main .file-tile")
    expect(tile.locator("label.file-tile-label")).to_have_text("Choisir des fichiers")
    expect(tile).to_be_visible()
    tile_box = tile.bounding_box()
    assert tile_box and tile_box["height"] >= 90, tile_box
    native = tile.locator("input[type=file]")
    assert native.evaluate("(i) => getComputedStyle(i).opacity") == "0"
    status = tile.locator("[data-file-status]")
    expect(status).to_have_text("Aucun fichier choisi")
    native.set_input_files(files=[_pdf("plan-tuile.pdf")])
    expect(status).to_have_text("plan-tuile.pdf")
    native.set_input_files(files=[_pdf("a.pdf"), _pdf("b.pdf")])
    expect(status).to_have_text("2 fichiers choisis")
    native.set_input_files(files=[])
    expect(status).to_have_text("Aucun fichier choisi")

    # Envoi sans fichier : l'erreur s'écrit sous la tuile, jamais au-dessus (D-364).
    button = _primary(page, "Ajouter")
    assert button["cta"], button  # pilule des maquettes (D-366)
    if screen == "telephone":
        assert button["width"] >= button["inner"] - 2, button  # pleine largeur
    else:
        assert button["width"] < button["inner"] / 2, button  # largeur naturelle
    page.locator("main form").get_by_role("button", name="Ajouter", exact=True).click()
    expect(page.locator("main .field.has-error").first).to_be_visible()
    errors = page.evaluate(FIELDS)["errors"]
    assert errors and all(e["after"] and e["below"] for e in errors), errors


# Le point touché au milieu de l'élément est bien à lui, pas au menu du bas posé par-dessus.
UNCOVERED = """(el) => {
  const box = el.getBoundingClientRect();
  return el.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
}"""


@pytest.mark.browser_context_args(viewport={"width": 440, "height": 956})
def test_a_refused_choice_is_seen_and_read_with_its_group(page: Page):
    """Constat 2 des captures iPhone (D-609) : « Corrigez les éléments signalés », mais le message
    des choix ronds, écrit après eux, était derrière le menu du bas. Il se lit dès l'arrivée, juste
    sous le titre du groupe, rouge comme lui ; un lecteur d'écran dit le groupe invalide, avec ce
    message."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/employes/")
    person = page.locator("main a[href^='/employes/']", has_text="Démo Technicien").first
    page.goto(f"{BASE_URL}{person.get_attribute('href')}documents/")
    form = page.locator("main form", has=page.get_by_role("radio"))
    form.evaluate("(form) => { form.noValidate = true; }")
    form.locator("button.cta").click()
    group = page.get_by_role("radiogroup", name="Sorte")
    expect(group).to_have_attribute("aria-invalid", "true")
    expect(group).to_have_accessible_description("Choisissez la sorte du document.")
    title, message = group.locator("legend"), group.locator(".errorlist")
    expect(message).to_be_in_viewport(ratio=1)
    assert message.evaluate(UNCOVERED)
    lines = [title, message, group.get_by_role("radio").first]
    tops = [line.bounding_box()["y"] for line in lines]
    assert tops == sorted(tops), tops
    colors = {line.evaluate("(el) => getComputedStyle(el).color") for line in (title, message)}
    assert len(colors) == 1, colors


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_message_of_a_short_field_takes_the_whole_row(page: Page, screen: str):
    """« NPA » refusé : une phrase d'une ligne, pas cinq sous un champ étroit (constat R05-4) ; son
    voisin « Localité » passe dessous."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    page.locator("#id_postal_code").fill("12O5")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    message = page.locator("#id_postal_code_error")
    expect(message).to_have_text("Le NPA compte 4 chiffres (5 en France).")
    said, short, below = (
        page.locator(name).bounding_box()
        for name in ("#id_postal_code_error", "#id_postal_code", "#id_city")
    )
    assert said["height"] < 32, said
    assert short["width"] < 130 and below["y"] > said["y"] + said["height"], (short, below)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_sign_in_page_is_a_single_card(page: Page, screen: str):
    """Un seul cadre à la fois (D-368), aussi hors connexion : la page est déjà la carte, son
    formulaire n'en dessine pas une seconde ; le titre s'aligne sur les champs."""
    page.goto(f"{BASE_URL}/connexion/")
    seen = page.evaluate(
        """() => {
        const find = (s) => document.querySelector(s);
        const border = (s) => parseFloat(getComputedStyle(find(s)).borderTopWidth);
        const left = (s) => Math.round(find(s).getBoundingClientRect().left);
        return {page: border('main'), form: border('main form'), title: left('main h1'),
                field: left('main #id_username')}; }"""
    )
    assert seen["page"] >= 1 and seen["form"] == 0, seen
    assert seen["title"] == seen["field"], seen


@pytest.mark.parametrize("screen", VIEWPORTS)
@pytest.mark.parametrize(
    ("address", "title"),
    [
        ("/documents/ajouter/", "Ajouter un document"),  # lien « ← Documents » avant
        ("/interventions/nouvelle/", "Nouvelle intervention"),  # sans retour avant
        ("/employes/nouveau/", "Ajouter un employé"),  # sans retour avant
    ],
)
def test_one_page_head(page: Page, screen: str, address: str, title: str):
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}{address}")
    head = page.evaluate(HEAD)
    assert head["title"] == title, head
    assert not head["arrows"], head["arrows"]
    assert head["back"], head  # bouton carré « ‹ » devant le titre
    assert head["back"]["width"] >= 44 and abs(head["back"]["width"] - head["back"]["height"]) <= 1
    assert head["icon"] >= 20, head  # icône de la rubrique, proportionnelle au titre
    if screen == "bureau":
        # Pas de recherche générale sur une page avec « ‹ » (D-143, D-365).
        expect(page.locator(".top-search")).to_be_hidden()


@pytest.mark.parametrize(
    "screen",
    [
        pytest.param(
            "large",
            marks=pytest.mark.browser_context_args(viewport={"width": 1440, "height": 900}),
        )
    ],
)
def test_a_long_form_on_two_columns_from_1280(page: Page, screen: str):
    """« Nouvelle demande » dès 1280 px (D-368, N-G8) : qui et où à gauche, quoi à droite."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/interventions/nouvelle/")
    left = page.locator("main fieldset.section", has=page.locator("legend", has_text="Demandeur"))
    demand = page.locator("legend", has_text=re.compile(r"^Demande$"))
    right = page.locator("main fieldset.section", has=demand)
    a, b = left.bounding_box(), right.bounding_box()
    assert a and b and b["x"] >= a["x"] + a["width"], (a, b)
    assert abs(a["y"] - b["y"]) <= 2, (a, b)  # les deux colonnes partent de la même ligne
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_appointment_hours_only_with_precise_hours(page: Page, screen: str):
    """Début et fin d'un rendez-vous : seulement avec « Heures précises » (A-G18, D-368)."""
    _login(page, "bureau.demo")
    number = _new_request(page, _token())
    page.goto(f"{BASE_URL}/interventions/{number}/planifier/")
    expect(page.get_by_role("heading", name=f"Planifier l'intervention {number}")).to_be_visible()
    start = page.get_by_label("Début", exact=True)
    page.get_by_label("Matin", exact=True).check()
    expect(start).to_be_hidden()
    page.get_by_label("Heures précises", exact=True).check()
    expect(start).to_be_visible()
    expect(page.get_by_label("Fin", exact=True)).to_be_visible()
