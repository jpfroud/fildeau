"""La carte d'une étape, comme la maquette s1-10 (recette R31-5, R31-8, R33-8, R33-9, R39-6, R38-7 ;
D-803) : rang, nom, dates et état à gauche, photos à droite ; dessous, une seule ligne, « Terminer »
sur l'étape où l'on travaille et « ⋯ » pour tout le reste. Données fictives."""

import re
from datetime import UTC, date, datetime
from html import unescape

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.worksites import files, services
from tests import factories, pages
from tests.subcontractors.conftest import activate_two_factor

from . import make

pytestmark = pytest.mark.django_db

MENU = '<details class="ws-gestures" data-bring>'
BAR = '<div class="ws-step-bar">'
OFFICE_ONLY = ("Modifier", "Décaler la suite", "Retirer")


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    # Mardi 05.01.2027, 17 h à Zurich.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 1, 5, 16, 0, tzinfo=UTC))


def _january(day: int) -> date:
    return date(2027, 1, day)


@pytest.fixture
def tiler(bureau):
    person = factories.subcontractor(factories.company(bureau), ends_on=date(2027, 12, 31))
    activate_two_factor(person)
    return person


@pytest.fixture
def site(bureau, technicien, tiler):
    """Une étape terminée, une en cours, une à venir."""
    site = make.worksite(bureau, name="Villa des Tilleuls", team=[technicien])
    team = [technicien, tiler]
    done = make.step(
        site, bureau, label="Dépose", start=date(2026, 12, 21), end=date(2026, 12, 23), team=team
    )
    make.step(site, bureau, label="Colonnes", start=_january(4), end=_january(8), team=team)
    make.step(site, bureau, label="Finitions", start=_january(11), end=_january(15), team=team)
    make.finish(done, technicien)
    return site


def _cards(client, site) -> dict[str, str]:
    """Chaque carte de la frise, par le nom de son étape, comme on la lit."""
    page = client.get(reverse("worksites:detail", args=[site.number])).content.decode()
    steps = page.split('<ol class="ws-steps">')[1].split("</ol>")[0]
    cards = re.split(r'(?=<li class="ws-step ws-step--)', steps)[1:]
    shown = [unescape(pages.as_read(card)).replace("\xa0", " ") for card in cards]
    return {re.search(r'"ws-step-label">([^<]+)<', card)[1]: card for card in shown}


def _parts(card: str) -> tuple[str, str]:
    """Ce qui se voit sans rien ouvrir, puis ce que « ⋯ » contient."""
    if MENU not in card:
        return card, ""
    before, menu = card.split(MENU)
    return before, menu.split('<details class="ws-step-notes"')[0]


# « Terminer » et « ⋯ » --------------------------------------------------------------------------


def test_the_office_has_one_line_of_gestures_and_the_rest_in_the_menu(office, site):
    """R31-5 : cinq boutons, « Retirer » seul à la ligne, 260 px par étape."""
    cards = _cards(office, site)
    seen, menu = _parts(cards["Colonnes"])
    assert BAR in seen and ">Terminer<" in seen
    for gesture in ("Photo", "Observation", "Modifier", "Décaler la suite", "Retirer"):
        assert f">{gesture}<" in menu and f">{gesture}<" not in seen, gesture
    assert ">Terminer<" not in menu
    for label, own, other in (("Dépose", "Rouvrir", "Terminer"), ("Finitions", "Terminer", "Rou")):
        seen, menu = _parts(cards[label])
        assert BAR not in seen and "<button" not in seen and "<form" not in seen, label
        assert f">{own}<" in menu and f">{other}" not in menu, label
        for gesture in ("Photo", "Observation", "Modifier"):
            assert f">{gesture}<" in menu, (label, gesture)


def test_the_menu_says_whose_gestures_they_are(office, field, site):
    for client in (office, field):
        for rank, card in enumerate(_cards(client, site).values(), start=1):
            assert f"Autres gestes de l'étape {rank}</span></summary>" in card


