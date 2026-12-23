"""Espaces insécables à l'écran (D-826) : ``core/spacing.js`` suit les mêmes règles que le filtre
``unbroken``, garde les numéros entiers et ne touche ni un champ ni une liste de choix."""

from playwright.sync_api import Page

from apps.core.templatetags.texts import unbroken
from tests.e2e.test_planning import BASE_URL, _login

SAMPLES = (
    "Fermé « fin d'année » ; sûr ? oui !",
    "88 h 40 sur 120 h (74 %), 45 min : fini",
    "De 10:00 – 15:30, à midi – ou plus tard",
    "Vidéo de 50 Mo, 5 m de tube, 12 mois, 3 minutes, 10 m²",
    "App. 21, étage 2, 1200 Genève, étage -1",
    "Du 02.12.2026 au 04.12.2026, le 05.12.2026",
    "Reste CHF 1'200.00 en 2026, 12 30",
)
WRITE = """(samples) => {
  const box = document.createElement('div');
  box.id = 'essai';
  samples.forEach((text) => {
    const line = document.createElement('p');
    line.textContent = text;
    box.appendChild(line);
  });
  const field = document.createElement('textarea');
  field.textContent = samples[0];
  box.appendChild(field);
  const row = document.createElement('p');
  row.textContent = 'Chantiers CH-2026-004 et 2026-0145, le 20.12.2026';
  box.appendChild(row);
  document.querySelector('main').appendChild(box);
}"""


def test_the_page_and_the_pdf_follow_the_same_rules(page: Page):
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    page.evaluate(WRITE, list(SAMPLES))
    page.locator("#essai .whole").first.wait_for()
    shown = page.locator("#essai > p").evaluate_all("(all) => all.map((one) => one.textContent)")
    assert shown[:-1] == [unbroken(text) for text in SAMPLES]
    assert page.locator("#essai textarea").evaluate("(field) => field.value") == SAMPLES[0]
    whole = page.locator("#essai .whole")
    assert whole.all_text_contents() == ["CH-2026-004", "2026-0145"]
    assert whole.first.evaluate("(one) => getComputedStyle(one).whiteSpace") == "nowrap"
