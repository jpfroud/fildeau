"""Haut de la fiche d'un chantier (lot L5, C-B1) : où en est le chantier et ce qui suit, pour
tous ; les trois faits (devis, reste à facturer, heures) pour le bureau seulement ; les deux
colonnes de la page. Horloge figée au mardi 15.12.2026, étapes aux dates fixes. Données
fictives."""

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from html import unescape
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.worksites import extras, finance, services
from apps.worksites import hours as site_hours
from apps.worksites.models import Worksite
from apps.worksites.sheets import done_text
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 15, 9, 0, tzinfo=UTC))


class FixedHours:
    def __init__(self, minutes):
        self.minutes = minutes

    def of(self, worksite, now):
        return site_hours.WorksiteHours(
            total=finance.hours_label(self.minutes), minutes=self.minutes
        )


def _detail(site) -> str:
    return reverse("worksites:detail", args=[site.number])


def _outlook(client, site) -> list[str]:
    page = client.get(_detail(site)).content.decode()
    if '<ul class="ws-outlook">' not in page:
        return []
    block = page[page.index('<ul class="ws-outlook">') :]
    block = block[: block.index("</ul>")]
    return [unescape(line) for line in re.findall(r"<li[^>]*>(.*?)</li>", block)]


def _three_steps(site, actor, team=()):
    first = make.step(
        site, actor, label="Dépose", start=date(2026, 12, 7), end=date(2026, 12, 11), team=team
    )
    make.step(
        site, actor, label="Colonnes", start=date(2026, 12, 14), end=date(2026, 12, 18), team=team
    )
    make.step(
        site, actor, label="Finitions", start=date(2026, 12, 21), end=date(2026, 12, 23), team=team
    )
    make.finish(first, actor)


def test_the_done_count_is_written_in_words():
    assert done_text(1, 3) == "1 étape sur 3 terminée."
    assert done_text(2, 3) == "2 étapes sur 3 terminées."
    assert done_text(0, 3) == "Aucune des 3 étapes n'est terminée."
    assert done_text(3, 3) == "Les 3 étapes sont terminées."
    assert done_text(0, 1) == "L'étape n'est pas terminée."
    assert done_text(1, 1) == "L'étape est terminée."


def test_everyone_reads_where_the_site_stands_and_what_comes_next(
    office, field, bureau, technicien
):
    site = make.worksite(bureau, name="Villa Suite", team=[technicien])
    _three_steps(site, bureau, team=[technicien])
    expected = [
        "1 étape sur 3 terminée.",
        "En cours : Colonnes, jusqu'au 18.12.2026.",
        "Ensuite : Finitions, dès le 21.12.2026.",
    ]
    assert _outlook(office, site) == expected
    assert _outlook(field, site) == expected


def test_a_late_step_is_named_with_its_end_and_delay(office, bureau):
    site = make.worksite(bureau, name="Villa Retard")
    make.step(site, bureau, label="Colonnes", start=date(2026, 12, 7), end=date(2026, 12, 14))
    make.step(site, bureau, label="Finitions", start=date(2026, 12, 21), end=date(2026, 12, 22))
    assert _outlook(office, site) == [
        "Aucune des 2 étapes n'est terminée.",
        "En retard : Colonnes, fin prévue le 14.12.2026 (1 jour de retard).",
        "Ensuite : Finitions, dès le 21.12.2026.",
    ]


def test_a_site_in_preparation_names_its_first_step(office, bureau):
    site = make.worksite(bureau, name="Villa Plus Tard")
    make.step(site, bureau, label="Dépose", start=date(2027, 1, 11), end=date(2027, 1, 15))
    assert _outlook(office, site) == [
        "L'étape n'est pas terminée.",
        "Prochaine étape : Dépose, dès le 11.01.2027.",
    ]


def test_a_finished_or_cancelled_site_says_no_more(office, bureau):
    site = make.worksite(bureau, name="Villa Finie")
    make.finish(make.step(site, bureau, start=date(2026, 12, 7), end=date(2026, 12, 11)), bureau)
    assert _outlook(office, site) == ["L'étape est terminée."]
    empty = make.worksite(bureau, name="Villa Vide")
    assert _outlook(office, empty) == []  # la frise dit déjà « Aucune étape »
    services.cancel(site, actor=bureau)
    assert _outlook(office, site) == []


