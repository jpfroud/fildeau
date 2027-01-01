"""Liste C2, R10-3, R13-1, R01-16 (avec R58-5) : la saisie d'un formulaire revient quand la page
est rechargée ou rouverte, avec « Votre saisie a été gardée. » et « Effacer » ; la signature aussi,
tant que l'onglet vit ; tout s'efface dès que le serveur a enregistré."""

import re
import secrets
from datetime import date

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import new_request
from tests.e2e.test_create_once import _appointment_open, _long_day
from tests.e2e.test_field import _field_url, _finish, _message
from tests.e2e.test_meetings import _shell
from tests.e2e.test_planning import BASE_URL, _label, _login, _new_request
from tests.e2e.test_requests import _choose
from tests.e2e.test_signed_report import _sign, _strokes, _touch_phone
from tests.e2e.test_stabilisation import _planned_today, _token
from tests.e2e.test_stock import _article, _family
from tests.e2e.test_subcontractors import _add_subcontractor

pytestmark = pytest.mark.e2e

KEPT = "Votre saisie a été gardée."
SIGNER = "Nom de la personne qui signe"
KEPT_BACK = "Votre saisie a été gardée : relisez-la, puis enregistrez."
CHANGED = "Cette page a changé depuis que vous l'avez ouverte"
LATEST = "Ouvrir la dernière version"
SAVED = "Modifications enregistrées."
LONG = "Accès par la cour, clé chez la concierge. " * 12


def _kept(page: Page):
    return page.get_by_role("status").filter(has_text=KEPT)


class _Stored(int):
    """Nombre de saisies gardées ; leurs clés et leur état « envoyé » en cas d'échec."""

    def __new__(cls, page: Page):
        kept = page.evaluate(
            """() => Object.keys(sessionStorage).filter((key) => key.startsWith('fildeau-saisie:'))
                .map((key) => key.split('#').slice(-2).join('#') + ' sent='
                    + JSON.parse(sessionStorage.getItem(key)).sent)"""
        )
        made = super().__new__(cls, len(kept))
        made.kept = kept
        return made

    def __repr__(self) -> str:
        return f"{int(self)} {self.kept}"


def _stored(page: Page) -> _Stored:
    return _Stored(page)


def test_the_report_comes_back_and_goes_once_saved(new_context):
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    report = phone.get_by_label(_label("Compte rendu"))
    report.fill("Joint changé, plus de fuite.")

    # Page rechargée (comme par l'iPhone après un appel) : le texte revient, et le dit.
    phone.reload()
    expect(_kept(phone)).to_be_visible()
    expect(report).to_have_value("Joint changé, plus de fuite.")
    # « Effacer » : la page redevient celle que le serveur a donnée.
    _kept(phone).get_by_role("button", name="Effacer").click()
    expect(report).to_have_value("")
    expect(_kept(phone)).to_have_count(0)
    assert _stored(phone) == 0

    # Un lien suivi (le logo, « ‹ »), puis retour : la saisie revient.
    report.fill("Vanne à commander.")
    phone.goto(f"{BASE_URL}/")
    phone.goto(_field_url(number, "compte-rendu/"))
    expect(_kept(phone)).to_be_visible()
    expect(report).to_have_value("Vanne à commander.")

    # Enregistré par le serveur (retour à la fiche) : plus rien de gardé, la page rouverte montre ce
    # que le serveur a enregistré.
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(phone, "Compte rendu enregistré.")
    assert _stored(phone) == 0
    phone.goto(_field_url(number, "compte-rendu/"))
    expect(phone.locator("main")).to_contain_text("Vanne à commander.")
    expect(phone.locator(".send-kept")).to_have_count(0)
    assert _stored(phone) == 0


