"""Gestes communs sur l'enveloppe de l'application (look « Noir Premium », D-082, D-083).

Au téléphone, le menu est un tiroir à ouvrir ; partout, la déconnexion est dans le menu du
compte (l'avatar, en haut à droite). Le mode se lit à la largeur de l'écran, jamais à ce qui
est déjà affiché : juste après une navigation, la page peut ne pas être encore construite.
"""

import re

from playwright.sync_api import Locator, Page, expect

DRAWER_BELOW_PX = 1024  # 64rem : en dessous, menu en tiroir et onglets en bas (site.css)
# À évaluer dans la page avant de mesurer une largeur de texte : sans écran, Chromium arrondit
# chaque lettre au pixel entier et élargit les textes de 5 à 11 %, ce qu'aucun appareil ne fait.
# Sur chaque élément : un champ ou un bouton ne reprend pas cette propriété de la page.
REAL_LETTERS = """() => {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync("* { text-rendering: geometricPrecision !important; }");
  document.adoptedStyleSheets = [sheet];
}"""


def _phone(page: Page) -> bool:
    size = page.viewport_size
    return size is not None and size["width"] < DRAWER_BELOW_PX


def menu(page: Page) -> Locator:
    """Menu principal, ouvert au besoin (tiroir du téléphone)."""
    nav = page.locator("#site-nav")
    if _phone(page) and not nav.is_visible():
        page.locator(".menu-button").click()
    expect(nav).to_be_visible()
    return nav


def chat_link(label: str) -> re.Pattern:
    """« Groupes », avec ou sans messages non lus : un autre parcours a pu en laisser ; leur compte
    se vérifie dans ``test_chat``."""
    return re.compile(rf"^\s*{re.escape(label)}\s*(\(\s*\d+\+?\s+non lus?\s*\)\s*)?$")


def requests_list(page: Page) -> None:
    """La liste des interventions à planifier : rubrique « Bons régie / Demandes » du menu au
    bureau, qui ouvre « Bons reçus », puis son onglet « À planifier » (D-144, décision 27) ;
    onglet « Demandes » du bas au téléphone."""
    if _phone(page):
        page.locator(".tabbar").get_by_role("link", name="Demandes", exact=True).click()
        heading = page.get_by_role("heading", name="Bons régie / Demandes", exact=True)
        expect(heading).to_be_visible()
    else:
        section_tab(page, "Bons régie / Demandes", "À planifier")


def new_request(page: Page) -> None:
    """« Nouvelle intervention » : en tête de la page des demandes (D-144, D-390)."""
    requests_list(page)
    page.locator("main").get_by_role("link", name="Nouvelle intervention").click()
    expect(page.get_by_role("heading", name="Nouvelle intervention")).to_be_visible()


def section_tabs(page: Page) -> Locator:
    """Onglets de la rubrique ouverte, dépliés au besoin : au téléphone, plus de cinq pages
    (« Paramètres », « Tableaux ») sont derrière une ligne au nom de la page ouverte (D-406)."""
    tabs = page.locator("nav.section-tabs")
    expect(tabs).to_be_attached()
    if not tabs.is_visible():
        page.locator(".section-menu > summary").click()
    expect(tabs).to_be_visible()
    return tabs


def section_tab(page: Page, section: str, tab: str, heading: str | None = None) -> None:
    """Rubrique du menu, puis son onglet (D-144), comme « À planifier » sous les demandes.

    Le titre est le nom de la rubrique, l'onglet ouvert dit le reste (D-365). Un onglet peut
    porter son nombre (« À planifier (3) », spec 009) : il est accepté."""
    menu(page).get_by_role("link", name=section).click()
    title = page.get_by_role("heading", name=heading or section, exact=True)
    expect(title).to_be_visible()
    name = re.compile(rf"^{re.escape(tab)}( \(\d+\))?$")
    section_tabs(page).get_by_role("link", name=name).click()
    # Au téléphone, la page qui s'ouvre a replié ses onglets : leur texte se lit quand même. La
    # pastille rouge du nombre y suit le libellé (D-220).
    opened = page.locator("nav.section-tabs a[aria-current='page']")
    expect(opened).to_have_text(re.compile(rf"^\s*{re.escape(tab)}"))
    expect(title).to_be_visible()


def logout(page: Page) -> None:
    """Se déconnecter : par le menu du compte au bureau ; au téléphone, où l'en-tête ne garde que
    la cloche, par l'onglet « Profil » (D-145)."""
    if _phone(page):
        if page.locator("#site-nav").is_visible():
            page.keyboard.press("Escape")  # tiroir ouvert : il couvre les onglets
        page.evaluate("document.activeElement.blur()")  # ils s'effacent pendant la saisie (T-A30)
        page.locator(".tabbar").get_by_role("link", name="Profil", exact=True).click()
        page.locator(".profile-logout").get_by_role("button", name="Se déconnecter").click()
    else:
        page.locator(".account-chip").click()
        page.locator(".account-panel").get_by_role("button", name="Se déconnecter").click()
    expect(page).to_have_url(re.compile(r"/connexion/$"))


def duration_boxes(page: Page, label: str) -> tuple[Locator, Locator]:
    """Les deux petits champs à chiffres d'une durée, « h » et « min » (R-96, D-545)."""
    return (
        page.get_by_role("textbox", name=f"{label} heures", exact=True),
        page.get_by_role("textbox", name=f"{label}, minutes", exact=True),
    )


def type_duration(page: Page, label: str, hours: str, minutes: str) -> None:
    for box, text in zip(duration_boxes(page, label), (hours, minutes), strict=True):
        box.fill(text)