def test_nothing_is_late_on_a_cancelled_site(office, bureau):
    """R35-5 : la fiche disait « Annulé », son étape restait « En retard », cernée de rouge."""
    site = make.worksite(bureau, name="Villa Annulée")
    make.finish(make.step(site, bureau, start=date(2026, 12, 7), end=date(2026, 12, 9)), bureau)
    make.step(site, bureau, label="Colonnes", start=date(2026, 12, 10), end=date(2026, 12, 14))
    make.step(site, bureau, label="Pose", start=date(2026, 12, 15), end=date(2026, 12, 18))

    def read() -> list:
        page = office.get(_detail(site)).content.decode()
        shown = r'class="ws-step ws-step--(\w+)".*?status status--(\w+)">([^<]*)<'
        return re.findall(shown, page, flags=re.S)

    late, running = ("late", "late", "En retard"), ("current", "live", "En cours")
    assert read() == [("done", "ok", "Terminée"), late, running]
    services.cancel(site, actor=bureau)
    off = ("cancelled", "off", "Annulée")
    assert read() == [("done", "ok", "Terminée"), off, off]
    services.restore(site, actor=bureau)
    assert read() == [("done", "ok", "Terminée"), late, running]


def _facts(client, site) -> str:
    page = client.get(_detail(site)).content.decode()
    start = page.index('<dl class="ws-key-facts">')
    return page[start : page.index("</dl>", start)]


def test_the_office_reads_three_facts_at_the_top(office, bureau):
    site = make.worksite(bureau, name="Villa Chiffrée", quote_amount=Decimal("12000"))
    Worksite.objects.filter(pk=site.pk).update(hours_budget=80)
    finance.add_deposit(
        site, actor=bureau, amount=Decimal("2500"), day=date(2026, 12, 10), reference=""
    )
    with site_hours.use(FixedHours(96 * 60 + 30)):
        page = office.get(_detail(site)).content.decode()
        facts = _facts(office, site)
    assert "<dt>Devis</dt><dd>CHF 12&#x27;000.00</dd>" in facts
    assert "<dt>Reste à facturer</dt><dd>CHF 9&#x27;500.00</dd>" in facts
    assert "<dt>Heures</dt><dd>96 h 30 sur 80 h" in facts
    assert "Dépassé de 16 h 30" in facts  # le dépassement en mots, pas la couleur seule
    # Au premier écran : dans la carte du chantier, avant les onglets et les étapes.
    assert page.index("ws-key-facts") < page.index('class="ws-tabs"')


def test_the_facts_say_what_is_missing_and_the_invoice(office, bureau):
    site = make.worksite(bureau, name="Villa Sans Devis", quote_amount=None)
    with site_hours.use(None):
        facts = _facts(office, site)
    assert "<dt>Devis</dt><dd>À saisir</dd>" in facts
    assert "<dt>Reste à facturer</dt><dd>—</dd>" in facts
    assert "<dt>Heures</dt><dd>—</dd>" in facts
    make.finish(make.step(site, bureau, start=date(2026, 12, 7), end=date(2026, 12, 11)), bureau)
    services.set_invoice(site, "FA-ESSAI-31", actor=bureau)
    with site_hours.use(None):
        facts = _facts(office, site)
    assert "<dt>Facture</dt><dd>FA-ESSAI-31</dd>" in facts and "Reste" not in facts


def test_the_field_never_reads_the_facts_nor_the_office_cards(field, bureau, technicien):
    """D-221 : le technicien lit où en est le chantier, jamais un montant, le reste à facturer,
    les heures du chantier ni les cartes du bureau. Le sous-traitant : même contrôle dans
    tests/subcontractors/test_worksites.py (``make.OFFICE_MARKERS``)."""
    site = make.worksite(bureau, name="Villa Terrain", team=[technicien])
    _three_steps(site, bureau, team=[technicien])
    finance.add_deposit(
        site, actor=bureau, amount=Decimal("2500"), day=date(2026, 12, 10), reference=""
    )
    for tab in ("", "?onglet=photos", "?onglet=plans", "?onglet=documents"):
        with site_hours.use(FixedHours(600)):
            page = field.get(_detail(site) + tab).content.decode()
        assert "1 étape sur 3 terminée." in page
        hidden = (*make.QUOTE_AMOUNT_TEXTS, "2\xa0500", "2 500", "CHF", "Devis", "10 h")
        pages.assert_absent(page, (*make.OFFICE_MARKERS, *hidden, "Facture"), tab or "étapes")


