"""Le bureau contrôle, corrige, facture et suit ; « À poursuivre » se reprogramme (US5, T155).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Parcours complet : le
bureau sur un écran de 1280×800, le technicien sur un téléphone de 390×844. Chaque écran
nouveau de L4 est aussi contrôlé aux deux tailles (axe, aucun défilement horizontal). Chaque
passage invente ses propres demandes et sa propre référence de facture.
"""

import re
import secrets
import string
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import duration_boxes, menu, section_tab, type_duration
from tests.e2e.test_field import (
    DESKTOP,
    PHONE,
    TECHNICIAN,
    _field_url,
    _finish,
    _message,
    _open,
)
from tests.e2e.test_planning import (
    BASE_URL,
    VIEWPORTS,
    _accessible,
    _label,
    _login,
    _logout,
    _new_request,
    _no_horizontal_scroll,
    _plan,
    _today,
)

pytestmark = pytest.mark.e2e

# Lien « Interventions » du menu, avec sa pastille rouge quand des demandes sont à reprogrammer
# (D-220, lot F5) : « Interventions (2 à reprogrammer) » pour un lecteur d'écran.
INTERVENTIONS = re.compile(r"^Interventions( \(\d+ à reprogrammer\))?$")
INTERVENTION_TABS = ("Suivi", "À reprogrammer", "À facturer")
# Lien de la fiche du bureau vers « Corriger les heures », page qui règle aussi la durée comptée
# depuis le lot F6 (FR-018).
HOURS_LINK = "Corriger les heures et la durée comptée"


def _tomorrow() -> str:
    return (datetime.now(ZoneInfo("Europe/Zurich")).date() + timedelta(days=1)).isoformat()


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _checked(page: Page, heading: str) -> None:
    """Écran affiché, lisible au téléphone comme au bureau, sans violation grave d'axe. Un
    onglet de la rubrique « Interventions » a pour titre la rubrique, et l'onglet ouvert porte
    le nom de l'écran (D-365)."""
    if heading in INTERVENTION_TABS:
        tab = re.compile(rf"^{re.escape(heading)}( \(\d+\))?$")
        current = page.locator("nav.section-tabs").get_by_role("link", name=tab)
        expect(current).to_have_attribute("aria-current", "page")
        heading = "Interventions"
    expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)


def _tile(page: Page, name: str) -> None:
    """Depuis l'accueil du bureau, le compteur devenu lien (D-049) : celui du tableau de bord sur
    grand écran, celui de l'accueil du téléphone au téléphone (D-119)."""
    page.goto(f"{BASE_URL}/")
    page.locator(".summary a.tile:visible, a.mini-tile:visible").filter(has_text=name).click()
    _checked(page, name)


def _interventions(page: Page) -> None:
    """Rubrique « Interventions » du menu, qui ouvre la vue de suivi."""
    menu(page).get_by_role("link", name=INTERVENTIONS).click()
    _checked(page, "Suivi")


def _to_reschedule(page: Page) -> None:
    """« À reprogrammer » : onglet de la rubrique « Interventions », plus un compteur de l'accueil
    depuis le lot F5 (D-220) ; son nombre est la pastille rouge du lien et de l'onglet."""
    page.goto(f"{BASE_URL}/")
    section_tab(page, "Interventions", "À reprogrammer")
    _checked(page, "À reprogrammer")


def _row(page: Page, number: str):
    return page.locator("tbody tr").filter(has=page.get_by_role("link", name=number, exact=True))


def _detail(page: Page, number: str) -> None:
    page.goto(f"{BASE_URL}/interventions/{number}/")
    expect(page.get_by_role("heading", name=re.compile(rf"{re.escape(number)}"))).to_be_visible()


def _report(page: Page):
    """« Rapport d'intervention » dans les saisies de la fiche du technicien : depuis le constat
    R10-2 (D-621), c'est aussi la grande action d'une intervention commencée, sous le même nom."""
    menu = page.get_by_role("navigation", name="Saisies de l'intervention")
    return menu.get_by_role("link", name="Rapport d'intervention", exact=True)


