"""Rendez-vous simples dans le navigateur, polices de la CI (spécification 025, T028).

- Le bureau note une visite au téléphone, à 440 et 320 px : « Offre à rendre » cache le dernier
  jour, le moment et les personnes (D-525) ; la fiche, puis « Retirer le rendez-vous ».
- Pire cas fixe (un mot de 30 lettres larges) dans le titre et le lieu, à 440 et 320 px : fiche,
  semaine jour par jour, vue du jour et accueil du technicien ; rien ne défile de côté, rangées et
  boutons de 44 px.
- Le technicien voit le sien, sans geste du bureau ni mot de prix ; une offre et « Nouveau
  rendez-vous » lui répondent 403 (D-524).
- Tablette (820 px) : la barre de la semaine fait 44 px, le titre puis l'heure (R-111). Bureau
  (1 440 px) : barre dans la ligne de la personne, « Offre » dans le mois, l'offre en tête du jour,
  « Nouveau rendez-vous » à côté de « Nouvelle intervention » (R12).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. La visite au pire cas et
l'offre sont écrites dans la base du serveur de test par sa commande de gestion et ses services
(comme tests/e2e/test_planning_l4b.py), au prochain jour ouvrable, et retirées à la fin du
fichier : les autres essais ne les voient jamais.
"""

import os
import secrets
import string
import subprocess  # nosec B404 : commande de gestion du dépôt, arguments fixes
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, REQUIRED, _label, _login

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[2]
WIDE = "W" + "m" * 29  # pire cas fixe des mots longs, dans les polices de la CI
WORKER = "Démo Technicien"  # technicien.demo
PRICE_WORDS = ("CHF", "Prix", "prix", "factur", "Factur", "régie", "Régie")


def _size(width: int, height: int):
    viewport = {"width": width, "height": height}
    return pytest.param(width, marks=pytest.mark.browser_context_args(viewport=viewport))


PHONES = [_size(440, 956), _size(320, 568)]
TABLET = pytest.mark.browser_context_args(viewport={"width": 820, "height": 1180})
DESK = pytest.mark.browser_context_args(viewport={"width": 1440, "height": 900})

# Une visite au pire cas de technicien.demo et une offre à rendre, par les services, jamais du SQL.
SETUP = """
import os
from datetime import date, time

from apps.accounts.models import User
from apps.interventions import meetings

office = User.objects.get(username="bureau.demo")
worker = User.objects.get(username="technicien.demo")
day = date.fromisoformat(os.environ["E2E_DAY"])
token = os.environ["E2E_TOKEN"]
wide = os.environ["E2E_WIDE"]
visit = meetings.create_meeting(
    actor=office, people=[worker], title=f"Visite {wide} {token}", kind="visite",
    start_date=day, end_date=None, slot="heure", start_time=time(10), end_time=time(11, 30),
    place=f"Chemin {wide} 4, Exempleville", note="Rendez-vous fictif de l'essai.",
).meeting
offer = meetings.create_meeting(
    actor=office, people=[], title=f"Offre fictive {token}", kind="offre", start_date=day,
    end_date=None, slot="", start_time=None, end_time=None, place="", note="",
).meeting
# « Mes rendez-vous » de l'accueil du bureau : une séance de bureau.demo, son moment en entier.
meetings.create_meeting(
    actor=office, people=[office], title=f"Séance {wide} {token}", kind="seance",
    start_date=day, end_date=None, slot="heure", start_time=time(14), end_time=time(15, 30),
    place="", note="",
)
print(f"VISITE {visit.pk}")
print(f"OFFRE {offer.pk}")
"""

# Fin du fichier : tout rendez-vous de l'essai encore là est retiré, par le service.
CLEANUP = """
import os

from apps.accounts.models import User
from apps.interventions import meetings
from apps.interventions.models import Meeting

office = User.objects.get(username="bureau.demo")
left = Meeting.objects.filter(title__contains=os.environ["E2E_TOKEN"], removed_at__isnull=True)
for found in left:
    meetings.remove_meeting(found.pk, actor=office)
print("RETIRES")
"""