def test_a_finished_step_is_never_shifted_nor_removed(office, site):
    menu = _parts(_cards(office, site)["Dépose"])[1]
    assert "Décaler la suite" not in menu and "Retirer" not in menu


def test_the_shift_starts_from_the_step_that_was_touched(office, site):
    later = site.steps.get(label="Finitions")
    menu = _parts(_cards(office, site)["Finitions"])[1]
    address = reverse("worksites:steps_shift", args=[site.number])
    assert f'href="{address}?etape={later.pk}"' in menu
    page = office.get(address, {"etape": later.pk}).content.decode()
    assert f'<option value="{later.pk}" selected>' in page


def test_a_worker_reads_the_same_card_without_the_gestures_of_the_office(field, site):
    cards = _cards(field, site)
    seen, menu = _parts(cards["Colonnes"])
    assert BAR in seen and ">Terminer<" in seen
    assert ">Photo<" in menu and ">Observation<" in menu
    assert ">Rouvrir<" in _parts(cards["Dépose"])[1]
    assert ">Terminer<" in _parts(cards["Finitions"])[1]
    for label, card in cards.items():
        for gesture in OFFICE_ONLY:
            assert gesture not in card, (label, gesture)


def test_another_worker_adds_to_the_step_at_work_and_finishes_nothing(
    login_client, site, technicien_b
):
    site.team.add(technicien_b)
    cards = _cards(login_client(technicien_b), site)
    seen, menu = _parts(cards["Colonnes"])
    assert BAR not in seen and ">Photo<" in menu and ">Observation<" in menu
    for label in ("Dépose", "Finitions"):
        assert MENU not in cards[label], label
    for label, card in cards.items():
        for gesture in ("Terminer", "Rouvrir", *OFFICE_ONLY):
            assert gesture not in card, (label, gesture)


def test_a_subcontractor_announces_the_end_and_nothing_more(login_client, site, tiler):
    cards = _cards(login_client(tiler), site)
    seen, menu = _parts(cards["Colonnes"])
    assert BAR in seen and ">Annoncer la fin<" in seen and "Annoncer" not in menu
    assert ">Photo<" in menu and ">Observation<" in menu
    seen, menu = _parts(cards["Finitions"])
    assert BAR not in seen and ">Annoncer la fin<" in menu
    assert MENU not in cards["Dépose"]
    for label, card in cards.items():
        for gesture in ("Terminer", "Rouvrir", *OFFICE_ONLY):
            assert gesture not in card, (label, gesture)


def test_an_invoiced_worksite_offers_nothing(office, field, site, bureau):
    for step in site.steps.filter(done_at__isnull=True):
        make.finish(step, bureau)
    services.set_invoice(site, "FA-31", actor=bureau)
    for client in (office, field):
        for label, card in _cards(client, site).items():
            assert MENU not in card and BAR not in card, label


# Ce qui se lit sur la carte ---------------------------------------------------------------------


def test_dates_then_state_at_the_same_place_on_every_card(office, field, site):
    """R39-6, R31-8 : nom, dates, état, toujours dans cet ordre et ensemble ; ce qui s'ajoute (fin
    annoncée, jours fermés, équipe) vient après, jamais entre les dates et l'état."""
    order = ["ws-step-title", "ws-step-dates", "ws-step-state", "ws-step-facts"]
    for client in (office, field):
        for label, card in _cards(client, site).items():
            body = card.split('<div class="ws-step-body">')[1].split("</div>")[0]
            assert [name for name in order if name in body] == order[:3], label
            found = [card.index(name) for name in order]
            assert found == sorted(found), label