def test_the_signature_and_the_choices_stay_while_the_tab_lives(new_context):
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "terminer/"))
    phone.get_by_label("Intervention terminée", exact=True).check()
    _sign(phone)
    phone.get_by_label(_label(SIGNER)).fill("Client Exemple")
    signed = _strokes(phone)
    assert signed

    phone.reload()
    expect(_kept(phone)).to_be_visible()
    expect(phone.get_by_label("Intervention terminée", exact=True)).to_be_checked()
    expect(phone.get_by_label("Le client signe", exact=True)).to_be_checked()
    expect(phone.get_by_label(_label(SIGNER))).to_have_value("Client Exemple")
    pad = phone.locator("[data-signature]")
    expect(pad).to_have_attribute("data-signature-ready", "")
    expect(pad).to_have_class(re.compile(r"\bis-signed\b"))
    assert _strokes(phone) == signed

    _kept(phone).get_by_role("button", name="Effacer").click()
    expect(phone.get_by_label(_label(SIGNER))).to_have_value("")
    expect(phone.get_by_label("Intervention terminée", exact=True)).not_to_be_checked()
    assert _strokes(phone) == []
    assert _stored(phone) == 0


def test_an_older_draft_never_covers_a_newer_report(new_context):
    """R10-T1, D-850 : ce qui est enregistré depuis se lit, et la page le dit."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    report = phone.get_by_label(_label("Compte rendu"))
    report.fill("Siphon démonté.")
    # Quittée sans enregistrer ; un texte plus récent s'enregistre par une autre adresse de la page.
    phone.goto(_field_url(number, "compte-rendu/?retour=fin"))
    phone.get_by_label(_label("Compte rendu")).fill("Joint remplacé, plus de fuite.")
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(phone, "Compte rendu enregistré.")

    phone.goto(_field_url(number, "compte-rendu/"))
    expect(report).to_have_value("Joint remplacé, plus de fuite.")
    expect(phone.get_by_text(re.compile(CHANGED))).to_contain_text("n'est pas repris")


def _started(new_context) -> tuple[str, Page]:
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, ""))
    phone.get_by_role("button", name=re.compile("Démarrer")).first.click()
    expect(phone.get_by_role("link", name=re.compile("Terminer")).first).to_be_visible()
    return number, phone


def _later(phone: Page, minutes: int) -> None:
    """La page croit que tant de minutes ont passé."""
    phone.evaluate(
        "(gap) => { const real = Date.now; Date.now = () => real() + gap * 60000;"
        " document.dispatchEvent(new Event('visibilitychange')); }",
        minutes,
    )


def test_the_proposed_end_follows_the_clock(new_context):
    """R10-T2, D-850 : ni la page restée ouverte, ni la saisie gardée ne figent l'heure de fin."""
    number, phone = _started(new_context)
    phone.goto(_field_url(number, "terminer/"))
    end = phone.locator('[name="hours_end"]')
    opened = end.input_value()
    # À 23:59 l'heure n'avance plus : rien à voir dans la dernière minute du jour.
    hour, minute = map(int, opened.split(":"))
    ahead = min(hour * 60 + minute + 1, 23 * 60 + 59)
    _later(phone, 1)
    expect(end).to_have_value(re.compile(f"^{ahead // 60:02}:{ahead % 60:02}$"))

    # Un brouillon d'une ouverture précédente : les choix reviennent, pas l'heure d'alors.
    phone.reload()  # l'horloge de la page redevient la vraie
    phone.get_by_label("Intervention terminée", exact=True).check()
    phone.goto(f"{BASE_URL}/")
    phone.evaluate(
        """() => Object.keys(sessionStorage).filter((key) => key.startsWith('fildeau-saisie:'))
            .forEach((key) => {
              const entry = JSON.parse(sessionStorage.getItem(key));
              entry.fields.filter((field) => field.name === 'hours_end')
                .forEach((field) => { field.value = field.was = '00:01'; });
              sessionStorage.setItem(key, JSON.stringify(entry));
            })"""
    )
    phone.goto(_field_url(number, "terminer/"))
    expect(phone.get_by_label("Intervention terminée", exact=True)).to_be_checked()
    expect(end).not_to_have_value("00:01")

    # Écrite par la personne, elle reste, et l'horloge n'y touche plus.
    proposed = end.input_value()
    end.focus()
    end.press("ArrowUp")  # au clavier : la saisie gardée ne suit que la personne
    typed = end.input_value()
    assert typed != proposed
    end.blur()
    phone.reload()
    expect(end).to_have_value(typed)
    _later(phone, 3)
    expect(end).to_have_value(typed)