WIDE_PROBE = "() => document.documentElement.scrollWidth > window.innerWidth"

# Une rangée ou un bouton : sa hauteur et s'il déborde de sa boîte.
BOX_PROBE = """(el) => ({
  height: el.getBoundingClientRect().height,
  cut: el.scrollWidth > el.clientWidth + 1,
  text: el.innerText,
})"""

# R-111 : sur tablette, la barre fait 44 px ; l'heure, à l'écran, sous le titre.
TABLET_BAR_PROBE = r"""(bar) => {
  const box = (el) => el.getBoundingClientRect();
  const time = bar.querySelector('.bar-time');
  const place = bar.querySelector('.bar-place');
  return {
    height: box(bar).height,
    time: time.textContent.trim(),
    below: box(time).top >= box(place).bottom - 1,
    text: bar.textContent.trim(),
  };
}"""


def _shell(code: str, **env) -> str:
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et arguments fixes
        [sys.executable, str(ROOT / "manage.py"), "shell", "-c", code],
        cwd=ROOT,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1000:] + done.stderr[-3000:]
    return done.stdout


def _next_workday() -> date:
    # Deux jours au moins : lancé avant minuit et fini après, l'essai cherche encore un jour à venir.
    day = datetime.now(ZoneInfo("Europe/Zurich")).date() + timedelta(days=2)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


@pytest.fixture(scope="module")
def case():
    """La visite au pire cas et l'offre, une seule fois pour le fichier, retirées à la fin."""
    if not (BASE_URL and DEMO_PASSWORD):
        message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
        if REQUIRED:
            pytest.fail(message)
        pytest.skip(message)
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    day = _next_workday()
    out = _shell(SETUP, E2E_DAY=day.isoformat(), E2E_TOKEN=token, E2E_WIDE=WIDE)
    ids = dict(line.split(" ", 1) for line in out.splitlines() if line[:6] in ("VISITE", "OFFRE "))
    assert set(ids) == {"VISITE", "OFFRE"}, out[-1000:]
    yield {
        "token": token,
        "day": day,
        "visit": f"/planning/rendez-vous/{ids['VISITE'].strip()}/",
        "offer": f"/planning/rendez-vous/{ids['OFFRE'].strip()}/",
    }
    _shell(CLEANUP, E2E_TOKEN=token)


# Le mot « Offre » reste dans sa case du mois (retouche 7 de look-c).
OFFER_INSIDE = """(td) => {
  const marker = td.querySelector('.meeting-offer').getBoundingClientRect();
  const cell = td.getBoundingClientRect();
  return marker.left >= cell.left - 0.5 && marker.right <= cell.right + 0.5;
}"""


def _not_wide(page: Page, where: str, width: int) -> None:
    assert not page.evaluate(WIDE_PROBE), f"{where} défile de côté à {width} px"