def test_a_finished_step_says_when_and_drops_the_announced_end(
    office, field, login_client, site, technicien, tiler
):
    """R38-7 : finie le 05.01, elle disait encore « Fin annoncée le 13.01.2027 » et, en jaune,
    « 5 jours après la fin prévue ». L'historique du bureau garde l'annonce."""
    step = site.steps.get(label="Colonnes")
    services.announce_end(step, actor=tiler, end=_january(13), note="Joints à sécher")
    guest = login_client(tiler)
    for client in (office, field, guest):
        card = _cards(client, site)["Colonnes"]
        assert "Fin annoncée le 13.01.2027" in card and "5 jours après la fin prévue" in card
        assert "Joints à sécher" in card
    step.refresh_from_db()
    make.finish(step, technicien)
    for client in (office, field, guest):
        card = _cards(client, site)["Colonnes"]
        assert "Terminée le 05.01.2027" in card
        for old in ("Fin annoncée", "après la fin prévue", "Joints à sécher"):
            assert old not in card, old
    page = pages.as_read(
        office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    )
    assert "Fin annoncée : Colonnes, le 13.01.2027" in unescape(page).replace("\xa0", " ")


def test_only_the_office_reads_who_finished(office, field, site):
    assert "Terminée le 05.01.2027 à 17:00 par Tom Terrain" in _cards(office, site)["Dépose"]
    card = _cards(field, site)["Dépose"]
    assert "Terminée" in card and "Terminée le" not in card


def test_the_team_can_wait_a_short_access_can_not(office, bureau, site):
    """Au téléphone, l'équipe se lit avec « ⋯ » (classe « ws-step-quiet ») ; un accès qui finit
    avant l'étape et une étape à déplacer restent toujours à l'écran."""
    short = factories.subcontractor(
        factories.company(bureau, name="Autre Exemple SA"),
        username="court.test",
        last_name="Court",
        ends_on=_january(12),
    )
    step = site.steps.get(label="Finitions")
    services.update_step(step, actor=bureau, team=[*step.team.all(), short])
    lines = re.findall(r'<p class="([^"]*)">(.*?)</p>', _cards(office, site)["Finitions"], re.S)
    quiet = {re.sub(r"<[^>]+>", "", text): "ws-step-quiet" in names for names, text in lines}
    assert quiet["Équipe : Tom Terrain"] is True
    [warned] = [text for text in quiet if "Court" in text]
    assert quiet[warned] is False


def test_the_observations_of_a_step_fold_on_a_phone(office, field, site, technicien):
    """Repliées au téléphone (« data-fold-below »), sur une ligne qui dit leur nombre et la
    dernière ; ouvertes sans script et dès la tablette."""
    step = site.steps.get(label="Colonnes")
    for words in ("Vanne à remplacer.", "Vanne remplacée."):
        files.add_observation(site, actor=technicien, text=words, step=step)
    for client in (office, field):
        card = _cards(client, site)["Colonnes"]
        notes = card.split('<details class="ws-step-notes"')[1]
        assert notes.startswith(' open data-fold-below="48rem">')
        summary = notes.split("</summary>")[0]
        assert "2 observations" in summary and "Vanne remplacée." in summary
        assert (
            "Vanne à remplacer." in notes and "ws-step-notes" not in _cards(client, site)["Dépose"]
        )


# La fiche, autour des étapes ---------------------------------------------------------------------


def test_the_four_tiles_come_right_after_the_steps(office, field, site):
    """R33-9 : les quatre tuiles, puis « Ajouter une étape » et « Décaler la suite »."""
    page = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert page.index("</ol>") < page.index('class="ws-actions"') < page.index("ws-add-step")
    for client in (office, field):
        page = client.get(reverse("worksites:detail", args=[site.number])).content.decode()
        tiles = page.split('class="ws-actions"')[1].split("</nav>")[0]
        assert tiles.count('class="ws-action ') == 4
        # R32-4 : « Travaux / supplémentaires », jamais coupé, avec ou sans trait d'union.
        assert ">Travaux supplémentaires</a>" in tiles and "&shy;" not in tiles


def test_the_way_is_a_link_under_the_dates(field, site):
    """« Itinéraire » ne prend plus une rangée de la carte : un lien sous les dates."""
    page = field.get(reverse("worksites:detail", args=[site.number])).content.decode()
    text = page.split('<div class="ws-card-text">')[1].split("</div>")[0]
    assert text.index("i-calendar") < text.index(">Itinéraire<") and 'target="_blank"' in text
    assert "ws-reach" not in page
