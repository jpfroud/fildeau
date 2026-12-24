"""Un sous-traitant de bout en bout (lot F11, spec 018, T051 à T058).

Le bureau l'ajoute avec une entreprise nouvelle et le met dans l'équipe d'une étape : le groupe
du chantier le reçoit. Il se connecte au téléphone (mot de passe provisoire, double
authentification sans délai), voit son accueil (s1-07) et la fiche du chantier (s1-08), ajoute
une photo et une observation, annonce la fin de son étape et écrit dans le groupe sans rien
voir d'avant son arrivée ; toute autre adresse lui répond 403 ; la fin d'accès le renvoie à la
connexion, une nouvelle date le laisse revenir. Ses étapes paraissent à la semaine du planning
et au tableau de bord (1280 × 720). Le pire cas des mots longs a son propre parcours, à 320 px,
dans les polices de la CI. Données inventées à chaque passage, même serveur que les autres
parcours E2E.
"""

import os
import re
import secrets
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pyotp
import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, expect

from tests.e2e.test_worksites import SIDEWAYS, WIDE
from tests.files import image_bytes

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
DESK = {"width": 1280, "height": 720}
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
NUMBER = re.compile(r"/chantiers/(CH-\d{4}-\d{3,})/$")
PERSON = re.compile(r"/chantiers/sous-traitants/\d+/$")
TECHNICIAN = "Démo Technicien"
WEEKS_SEARCHED = 4
TYPED = ("/interventions/", "/recherche/", "/documents/", "/planning/", "/employes/")

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _label(text: str) -> re.Pattern:
    """Libellé exact ; Django ajoute « : » en français."""
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _today() -> date:
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


def _login(page: Page, username: str, password: str = "") -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(password or DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core, aucun défilement de côté."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
        page.evaluate(SIDEWAYS)
    )


def _add_subcontractor(
    page: Page, first: str, last: str, username: str, provisional: str, *, company: str, trade=""
) -> str:
    """« Chantiers » → « Sous-traitants » → « Ajouter un sous-traitant » ; rend l'adresse de la
    fiche. Avec ``trade`` : une entreprise nouvelle, sinon celle du répertoire."""
    page.goto(f"{BASE_URL}/chantiers/sous-traitants/")
    expect(page.locator("nav.section-tabs a[aria-current='page']")).to_have_text("Sous-traitants")
    page.locator("main").get_by_role("link", name="Ajouter un sous-traitant").first.click()
    expect(page.get_by_role("heading", name="Ajouter un sous-traitant")).to_be_visible()
    # L'identifiant suit le prénom et le nom, comme pour un employé, puis reste celui du bureau.
    proposed = page.get_by_label(_label("Identifiant"))
    page.get_by_label(_label("Prénom")).press_sequentially("Zoé")
    page.get_by_label(_label("Nom de famille")).press_sequentially("d'Exemple")
    expect(proposed).to_have_value("zoe.d-exemple")
    proposed.fill(username)
    page.get_by_label(_label("Prénom")).fill(first)
    page.get_by_label(_label("Nom de famille")).fill(last)
    expect(proposed).to_have_value(username)
    if trade:
        page.get_by_label("Nouvelle entreprise", exact=True).check()
        page.get_by_label(_label("Nom de la nouvelle entreprise")).fill(company)
        page.get_by_label(_label("Métier de la nouvelle entreprise (facultatif)")).fill(trade)
    else:
        page.get_by_label("Déjà dans le répertoire", exact=True).check()
        page.get_by_label(_label("Entreprise du répertoire")).select_option(label=company)
    page.get_by_label(_label("Fin d'accès")).fill((_today() + timedelta(days=60)).isoformat())
    page.get_by_label(_label("Mot de passe provisoire")).fill(provisional)
    page.get_by_label(_label("Confirmation du mot de passe provisoire")).fill(provisional)
    page.get_by_role("button", name="Ajouter le sous-traitant").click()
    expect(page.get_by_text(f"Sous-traitant « {username} » ajouté.")).to_be_visible()
    expect(page).to_have_url(PERSON)
    return urlsplit(page.url).path