@pytest.mark.parametrize("width", PHONES)
def test_the_office_notes_and_removes_a_meeting_on_the_phone(page: Page, width: int, case: dict):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/rendez-vous/nouveau/?jour={case['day'].isoformat()}")
    expect(page.get_by_role("heading", name="Nouveau rendez-vous")).to_be_visible()
    _not_wide(page, "le formulaire", width)
    # D-525 : une offre n'a ni dernier jour, ni moment, ni personnes ; la phrase dit où elle paraît.
    people = page.get_by_label(WORKER, exact=True)
    expect(people).to_be_visible()
    page.get_by_label("Offre à rendre", exact=True).check()
    expect(people).to_be_hidden()
    morning = page.get_by_label("Matin", exact=True)  # « Moment » : un bouton par moment
    expect(morning).to_be_hidden()
    expect(page.get_by_text("paraît dans « Échéances chantiers »")).to_be_visible()
    page.get_by_label("Visite", exact=True).check()
    expect(people).to_be_visible()

    title = f"Visite notée {case['token']} {width}"
    page.get_by_label(_label("Titre")).fill(title)
    morning.check()
    people.check()
    page.get_by_label(_label("Lieu")).fill(f"Rue {WIDE} 12, Exempleville")
    page.get_by_role("button", name="Enregistrer le rendez-vous").click()
    expect(page.get_by_text("Rendez-vous enregistré.")).to_be_visible()
    # De nouveau au planning (recette R25-4, D-830) : la fiche est à un geste.
    page.get_by_role("link", name="Voir la fiche").click()
    expect(page.locator(".meeting-title")).to_contain_text(title)
    _not_wide(page, "la fiche", width)
    for name in ("Modifier", "Retirer le rendez-vous"):
        found = page.get_by_role("link", name=name).evaluate(BOX_PROBE)
        assert found["height"] >= 43.95, f"« {name} » sous 44 px à {width} px : {found}"

    page.get_by_role("link", name="Retirer le rendez-vous").click()
    expect(page.get_by_role("heading", name="Retirer le rendez-vous ?")).to_be_visible()
    _not_wide(page, "la confirmation du retrait", width)
    page.get_by_role("button", name="Retirer le rendez-vous").click()
    expect(page.get_by_text("Rendez-vous retiré.")).to_be_visible()
    assert "/planning/?semaine=" in page.url, page.url


@pytest.mark.parametrize("width", PHONES)
def test_the_worst_case_never_scrolls_sideways_at_the_office(page: Page, width: int, case: dict):
    _login(page, "bureau.demo")
    page.goto(BASE_URL + case["visit"])
    expect(page.locator(".meeting-title")).to_contain_text(f"Visite {WIDE} {case['token']}")
    _not_wide(page, "la fiche au pire cas", width)

    # Accueil du bureau (FR-021 ; relecture de f4 n° 15) : « Mes rendez-vous », le moment entier
    # (« Mardi 22 décembre · 14:00 – 15:30 ») plié à la carte, jamais au-delà.
    page.goto(BASE_URL + "/")
    mine = page.locator(".home-phone .my-meetings a.my-meeting", has_text=f"Séance {WIDE}")
    expect(mine).to_be_visible()
    box = mine.evaluate("(el) => el.getBoundingClientRect().right")
    assert box <= width + 0.5, f"« Mes rendez-vous » dépasse à {width} px : {box}"
    _not_wide(page, "l'accueil du bureau", width)

    # R13 : la semaine du téléphone, jour par jour ; le rendez-vous à son heure, 44 px, entier.
    page.goto(f"{BASE_URL}/planning/?semaine={case['day'].isoformat()}")
    item = page.locator(f'a.day-item--meeting[href="{case["visit"]}"]')
    expect(item).to_have_count(1)
    found = item.evaluate(BOX_PROBE)
    assert found["height"] >= 43.95 and not found["cut"], f"rangée à {width} px : {found}"
    assert "Rendez-vous" in found["text"] and WIDE in found["text"], found["text"]
    _not_wide(page, "la semaine", width)

    # Vue du jour : l'offre en tête, puis le rendez-vous à son heure ; le lieu passe à la ligne.
    page.goto(f"{BASE_URL}/planning/jour/?jour={case['day'].isoformat()}")
    offer = page.locator(f'a.meeting-offer-link[href="{case["offer"]}"]')
    expect(offer).to_contain_text(f"Offre à rendre – Offre fictive {case['token']}")
    assert offer.evaluate(BOX_PROBE)["height"] >= 43.95
    bar = page.locator(f'ol.appointments .meeting-bar:has(a[href="{case["visit"]}"])')
    expect(bar.locator(".meeting-where")).to_contain_text(f"Chemin {WIDE} 4")
    assert not bar.evaluate(BOX_PROBE)["cut"], f"barre du rendez-vous coupée à {width} px"
    _not_wide(page, "la vue du jour", width)

    # FR-007 et D-526 (relecture de f4 n° 15) : au mois, le mot « Offre » sur la case, sans
    # l'icône, qui le poussait sur « Fermé » de la case voisine (retouche 7 de look-c) ; la phrase
    # de la case la nomme pour les lecteurs d'écran.
    page.goto(f"{BASE_URL}/planning/mois/?mois={case['day']:%Y-%m}")
    cell = page.locator(f'table.month td:has(a.day-link[href*="jour={case["day"].isoformat()}"])')
    marker = cell.locator(".meeting-offer")
    expect(marker.locator(".meeting-offer-word")).to_be_visible()
    expect(marker).to_have_text("Offre")
    expect(cell.locator(".visually-hidden").first).to_contain_text("offre à rendre")
    inside = cell.evaluate(OFFER_INSIDE)
    assert inside, f"l'offre sort de sa case à {width} px"