def test_from_the_field_to_the_invoice_then_rescheduling(new_context):
    token = _token()
    reference = f"FA-{token}"
    office = new_context(viewport=DESKTOP).new_page()
    phone = new_context(viewport=PHONE).new_page()

    # Demande, puis planification pour aujourd'hui : le matin et l'après-midi.
    _login(office, "bureau.demo")
    first = _new_request(office, token)
    _plan(office, first, slot="Matin", check=[TECHNICIAN], day=_today())
    second = _new_request(office, f"{token}b")
    _plan(office, second, slot="Après-midi", check=[TECHNICIAN], day=_today())

    # Au téléphone : la première est terminée, la seconde mise « À poursuivre ».
    _login(phone, "technicien.demo")
    _open(phone, first)
    phone.get_by_role("link", name="Saisir des heures", exact=True).click()
    type_duration(phone, "Ou une durée", "1", "30")
    phone.get_by_role("button", name="Enregistrer les heures").click()
    _message(phone, "Heures enregistrées : 1 h 30 pour vous seulement.")  # pour qui (R14-3)
    _report(phone).click()
    _finish(phone)
    _open(phone, second)
    _report(phone).click()
    _finish(phone, kind="Pièce manquante", reason=f"Vanne {token}")

    # Le bureau la trouve dans « À facturer » ; la seconde n'y est pas.
    _tile(office, "À facturer")
    expect(_row(office, first)).to_contain_text("1 h 30")
    expect(_row(office, second)).to_have_count(0)
    _row(office, first).get_by_role("link", name=first, exact=True).click()

    # Il corrige une heure : la ligne d'origine reste, marquée retirée. Depuis le lot F6, la même
    # page règle aussi la durée comptée, que le lien nomme.
    office.get_by_role("link", name=HOURS_LINK, exact=True).click()
    _checked(office, "Corriger les heures")
    office.get_by_role("link", name=re.compile(rf"^Corriger {TECHNICIAN},")).click()
    _checked(office, "Corriger des heures")
    hours, minutes = duration_boxes(office, "Ou une durée")
    expect(hours).to_have_value("1")
    expect(minutes).to_have_value("30")
    type_duration(office, "Ou une durée", "2", "")
    office.get_by_role("button", name="Enregistrer la correction").click()
    _message(office, "Heures corrigées.")
    expect(office.locator("section[aria-labelledby=saisies] ul")).to_contain_text("2 h")
    expect(office.locator("section[aria-labelledby=retirees]")).to_contain_text("1 h 30")

    # Il saisit la référence bexio : « Facturée ». Le bouton de la fiche dit ce qu'il ouvre
    # (décision 29, G15) : « Facturer » une fois terminée.
    _detail(office, first)
    office.get_by_role("link", name="Facturer", exact=True).click()
    _checked(office, "État et facturation")
    office.get_by_label(_label("Référence de la facture bexio")).fill(reference)
    office.get_by_role("button", name="Marquer « Facturée »").click()
    _message(office, f"Intervention {first} : « Facturée ».")
    expect(office.locator("main")).to_contain_text("Facturée")
    expect(office.get_by_text(reference, exact=True)).to_be_visible()
    _accessible(office)

    # Visible dans la vue de suivi, filtrée par état et par référence.
    _interventions(office)
    office.get_by_label(_label("État")).select_option("facturee")
    search = office.get_by_label("Rechercher une intervention")  # la barre de la liste (V8)
    search.fill(reference)
    search.press("Enter")  # le choix agit seul (D-399)
    expect(office.get_by_role("status")).to_contain_text("1 intervention")
    expect(office.locator("tbody tr")).to_have_count(1)
    expect(_row(office, first)).to_contain_text("Facturée")
    # La ligne dit l'intervenant ; la référence reste sur la fiche et dans les exports (D-593).
    expect(_row(office, first)).to_contain_text(TECHNICIAN)
    _accessible(office)

    # Le journal garde qui, quand, l'élément, l'avant et l'après (CA-6).
    _detail(office, first)
    office.get_by_role("link", name="Journal", exact=True).click()
    _checked(office, f"Journal de l'intervention {first}")
    journal = office.locator("table.journal")
    for text in ("Heures corrigées", "Référence de facture", reference, "Facturée", "Démo Bureau"):
        expect(journal).to_contain_text(text)
    # Au bureau, un changement par ligne, « avant → après » (N-F8, liste t1 n° 20).
    if office.viewport_size["width"] >= 1024:
        row = journal.locator("tbody tr", has_text="Référence de facture").first
        cells = row.locator("td")
        when, after = cells.nth(0).bounding_box(), cells.nth(5).bounding_box()
        assert abs(when["y"] - after["y"]) < 4, (when, after)
        assert office.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # Le technicien la voit seulement « Terminée » ; aucun écran de facturation (FR-005).
    phone.goto(_field_url(first))
    expect(phone.get_by_text("Terminée", exact=True)).to_be_visible()
    expect(phone.locator("body")).not_to_contain_text("Facturée")
    expect(phone.locator("body")).not_to_contain_text(reference)
    for path in ("/a-facturer/", "/suivi/", f"/interventions/{first}/statut/"):
        assert phone.goto(f"{BASE_URL}{path}").status == 403, path
    phone.goto(f"{BASE_URL}/")
    _logout(phone)

    # « À poursuivre » ⇒ « À reprogrammer » ⇒ nouveau rendez-vous ⇒ « Planifiée ».
    _to_reschedule(office)
    expect(_row(office, second)).to_contain_text(f"Pièce manquante : Vanne {token}")
    office.get_by_role("link", name=f"Reprogrammer l'intervention {second}").click()
    _checked(office, f"Reprogrammer l'intervention {second}")
    expect(office.get_by_label(TECHNICIAN, exact=True)).to_be_checked()
    # Les jours sont vides, l'ancien rendez-vous est écrit au-dessus (recette R12-2) ; seul le
    # premier jour est rempli, le dernier reste vide (QA de L6, ISSUE-001).
    expect(office.get_by_text("Était prévu ")).to_be_visible()
    expect(office.get_by_label(_label("Premier jour"))).to_have_value("")
    expect(office.get_by_label(_label("Dernier jour"))).to_have_value("")
    office.get_by_label(_label("Premier jour")).fill(_tomorrow())
    office.get_by_label("Matin", exact=True).check()
    office.get_by_role("button", name="Enregistrer le rendez-vous").click()
    _message(office, f"Intervention {second} planifiée.")
    expect(office.locator("main")).to_contain_text("Planifiée")
    tomorrow = date.fromisoformat(_tomorrow())
    expect(office.locator("main")).to_contain_text(f"{tomorrow:%d.%m.%Y}, le matin")
    _to_reschedule(office)
    expect(_row(office, second)).to_have_count(0)
    _logout(office)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_every_new_office_screen(page: Page, screen: str):
    """Listes, suivi, statut, corrections et journal : lisibles et accessibles (T155)."""
    token = _token()
    _login(page, "bureau.demo")
    number = _new_request(page, token)
    _plan(page, number, slot="Matin", check=[TECHNICIAN], day=_today())

    _tile(page, "À facturer")
    _to_reschedule(page)
    page.goto(f"{BASE_URL}/suivi/")
    _checked(page, "Suivi")
    page.goto(f"{BASE_URL}/suivi/?du=31.02.2026")
    expect(page.get_by_role("alert")).to_contain_text("corrigez le filtre signalé")
    _accessible(page)

    # Heures ajoutées par le bureau, puis corrigées, puis retirées en deux gestes. Une carte vide
    # dit « Ajouter » (décision 29, G7).
    _detail(page, number)
    page.get_by_role("link", name="Ajouter des heures", exact=True).click()
    _checked(page, "Corriger les heures")
    page.get_by_label(TECHNICIAN, exact=True).check()
    page.get_by_label(_label("Jour")).fill(_today())
    type_duration(page, "Ou une durée", "", "30")
    page.get_by_role("button", name="Ajouter les heures").click()
    _message(page, "Heures ajoutées.")
    page.get_by_role("link", name=re.compile(rf"^Corriger {TECHNICIAN},")).click()
    _checked(page, "Corriger des heures")
    type_duration(page, "Ou une durée", "0", "45")
    page.get_by_role("button", name="Enregistrer la correction").click()
    _message(page, "Heures corrigées.")
    page.locator("details.remove summary").first.click()
    page.get_by_role("button", name=re.compile("^Confirmer le retrait")).first.click()
    _message(page, "Heures retirées.")
    _accessible(page)

    # Matériel ajouté, puis corrigé.
    _detail(page, number)
    page.get_by_role("link", name="Ajouter du matériel", exact=True).click()
    _checked(page, "Corriger le matériel")
    page.get_by_label(_label("Quantité")).fill("1")
    page.get_by_label(_label("Article")).fill(f"Joint {token}")
    page.get_by_role("button", name="Ajouter le matériel").click()
    _message(page, "Matériel ajouté.")
    page.get_by_role("link", name=re.compile(rf"^Corriger 1 pce · Joint {token}")).click()
    _checked(page, "Corriger du matériel")
    page.get_by_label(_label("Quantité")).fill("2")
    page.get_by_role("button", name="Enregistrer la correction").click()
    _message(page, "Matériel corrigé.")
    # Le « · » entre la quantité et l'article est dessiné, pas écrit (D-407) ; le nom caché des
    # boutons « Corriger » et « Retirer », que personne ne voit, le garde.
    expect(page.locator(".attachments .name")).to_contain_text(f"2 pce Joint {token}")
    expect(page.locator("section[aria-labelledby=retire]")).to_contain_text(f"1 pce Joint {token}")

    # Compte rendu, statut et journal.
    _detail(page, number)
    page.get_by_role("link", name="Ajouter un compte rendu", exact=True).click()
    _checked(page, "Corriger le compte rendu")
    page.get_by_label(_label("Compte rendu")).fill(f"Joint {token} changé.")
    page.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(page, "Compte rendu enregistré.")
    page.get_by_role("link", name="Annuler l'intervention", exact=True).click()
    _checked(page, "État et facturation")
    page.get_by_role("button", name="Annuler l'intervention").click()
    # Sous le champ, et en lien dans le message du haut (liste C2, R26-1).
    expect(page.locator(".errorlist").get_by_text("Indiquez le motif.")).to_be_visible()
    expect(page.get_by_role("alert").get_by_role("link", name="Indiquez le motif.")).to_be_visible()
    _accessible(page)
    _detail(page, number)
    page.get_by_role("link", name="Journal", exact=True).click()
    _checked(page, f"Journal de l'intervention {number}")
    _logout(page)