def _one_company_at_a_time(page: Page, company: str) -> None:
    """C-F11 (point 7 de f4, après R-57 et D-539) : deux ronds dans la carte « Entreprise » ; le
    rond coché montre sa partie, l'autre se cache et le serveur ne la lit pas."""
    page.goto(f"{BASE_URL}/chantiers/sous-traitants/")
    page.locator("main").get_by_role("link", name="Ajouter un sous-traitant").first.click()
    listed = page.get_by_label(_label("Entreprise du répertoire"))
    typed = page.get_by_label(_label("Nom de la nouvelle entreprise"))
    expect(page.get_by_label("Déjà dans le répertoire", exact=True)).to_be_checked()
    expect(listed).to_be_visible()
    expect(typed).to_be_hidden()
    listed.select_option(label=company)
    page.get_by_label("Nouvelle entreprise", exact=True).check()
    expect(typed).to_be_visible()
    expect(listed).to_be_hidden()
    typed.fill("Autre entreprise fictive")
    page.get_by_label("Déjà dans le répertoire", exact=True).check()
    expect(typed).to_be_hidden()
    expect(listed).to_have_value(re.compile(r"\d+"))


def _create_worksite(page: Page, token: str, name: str) -> str:
    page.goto(f"{BASE_URL}/chantiers/nouveau/")
    expect(page.get_by_role("heading", name="Nouveau chantier")).to_be_visible()
    page.get_by_label(_label("Nom du chantier")).fill(name)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Famille {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("3")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_role("button", name="Créer le chantier").click()
    expect(page).to_have_url(NUMBER)
    return NUMBER.search(page.url).group(1)


def _add_step(page: Page, number: str, label: str, team: list[str]) -> None:
    """Étape d'aujourd'hui à dans deux semaines : visible un jour ouvré, quel que soit le jour."""
    page.goto(f"{BASE_URL}/chantiers/{number}/etapes/nouvelle/")
    page.get_by_label(_label("Nom de l'étape")).fill(label)
    page.get_by_label(_label("Début")).fill(_today().isoformat())
    page.get_by_label(_label("Fin")).fill((_today() + timedelta(days=14)).isoformat())
    for member in team:
        page.get_by_label(member, exact=True).check()
    page.get_by_role("button", name="Ajouter l'étape").click()
    expect(page.get_by_text(f"Étape « {label} » ajoutée.")).to_be_visible()


def _group_of(page: Page, number: str) -> str:
    """Adresse du groupe du chantier dans la liste des groupes du bureau."""
    page.goto(f"{BASE_URL}/discussions/")
    link = page.locator("main").get_by_role("link", name=re.compile(re.escape(number))).first
    expect(link).to_be_visible()
    return urlsplit(link.get_attribute("href")).path


def _send(page: Page, text: str) -> None:
    page.get_by_label(_label("Message")).fill(text)
    page.get_by_role("button", name="Envoyer", exact=True).click()
    expect(page.locator(".chat-msg--mine", has_text=text)).to_be_visible()


def _activate_two_factor(page: Page) -> pyotp.TOTP:
    """Activation sans délai : la clé affichée, un code, puis les codes de secours notés."""
    expect(page.get_by_role("heading", name="Double authentification")).to_be_visible()
    key = page.locator(".secret-key").inner_text().replace(" ", "")
    totp = pyotp.TOTP(key)
    page.get_by_label(_label("Code à 6 chiffres")).fill(totp.now())
    page.get_by_role("button", name="Activer").click()
    expect(page.get_by_role("heading", name="Vos codes de secours")).to_be_visible()
    page.get_by_label("Je les ai gardés dans un endroit sûr").check()
    page.get_by_role("button", name="J'ai noté mes codes").click()
    return totp


def _code(page: Page, totp: pyotp.TOTP) -> None:
    expect(page.get_by_role("heading", name="Code de vérification")).to_be_visible()
    page.get_by_label(_label("Code à 6 chiffres")).fill(totp.at(time.time() + 30))
    page.get_by_role("button", name="Valider").click()


def _week_with(page: Page, name: str) -> int:
    """La première semaine du bureau où sa ligne porte la barre de son étape : une étape qui
    commence un samedi n'occupe aucun jour montré de cette semaine-là (D-271). Rend son rang
    (0 : la semaine en cours)."""
    monday = _today() - timedelta(days=_today().weekday())
    for week in range(WEEKS_SEARCHED):
        page.goto(f"{BASE_URL}/planning/?semaine={(monday + timedelta(weeks=week)).isoformat()}")
        row = page.locator("table.planning tr").filter(has_text=name)
        if row.count() and row.locator(".ws-bar").count():
            return week
    pytest.fail("Aucune ligne du sous-traitant à la semaine du planning.")


def test_a_subcontractor_from_his_arrival_to_the_end_of_his_access(browser: Browser):
    token = secrets.token_hex(3)
    first, last, company = "Sam", f"Essai{token}", f"Carrelage {token} SA"
    username = f"st.{token}"
    provisional = f"Provisoire-{secrets.token_hex(6)}!"
    password = f"Definitif-{secrets.token_hex(6)}!"
    office = browser.new_context(viewport=DESK).new_page()
    phone = browser.new_context(viewport=PHONE).new_page()

    # T051 : le bureau ajoute deux sous-traitants (entreprise nouvelle, puis la même du
    # répertoire), puis deux chantiers ; Lou arrive le premier dans le groupe du chantier.
    _login(office, "bureau.demo")
    sheet = _add_subcontractor(
        office, first, last, username, provisional, company=company, trade="Carrelage"
    )
    _accessible(office)
    _one_company_at_a_time(office, company)
    other = f"Lou Essai{token}"
    _add_subcontractor(
        office, "Lou", f"Essai{token}", f"st.lou.{token}", provisional, company=company
    )
    office.goto(f"{BASE_URL}/chantiers/sous-traitants/")
    expect(office.locator("main").get_by_text(f"{first} {last}")).to_be_visible()
    _accessible(office)
    mine = _create_worksite(office, token, f"Villa {token}")
    elsewhere = _create_worksite(office, f"{token}b", f"Ferme {token}")
    _add_step(office, mine, f"Démolition {token}", [TECHNICIAN, f"{other} — {company}"])
    _add_step(office, elsewhere, f"Toiture {token}", [f"{other} — {company}"])
    group = _group_of(office, mine)
    other_group = _group_of(office, elsewhere)
    office.goto(f"{BASE_URL}{group}")
    _send(office, f"Avant {token}")
    _add_step(office, mine, f"Carrelage {token}", [f"{first} {last} — {company}"])
    _accessible(office)

    # T057 : sa ligne à la semaine, après les employés, avec son entreprise ; tableau de bord.
    this_week = _week_with(office, f"{first} {last}") == 0
    names = office.locator("table.planning th[scope=row]").all_inner_texts()
    mine_row = next(i for i, text in enumerate(names) if f"{first} {last}" in text)
    assert any(TECHNICIAN in text for text in names[:mine_row]), names
    row = office.locator("table.planning tr").filter(has_text=f"{first} {last}")
    expect(row.get_by_text(f"({company})")).to_be_visible()
    expect(row.locator(".ws-bar").first).to_be_visible()
    _accessible(office)
    office.goto(f"{BASE_URL}/")
    if this_week:
        # Tableau de bord : la semaine en cours ; une étape qui n'y occupe aucun jour montré
        # (commencée un samedi) n'y donne aucune ligne (T065).
        expect(office.locator(".home-desk").get_by_text(f"{first} {last}").first).to_be_attached()
    # La largeur seule : au-delà de six lignes, la carte du planning grandit et la page défile,
    # aucune ligne n'est coupée (D-454). La hauteur se mesure dans tests/e2e/test_dashboard.py.
    width = office.evaluate("document.documentElement.scrollWidth")
    assert width <= DESK["width"], width

    # T052 : première connexion au téléphone.
    _login(phone, username, provisional)
    phone.get_by_label(_label("Ancien mot de passe")).fill(provisional)
    phone.get_by_label(_label("Nouveau mot de passe")).fill(password)
    phone.get_by_label(_label("Confirmation du nouveau mot de passe")).fill(password)
    phone.get_by_role("button", name="Enregistrer le mot de passe").click()
    expect(phone.get_by_role("heading", name="Double authentification")).to_be_visible()
    phone.goto(f"{BASE_URL}/chantiers/")
    expect(phone.get_by_role("heading", name="Double authentification")).to_be_visible()
    _accessible(phone)
    totp = _activate_two_factor(phone)
    expect(phone.get_by_role("heading", name=re.compile(rf"^Bonjour {first}"))).to_be_visible()
    for name in ("Aujourd'hui", "À venir"):
        expect(phone.locator("nav.switch").get_by_role("link", name=name)).to_be_visible()
    quick = phone.locator(".quick-grid").get_by_role("link")
    expect(quick).to_have_count(2)
    _accessible(phone)
    card = phone.locator(".ws-job", has_text=f"Carrelage {token}").first
    if not card.count():
        phone.locator("nav.switch").get_by_role("link", name="À venir").click()
    phone.locator(".ws-job", has_text=f"Carrelage {token}").first.click()
    expect(phone).to_have_url(re.compile(rf"/chantiers/{mine}/"))
    expect(phone.get_by_role("heading", name=re.compile("Chantier"))).to_be_visible()
    _accessible(phone)

    # T053 : photo et observation sur son étape, puis « Annoncer la fin ».
    site = f"/chantiers/{mine}/"
    phone.goto(f"{BASE_URL}{site}photos/ajouter/")
    phone.get_by_label(_label("Étape")).select_option(label=f"Carrelage {token}")
    phone.get_by_label(_label("Choisir des photos")).set_input_files(
        files=[{"name": "pose.png", "mimeType": "image/png", "buffer": image_bytes()}]
    )
    phone.get_by_role("button", name="Envoyer les photos").click()
    expect(phone.get_by_text(f"1 photo ajoutée à l'étape « Carrelage {token} ».")).to_be_visible()
    phone.goto(f"{BASE_URL}{site}observations/nouvelle/")
    phone.get_by_label(_label("Votre observation")).fill(f"Joints secs {token}")
    phone.get_by_role("button", name="Enregistrer l'observation").click()
    expect(phone.get_by_text("Observation enregistrée.")).to_be_visible()
    phone.goto(f"{BASE_URL}{site}")
    announce = phone.get_by_role("link", name=re.compile("^Annoncer la fin")).first
    if not announce.is_visible():  # une étape à venir : dans « ⋯ » (D-803)
        his = phone.locator(".ws-step", has_text=f"Carrelage {token}")
        his.locator(".ws-gestures > summary").click()
    announce.click()
    expect(phone.get_by_role("heading", name="Annoncer la fin")).to_be_visible()
    _accessible(phone)
    end = _today() + timedelta(days=10)
    phone.get_by_label(_label("Fin prévue de vos travaux")).fill(end.isoformat())
    phone.get_by_label(_label("Remarque (facultatif)")).fill(f"Livraison {token}")
    phone.get_by_role("button", name="Annoncer la fin").click()
    expect(phone.get_by_text(f"Fin annoncée pour l'étape « Carrelage {token} ».")).to_be_visible()
    phone.goto(f"{BASE_URL}{site}")
    announced = f"Fin annoncée le {end:%d.%m.%Y} par {first} {last}"
    expect(phone.locator(".ws-announced", has_text=announced).first).to_be_visible()

    # T054 : le groupe, depuis son arrivée seulement ; il écrit ; membres en lecture seule.
    phone.locator(".tabbar").get_by_role("link", name="Groupes", exact=True).click()
    phone.locator("main").get_by_role("link", name=re.compile(re.escape(mine))).first.click()
    expect(phone.get_by_text(f"{end:%d.%m.%Y}").first).to_be_visible()
    expect(phone.get_by_text(f"Avant {token}")).to_have_count(0)
    _send(phone, f"Bien reçu {token}")
    _accessible(phone)
    phone.goto(f"{BASE_URL}{group}membres/")
    expect(phone.get_by_role("button", name=re.compile("^Retirer"))).to_have_count(0)
    _accessible(phone)

    # T055 : toute adresse tapée hors de ses pages répond 403, la même page.
    for path in (*TYPED, f"/chantiers/{elsewhere}/", "/chantiers/CH-2099-999/", "/inventee/"):
        response = phone.goto(f"{BASE_URL}{path}")
        assert response.status == 403, path
        expect(phone.get_by_role("heading", name="Accès refusé")).to_be_visible()
    assert phone.goto(f"{BASE_URL}{other_group}").status == 403
    _accessible(phone)

    # T056 : fin d'accès, puis une nouvelle date.
    office.goto(f"{BASE_URL}{sheet}")
    office.locator("summary", has_text="Mettre fin à l'accès").click()  # encadré (D-392)
    office.get_by_role("button", name="Mettre fin à l'accès").click()
    expect(office.get_by_text("Accès terminé : ses sessions sont fermées.")).to_be_visible()
    phone.goto(f"{BASE_URL}{site}")
    expect(phone.get_by_role("button", name="Se connecter")).to_be_visible()
    _login(phone, username, password)
    expect(
        phone.get_by_text(re.compile(r"Votre accès a pris fin le\s\d\d\.\d\d\.\d{4}"))
    ).to_be_visible()
    office.goto(f"{BASE_URL}{sheet}modifier/")
    office.get_by_label(_label("Fin d'accès")).fill((_today() + timedelta(days=30)).isoformat())
    office.get_by_role("button", name="Enregistrer").click()
    expect(office.get_by_text("Sous-traitant enregistré.")).to_be_visible()
    _login(phone, username, password)
    _code(phone, totp)
    expect(phone.get_by_role("heading", name=re.compile(rf"^Bonjour {first}"))).to_be_visible()


@pytest.mark.browser_context_args(viewport=NARROW)
def test_long_words_never_scroll_sideways(browser: Browser):
    """Pire cas à 320 px (T058 ; FR-030, SC-006) : un mot de 30 lettres larges dans chaque champ
    montré, sur chaque écran nouveau ou changé ; cibles de 44 px au téléphone."""
    token = secrets.token_hex(3)
    username = f"st.wide.{token}"
    provisional = f"Provisoire-{secrets.token_hex(6)}!"
    password = f"Definitif-{secrets.token_hex(6)}!"
    office = browser.new_context(viewport=NARROW).new_page()
    phone = browser.new_context(viewport=NARROW).new_page()

    def narrow(page: Page, path: str) -> None:
        page.goto(f"{BASE_URL}{path}")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
            path,
            page.evaluate(SIDEWAYS),
        )

    _login(office, "bureau.demo")
    sheet = _add_subcontractor(
        office, WIDE, WIDE, username, provisional, company=f"{WIDE}{token}", trade=WIDE
    )
    number = _create_worksite(office, token, WIDE)
    _add_step(office, number, WIDE, [f"{WIDE} {WIDE} — {WIDE}{token}"])
    for path in ("/chantiers/sous-traitants/", "/chantiers/sous-traitants/nouveau/", sheet):
        narrow(office, path)
    office.goto(f"{BASE_URL}{sheet}")
    company = office.locator("main").get_by_role("link", name=f"{WIDE}{token}").first
    company_path = urlsplit(company.get_attribute("href")).path
    narrow(office, company_path)
    narrow(office, f"{company_path}modifier/")
    _week_with(office, WIDE)
    assert office.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    _login(phone, username, provisional)
    phone.get_by_label(_label("Ancien mot de passe")).fill(provisional)
    phone.get_by_label(_label("Nouveau mot de passe")).fill(password)
    phone.get_by_label(_label("Confirmation du nouveau mot de passe")).fill(password)
    phone.get_by_role("button", name="Enregistrer le mot de passe").click()
    _activate_two_factor(phone)
    for path in (
        "/sous-traitant/",
        "/sous-traitant/?vue=a-venir",
        "/chantiers/",
        f"/chantiers/{number}/",
        f"/chantiers/{number}/?onglet=photos",
        "/discussions/",
        "/profil/",
        "/interventions/",
    ):
        narrow(phone, path)
    phone.goto(f"{BASE_URL}/discussions/")
    group = phone.locator("main").get_by_role("link", name=re.compile(re.escape(number))).first
    narrow(phone, urlsplit(group.get_attribute("href")).path)
    phone.goto(f"{BASE_URL}/chantiers/{number}/")
    announce = phone.get_by_role("link", name=re.compile("^Annoncer la fin")).first
    narrow(phone, urlsplit(announce.get_attribute("href")).path)
    # Cibles de 44 px : onglets du bas et liens de l'accueil.
    phone.goto(f"{BASE_URL}/sous-traitant/")
    for target in phone.locator(".tabbar a, .quick-grid a, nav.switch a").all():
        box = target.bounding_box()
        assert box and box["height"] >= 44, target.inner_text()