@pytest.mark.parametrize("width", PHONES)
def test_the_technician_sees_the_meeting_and_nothing_of_the_office(
    page: Page, width: int, case: dict
):
    _login(page, "technicien.demo")
    page.goto(f"{BASE_URL}/?vue=a-venir")
    card = page.locator("li.job.meeting-job", has_text=case["token"])
    expect(card).to_have_count(1)
    expect(card.get_by_text("Démarrer")).to_have_count(0)
    link = card.locator(f'a[href="{case["visit"]}"]').first
    assert link.evaluate(BOX_PROBE)["height"] >= 43.95
    _not_wide(page, "l'accueil du technicien", width)

    link.click()
    expect(page.locator(".meeting-title")).to_contain_text(f"Visite {WIDE} {case['token']}")
    expect(page.get_by_role("link", name="Modifier")).to_have_count(0)
    expect(page.get_by_role("link", name="Retirer le rendez-vous")).to_have_count(0)
    text = page.locator("main").inner_text()
    assert not [word for word in PRICE_WORDS if word in text], text[:300]
    _not_wide(page, "la fiche du technicien", width)

    # D-524 : ni l'offre, ni « Nouveau rendez-vous », même par l'adresse.
    assert page.request.get(BASE_URL + case["offer"]).status == 403
    assert page.request.get(f"{BASE_URL}/planning/rendez-vous/nouveau/").status == 403


@TABLET
def test_the_tablet_week_draws_a_44_px_meeting_bar(page: Page, case: dict):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/planning/?semaine={case['day'].isoformat()}")
    bar = page.locator(f'table.planning li.bar.meeting-bar:has(a[href="{case["visit"]}"])')
    expect(bar).to_have_count(1)
    found = bar.evaluate(TABLET_BAR_PROBE)
    assert abs(found["height"] - 44) <= 0.5, found
    assert found["time"].startswith("10:00") and found["below"], found
    assert found["text"].startswith("Visite –"), found
    _not_wide(page, "la semaine", 820)


@DESK
def test_the_desk_shows_the_meeting_the_offer_and_the_buttons(page: Page, case: dict):
    _login(page, "bureau.demo")
    day = case["day"]
    page.goto(f"{BASE_URL}/planning/?semaine={day.isoformat()}")
    row = page.locator("table.planning tbody tr", has=page.locator("th", has_text=WORKER))
    expect(row.locator(f'li.meeting-bar a[href="{case["visit"]}"]')).to_have_count(1)
    expect(page.get_by_role("link", name="Nouveau rendez-vous", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Nouvelle intervention", exact=True)).to_be_visible()

    page.goto(f"{BASE_URL}/planning/mois/?mois={day:%Y-%m}")
    cell = page.locator(f'table.month td:has(a.day-link[href*="jour={day.isoformat()}"])')
    expect(cell.locator(".meeting-offer")).to_have_text("Offre")

    page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
    expect(page.locator(f'a.meeting-offer-link[href="{case["offer"]}"]')).to_be_visible()
    expect(page.locator(f'.meeting-bar a[href="{case["visit"]}"]')).to_be_visible()
    _not_wide(page, "la vue du jour", 1440)