def test_the_page_has_two_columns_and_the_history_under_the_steps(office, field, bureau):
    """C-B1, D-610 : le chantier et ses étapes, puis la colonne des cartes du bureau, puis
    l'historique ; plus étroit que 1024 px, cet ordre est celui de la page (D-229). La rangée des
    ajouts est écrite aux deux places, sous les étapes et en tête de la colonne : la feuille
    commune n'en montre jamais qu'une (essai au navigateur : tests/e2e/test_finance.py)."""
    site = make.worksite(bureau, name="Villa Colonnes")
    make.step(site, bureau, start=date(2026, 12, 14), end=date(2026, 12, 18))
    page = office.get(_detail(site)).content.decode()
    order = [
        '<div class="ws-main">',
        'id="ws-steps-title"',
        'class="ws-actions"',
        '<div class="ws-side">',
        'id="suivi-financier"',
        'id="ws-people-title"',
        'id="ws-history-title"',
    ]
    found = [page.index(marker) for marker in order]
    assert found == sorted(found)
    for tab in ("", "?onglet=photos", "?onglet=plans", "?onglet=documents"):
        main, side = office.get(_detail(site) + tab).content.decode().split('<div class="ws-side">')
        assert main.count('class="ws-actions"') == side.count('class="ws-actions"') == 1, tab
        assert side.index('class="ws-actions"') < side.index('id="suivi-financier"')
    responsable = reverse("worksites:edit", args=[site.number]) + "#id_manager"
    assert f'<dd><a href="{responsable}">À choisir</a></dd>' in page


def test_the_field_adds_right_under_the_steps_in_one_column(field, bureau, technicien):
    """Relecture iOS du groupe 2, R-98 (D-537) : au terrain, la rangée des ajouts (« Ajouter des
    photos », « Observation », « Travaux supplémentaires ») vient juste sous les étapes, avant les
    travaux déjà notés et le dépôt, comme chez le sous-traitant ; une seule colonne, sans colonne
    de droite vide à la tablette (R-53)."""
    site = make.worksite(bureau, name="Villa Ajouts", team=[technicien])
    _three_steps(site, bureau, team=[technicien])
    extras.add(site, actor=technicien, text="Travail fictif déjà noté")
    page = field.get(_detail(site)).content.decode()
    assert '<div class="ws-side">' not in page
    order = ['id="ws-steps-title"', 'class="ws-actions"', 'id="ws-extras-title"']
    found = [page.index(marker) for marker in order]
    assert found == sorted(found)
    for tab in ("?onglet=photos", "?onglet=plans", "?onglet=documents"):
        page = field.get(_detail(site) + tab).content.decode()
        assert page.count('class="ws-actions"') == 1 and '<div class="ws-side">' not in page