def test_one_message_at_a_time(new_context):
    """R10-10 : « Pas de réseau » fait partir la confirmation d'avant."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    phone.locator("button.phrase-choice").first.click()
    _message(phone, "Phrase ajoutée au compte rendu.")
    phone.context.set_offline(True)
    try:
        phone.locator("button.phrase-choice").first.click()
        expect(phone.get_by_text(re.compile(r"^Pas de réseau"))).to_be_visible()
        expect(phone.locator("ul.messages li.success")).to_have_count(0)
    finally:
        phone.context.set_offline(False)


def test_a_new_intervention_comes_back_whole_after_the_menu_and_back(page: Page):
    """R05-1 : le demandeur, l'immeuble et le lieu choisis reviennent, comme le texte."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)  # répertoire : la régie, l'immeuble et le logement existent
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    _choose(page, "requester", f"Régie Planning {token}")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    _choose(page, "building", f"Rue {token}")
    _choose(page, "location", "App. 12")
    expect(page.locator("#picker-location.chosen")).to_be_visible()
    page.get_by_label(_label("Description de la demande")).fill("Fuite sous l'évier.")
    _appointment_open(page)
    today = date.today()
    page.get_by_label(_label("Premier jour")).fill(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    page.locator("#workers-day input[name='workers']").first.check()
    address = page.url

    page.goto(f"{BASE_URL}/")  # quittée, puis « Retour »
    page.go_back()
    expect(page).to_have_url(address)
    expect(_kept(page)).to_be_visible()
    # En tête de la page, au bureau aussi : sous les deux colonnes, personne ne la voyait.
    first = page.locator(".request-form > .request-who").bounding_box()
    assert _kept(page).bounding_box()["y"] < first["y"]
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value(
        "Fuite sous l'évier."
    )
    expect(page.locator("#picker-requester.chosen")).to_contain_text(f"Régie Planning {token}")
    # Le choix revient sans ouvrir de liste de propositions (core/suggestions.js, D-740).
    expect(page.locator("#suggest-requester li:visible")).to_have_count(0)
    expect(page.locator("#picker-building.chosen")).to_contain_text(f"Rue {token}")
    expect(page.locator("#picker-location.chosen")).to_contain_text("App. 12")
    # La journée des intervenants revient avec son premier jour (chargée à part).
    expect(page.get_by_label(_label("Premier jour"))).to_have_value(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    expect(page.locator("#workers-day input[name='workers']").first).to_be_checked()

    # « Effacer » : la page redevient celle que le serveur a donnée.
    _kept(page).get_by_role("button", name="Effacer").click()
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")
    expect(page.locator("#picker-building.chosen")).to_have_count(0)
    expect(page.get_by_label(_label("Premier jour"))).to_have_value("")
    assert _stored(page) == 0


# La page note elle-même que la liste est arrivée avant son départ : une fois l'envoi parti,
# Playwright ne lit plus un élément avant la page suivante.
LIST_NOTED = """document.addEventListener("htmx:load", (event) => {
  if (event.target.closest("#suggest-requester")) sessionStorage.setItem("essai", "liste");
})"""


def test_a_late_list_never_brings_back_what_was_saved(page: Page):
    """Une liste de propositions qui arrive pendant l'envoi ne garde pas de nouveau ce qui part :
    « Nouvelle intervention » se rouvre vide."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)  # répertoire : la régie est connue, la liste a une ligne
    new_request(page)
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Rue {token}")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Description de la demande")).fill("Fuite sous l'évier.")
    page.evaluate(LIST_NOTED)
    lists, sent = [], []
    page.route(re.compile("/suggestions/demandeurs/"), lists.append)
    page.route(
        re.compile("/interventions/nouvelle/$"),
        lambda route: sent.append(route) if route.request.method == "POST" else route.continue_(),
    )
    with page.expect_request(re.compile("/suggestions/demandeurs/")):
        page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    with page.expect_request(lambda request: request.method == "POST"):
        page.get_by_role("button", name="Enregistrer l'intervention").click()
    with page.expect_response(re.compile("/suggestions/demandeurs/")) as answer:
        lists[0].continue_()
    answer.value.finished()
    sent[0].continue_()
    expect(page).to_have_url(re.compile(r"/interventions/\d{4}-\d{4,}/$"))
    assert page.evaluate("sessionStorage.getItem('essai')") == "liste"
    assert _stored(page) == 0
    new_request(page)
    expect(page.locator(".send-kept")).to_have_count(0)
    expect(page.get_by_label(_label("Description de la demande"))).to_have_value("")


def test_cancel_forgets_even_when_a_late_list_arrives(page: Page):
    """« Annuler » efface la saisie gardée ; une liste demandée avant lui, arrivée pendant que la
    page suivante est en chemin (réseau lent), ne la garde pas de nouveau."""
    token = _token()
    _login(page, "bureau.demo")
    _new_request(page, token)
    new_request(page)
    page.evaluate(LIST_NOTED)
    listed, next_page = re.compile("/suggestions/demandeurs/"), re.compile("/interventions/$")
    lists, left = [], []
    page.route(listed, lists.append)
    page.route(next_page, left.append)
    with page.expect_request(listed):
        page.get_by_label(_label("Nom ou raison sociale")).fill(f"Régie Planning {token}")
    with page.expect_request(next_page):
        page.locator("main").get_by_role("link", name="Annuler").click(no_wait_after=True)
    with page.expect_response(listed) as answer:
        lists[0].continue_()
    answer.value.finished()
    left[0].continue_()
    expect(page).to_have_url(next_page)
    assert page.evaluate("sessionStorage.getItem('essai')") == "liste"
    assert _stored(page) == 0
    page.unroute(next_page)
    new_request(page)
    expect(page.locator(".send-kept")).to_have_count(0)
    expect(page.get_by_label(_label("Nom ou raison sociale"))).to_have_value("")


def _two(new_context) -> tuple[Page, Page]:
    """La Direction et le Bureau, chacun dans son navigateur."""
    boss, office = new_context().new_page(), new_context().new_page()
    _login(boss, "direction.demo")
    _login(office, "bureau.demo")
    return boss, office


def _save(page: Page, field: str, text: str, told: str) -> None:
    page.get_by_label(re.compile(f"^{field}")).fill(text)
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    expect(page.get_by_text(told)).to_be_visible()


def test_a_sheet_corrected_meanwhile_keeps_what_both_wrote(new_context):
    """D-661 et D-662 : la saisie refusée revenait avec la marque d'avant, et « Enregistrer » était
    refusé sans fin. Par le lien, par le menu, par « Retour » ou rechargée, la fiche d'une
    entreprise rend ce que la personne a écrit, sauf là où quelqu'un d'autre a corrigé ; elle
    s'enregistre du premier coup. Le même champ corrigé par les deux montre ce qui est enregistré,
    et le dit."""
    token = _token()
    boss, office = _two(new_context)
    _add_subcontractor(
        office,
        "Carlo",
        "Coquille",
        f"carlo.{token}",
        f"Provisoire-{secrets.token_hex(6)}!",
        company=f"Isolation {token}",
        trade="Isolation",
    )
    directory = f"{BASE_URL}/repertoire/?q={token}"
    office.goto(directory)
    office.locator("main").get_by_role("link", name=re.compile(f"Isolation {token}")).click()
    expect(office).to_have_url(re.compile(r"/repertoire/entreprises/\d+/$"))
    sheet = f"{office.url}modifier/"
    notes = office.get_by_label(re.compile("^Remarques"))
    trade = office.get_by_label(re.compile("^Métier"))
    refusal = office.get_by_role("alert").filter(has_text=CHANGED)
    told = office.get_by_role("status").filter(has_text=CHANGED)
    kept = office.get_by_role("status").filter(has_text=KEPT_BACK)

    def refused() -> None:
        office.get_by_role("button", name="Enregistrer", exact=True).click()
        expect(refusal).to_be_visible()

    def by_the_link() -> None:
        refused()
        refusal.get_by_role("link", name=LATEST).click()

    def by_the_menu() -> None:
        refused()
        office.goto(directory)
        office.goto(sheet)

    def back() -> None:
        office.goto(directory)
        office.go_back()

    for way in (by_the_link, by_the_menu, back, office.reload):
        name = way.__name__
        # Le métier corrigé par la Direction, un long texte du Bureau : les deux restent.
        for page in (boss, office):
            page.goto(sheet)
        _save(boss, "Métier", f"Métier {name}", SAVED)
        notes.fill(f"{LONG}{name}")
        way()
        expect(kept).to_be_visible()
        expect(notes).to_have_value(f"{LONG}{name}")
        expect(trade).to_have_value(f"Métier {name}")
        expect(refusal.or_(told)).to_have_count(0)
        office.get_by_role("button", name="Enregistrer", exact=True).click()
        expect(office.get_by_text(SAVED)).to_be_visible()
        assert _stored(office) == 0
        # Les remarques corrigées par les deux : celles qui sont enregistrées.
        for page in (boss, office):
            page.goto(sheet)
        expect(notes).to_have_value(f"{LONG}{name}")
        _save(boss, "Remarques", f"Direction, {name}", SAVED)
        notes.fill(f"Bureau, {name}")
        way()
        expect(notes).to_have_value(f"Direction, {name}")
        expect(told).to_have_count(0 if way in (by_the_link, by_the_menu) else 1)
        expect(refusal.or_(kept)).to_have_count(0)
        assert _stored(office) == 0
        _save(office, "Remarques", f"Bureau, relu, {name}", SAVED)

    # Rien de changé entre-temps : la saisie revient entière, comme avant.
    office.goto(sheet)
    notes.fill("Bureau, pas encore envoyé")
    office.goto(directory)
    office.goto(sheet)
    expect(_kept(office)).to_be_visible()
    expect(notes).to_have_value("Bureau, pas encore envoyé")

    # Refusée, puis la Direction remet la valeur d'avant : plus rien ne s'oppose à sa saisie.
    before = f"Bureau, relu, {name}"
    for text in ("Direction, un instant", before):
        boss.goto(sheet)
        _save(boss, "Remarques", text, SAVED)
        if text != before:
            refused()
    refusal.get_by_role("link", name=LATEST).click()
    expect(notes).to_have_value("Bureau, pas encore envoyé")
    expect(kept).to_be_visible()
    kept.get_by_role("button", name="Effacer").click()
    expect(notes).to_have_value(before)
    assert _stored(office) == 0


def test_an_article_corrected_meanwhile_shows_the_version_it_announces(new_context):
    """Dépôt : refusé, l'article dit quel champ a changé ailleurs et mène à sa dernière version.
    L'emplacement de l'autre s'y lit, le seuil écrit avant revient, et l'envoi suivant passe : la
    saisie d'avant se remettait avec son ancienne version, refusée à chaque envoi."""
    token = _token()
    boss, office = _two(new_context)
    _family(office, f"Famille {token}")
    article = _article(office, f"Famille {token}", f"Raccord {token}", start="5", threshold="")
    for page in (boss, office):
        page.goto(f"{BASE_URL}{article}modifier/")
    _save(boss, "Emplacement", "Rayon A", "Article modifié.")
    office.get_by_label(re.compile("^Seuil d'alerte")).fill("3")
    _save(office, "Emplacement", "Rayon B", f"{CHANGED} (Emplacement). Rien n'est enregistré")
    office.get_by_role("alert").get_by_role("link", name=LATEST).click()
    expect(office.get_by_label(re.compile("^Emplacement"))).to_have_value("Rayon A")
    expect(office.get_by_label(re.compile("^Seuil d'alerte"))).to_have_value("3")
    expect(office.get_by_role("status").filter(has_text=KEPT_BACK)).to_be_visible()
    _save(office, "Emplacement", "Rayon B", "Article modifié.")


def test_a_kept_count_says_the_stock_moved_meanwhile(page: Page):
    """Relecture des brouillons : un inventaire gardé est à relire si le stock a changé."""
    _login(page, "bureau.demo")
    token = _token()
    _family(page, f"Famille {token}")
    article = _article(page, f"Famille {token}", f"Article {token}", start="5", threshold="")
    counted = page.get_by_label(re.compile("^Quantité comptée"))
    page.goto(f"{BASE_URL}{article}inventaire/")
    counted.fill("4")
    # Quittée sans enregistrer ; du stock arrive entre-temps.
    page.goto(f"{BASE_URL}{article}entree/")
    page.get_by_label(re.compile("^Quantité")).first.fill("3")
    page.locator("form.stock-form button[type=submit]").click()
    expect(page.get_by_text("Stock ajouté.")).to_be_visible()
    page.goto(f"{BASE_URL}{article}inventaire/")
    expect(counted).to_have_value("4")
    expect(page.get_by_role("status").filter(has_text=KEPT_BACK)).to_be_visible()


def _deadline(username: str, hours: int) -> None:
    """Fixe la date limite de la double authentification de ce compte, comme le temps qui passe."""
    _shell(
        "from django.utils import timezone\n"
        "from datetime import timedelta\n"
        "from django.contrib.sessions.backends.db import SessionStore\n"
        "from django.contrib.sessions.models import Session\n"
        "from apps.accounts.models import TwoFactor, User\n"
        "from apps.accounts.two_factor import _SESSION_DEADLINE as KEY\n"
        f"user = User.objects.get(username={username!r})\n"
        f"at = timezone.now() + timedelta(hours={hours})\n"
        "TwoFactor.objects.update_or_create(user=user, defaults={'deadline': at})\n"
        "for row in Session.objects.all():\n"
        "    if row.get_decoded().get('_auth_user_id') == str(user.pk):\n"
        "        session = SessionStore(row.session_key)\n"
        "        session[KEY] = {'deadline': at.timestamp(), 'reminded': '2000-01-01'}\n"
        "        session.save()\n"
    )


def test_a_send_stopped_by_the_two_factor_page_keeps_the_input(page: Page):
    """D-912 : une redirection n'est pas un enregistrement. Le délai passe pendant qu'on écrit :
    la page imposée le dit, et la saisie revient."""
    token = _token()
    username = f"essai.{token}"
    _shell(
        "import os\n"
        "from django.contrib.auth import get_user_model\n"
        f"get_user_model().objects.create_user(username={username!r}, role='bureau',"
        f" first_name='Essai', last_name={token!r},"
        " password=os.environ['FILDEAU_DEMO_PASSWORD'])"
    )
    _login(page, username)
    new_request(page)
    address = page.url
    text = page.get_by_label(_label("Description de la demande"))
    text.fill(f"Robinet {token} qui fuit.")
    _deadline(username, -1)
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(re.compile("/profil/double-authentification/$"))
    expect(page.get_by_text("Rien n'est enregistré")).to_be_visible()
    assert _stored(page) == 1

    _deadline(username, 24)
    page.goto(address)
    expect(_kept(page)).to_be_visible()
    expect(text).to_have_value(f"Robinet {token} qui fuit.")
    _shell(
        "from django.contrib.auth import get_user_model\n"
        f"get_user_model().objects.filter(username={username!r}).update(is_active=False)"
    )


def test_a_report_refused_by_a_redirection_keeps_the_input(new_context):
    """D-912 : au terrain, la réponse de HTMX mène ailleurs même quand rien n'est enregistré."""
    number = _planned_today(new_context, _token())
    phone = _touch_phone(new_context)
    phone.goto(_field_url(number, "compte-rendu/"))
    phone.get_by_label(_label("Compte rendu")).fill("Joint changé, plus de fuite.")
    other = phone.context.new_page()  # terminée entre-temps, dans un autre onglet
    other.goto(_field_url(number, "terminer/"))
    _finish(other)
    other.close()
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    expect(phone.get_by_text("n'a pas été gardé")).to_be_visible()
    assert _stored(phone) == 1