def test_the_two_add_buttons_of_the_documents_tab_name_their_place(office, bureau):
    """Relecture iOS du groupe 2, R-4 (D-538) : sur l'onglet « Documents » d'un chantier, le bloc
    de l'immeuble propose « Ajouter à l'immeuble », la rangée des ajouts « Ajouter au chantier »
    (D-610 ; lu « Ajouter un document au chantier ») ; le formulaire de l'immeuble dit où ajouter
    un fichier du chantier, et celui de la rubrique « Documents » le range aussi dans un chantier
    (D-692). Sur l'onglet « Plans », pareil ; ailleurs, sans l'immeuble à côté, « Ajouter un
    document »."""
    site = make.worksite(bureau, name="Villa Deux Boutons")
    page = unescape(office.get(_detail(site) + "?onglet=documents").content.decode())
    building_add = f"{reverse('documents:add')}?chantier={site.number}"
    assert f'href="{building_add}">Ajouter à l\'immeuble</a>' in page
    site_add = reverse("worksites:document_add", args=[site.number])
    words = '<span>Ajouter <span class="visually-hidden">un document </span>au chantier</span></a>'
    assert page.count(f'href="{site_add}">{words}') == 2
    assert ">Ajouter un document</a>" not in page
    plans = unescape(office.get(_detail(site) + "?onglet=plans").content.decode())
    assert plans.count(f'href="{site_add}?nature=plan">{words}') == 2
    steps = unescape(office.get(_detail(site)).content.decode())
    assert steps.count(f'href="{site_add}">Ajouter un document</a>') == 2
    form = unescape(office.get(building_add).content.decode())
    assert "Ici, le fichier va sur l'immeuble." in form and f'href="{site_add}"' in form
    general = unescape(office.get(reverse("documents:add")).content.decode())
    assert "Intervention, chantier ou immeuble" in general


def _history(page: str) -> str:
    return page.split('id="ws-history-title"', 1)[1]


SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"


def test_date_and_author_have_their_own_line(office, bureau):
    """B-G9, point 10 de f4 dans « décidé contre fait » : la date et l'auteur d'un changement sur
    leur propre ligne, sous le texte, et donc alignés d'un changement à l'autre."""
    site = make.worksite(bureau, name="Villa Historique")
    services.update_worksite(site, actor=bureau, name="Villa Historique 2")
    history = _history(pages.as_read(office.get(_detail(site)).content.decode()))
    when = r'</span><span class="hint ws-history-when">\d\d\.\d\d\.\d{4} à \d\d:\d\d · '
    assert re.search(r'<li><span class="ws-history-text">[^<]+' + when, history)
    assert ".ws-history-when { display: block;" in SITE_CSS.read_text(encoding="utf-8")


def test_the_history_shows_ten_lines_then_all_of_them_without_photo_changes(office, bureau):
    """Relecture iOS du groupe 2, R-11 (D-537, décision 9 du plan du bureau) : l'historique
    écrit les dix changements les plus récents, puis « Voir tout », qui les écrit tous ; jamais
    une photo ajoutée ni la photo du chantier qui change avec elle."""
    site = make.worksite(bureau, name="Villa Historique")
    make.photo(site, bureau, name="etape-1-1.png")
    for number in range(12):
        services.update_worksite(site, actor=bureau, name=f"Villa Historique {number}")
    line = '<li><span class="ws-history-text">'
    short = _history(office.get(_detail(site)).content.decode())
    assert short.count(line) == 10
    see_all = 'href="?onglet=etapes&amp;historique=tout#ws-history-title">Voir tout</a>'
    assert see_all in short
    full = _history(office.get(_detail(site) + "?historique=tout").content.decode())
    assert full.count(line) == 13 and "Voir tout" not in full
    for page in (short, full):
        pages.assert_absent(page, ("Photo ajoutée", "photo du chantier", "etape-1-1"), "historique")


def _step_block(page: str, label: str) -> str:
    start = page.index(f'<span class="ws-step-label">{label}</span>')
    start = page.rindex("<li ", 0, start)
    return page[start : page.index("</li>", page.index("ws-step-body", start))]


def test_only_the_step_at_work_gets_the_green_finish_button(office, bureau):
    """C-G3, D-803 : au bureau, « Terminer » en vert seulement sur l'étape en cours ou en retard ;
    l'étape à venir garde le même geste dans « ⋯ » ; tous les gestes restent."""
    site = make.worksite(bureau, name="Villa Gestes")
    _three_steps(site, bureau)
    page = office.get(_detail(site)).content.decode()
    assert '<ol class="ws-steps">' in page
    current, coming = _step_block(page, "Colonnes"), _step_block(page, "Finitions")
    assert 'class="ws-done i-check">Terminer<' in current
    assert 'class="secondary i-check">Terminer<' in coming and "ws-done" not in coming
    for block in (current, coming):
        for gesture in (">Photo<", ">Observation<", ">Modifier<"):
            assert gesture in block, gesture
    assert ">Rouvrir<" in _step_block(page, "Dépose")
