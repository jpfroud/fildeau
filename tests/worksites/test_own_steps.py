"""Les dates de chacun (recette R39-3, R39-4 ; D-802) : un ouvrier ou un sous-traitant lit d'abord
SON étape et ses deux dates, à l'accueil, dans « Chantiers » et sur la fiche. Données fictives."""

import re
from datetime import UTC, date, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from tests import factories, pages
from tests.subcontractors.conftest import activate_two_factor

from . import make

pytestmark = pytest.mark.django_db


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
def site(bureau, technicien, technicien_b, tiler):
    """Colonnes par une autre équipe, puis le carrelage du sous-traitant et de Tom."""
    site = make.worksite(bureau, name="Villa des Tilleuls")
    make.step(
        site, bureau, label="Colonnes", start=_january(4), end=_january(15), team=[technicien_b]
    )
    make.step(
        site,
        bureau,
        label="Carrelage",
        start=_january(19),
        end=_january(26),
        team=[technicien, tiler],
    )
    return site


def _read(client, url, **params) -> str:
    """La page comme on la lit : apostrophes, espaces insécables et numéros entiers en texte."""
    text = pages.as_read(client.get(url, params).content.decode()).replace("&#x27;", "'")
    text = text.replace("&nbsp;", " ").replace("\u00a0", " ")
    return re.sub(r'<span class="nobr">([^<]*)</span>', r"\1", text)


def _focus(page: str) -> list[str]:
    return re.findall(r'<span class="ws-row-focus">([^<]*)</span>', page)


def _sheet(site) -> str:
    return reverse("worksites:detail", args=[site.number])


# « Chantiers » ------------------------------------------------------------------------------------


def test_the_list_says_his_step_not_the_one_of_another_team(login_client, site, technicien, tiler):
    for person in (technicien, tiler):
        found = _focus(_read(login_client(person), reverse("worksites:list")))
        assert found == ["Votre étape : Carrelage, du 19.01 au 26.01"], person


def test_the_office_still_reads_the_step_to_follow(office, site):
    found = _focus(_read(office, reverse("worksites:list")))
    assert found == ["Étape 1 sur 2 : Colonnes, jusqu'au 15.01"]


def test_several_steps_give_the_next_one_and_their_number(login_client, bureau, tiler, site):
    make.step(site, bureau, label="Joints", start=_january(27), team=[tiler])
    make.step(site, bureau, label="Retouches", start=_january(29), team=[tiler])
    found = _focus(_read(login_client(tiler), reverse("worksites:list")))
    assert found == ["Votre étape : Carrelage, du 19.01 au 26.01, puis 2 autres"]


def test_his_late_step_says_by_how_much(login_client, bureau, tiler):
    site = make.worksite(bureau, name="Villa en retard")
    make.step(site, bureau, label="Faïence", start=_january(1), end=_january(2), team=[tiler])
    page = _read(login_client(tiler), reverse("worksites:list"))
    assert _focus(page) == ["Votre étape : Faïence"]
    assert "Fin prévue le 02.01, 3 jours de retard" in page


def test_someone_without_a_step_of_his_own(login_client, bureau, technicien, tiler, technicien_b):
    """Un ouvrier de l'équipe du chantier garde l'étape à suivre ; un sous-traitant dont l'étape
    est terminée ne lit pas celle d'une autre équipe comme la sienne."""
    site = make.worksite(bureau, name="Villa partagée", team=[technicien])
    done = make.step(site, bureau, label="Chape", start=_january(4), team=[tiler, technicien_b])
    make.step(site, bureau, label="Peinture", start=_january(11), team=[technicien_b])
    make.finish(done, technicien_b)
    listed = reverse("worksites:list")
    assert _focus(_read(login_client(technicien), listed)) == [
        "Étape 2 sur 2 : Peinture, dès le 11.01"
    ]
    assert _focus(_read(login_client(tiler), listed)) == []


# La fiche -----------------------------------------------------------------------------------------


def test_his_step_carries_its_mark_on_the_sheet(login_client, office, site, technicien, tiler):
    for person in (technicien, tiler):
        page = _read(login_client(person), _sheet(site))
        steps = page.split('<li class="ws-step ')[1:]
        assert ["Votre étape" in step for step in steps] == [False, True], person
    assert "Votre étape" not in _read(office, _sheet(site))


def test_no_mark_when_every_step_is_his(login_client, bureau, technicien):
    site = make.worksite(bureau, name="Villa seule")
    make.step(site, bureau, label="Dépose", start=_january(6), team=[technicien])
    make.step(site, bureau, label="Pose", start=_january(7), team=[technicien])
    assert "Votre étape" not in _read(login_client(technicien), _sheet(site))


# L'accueil ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["ouvrier", "sous-traitant"])
def test_nothing_today_shows_the_next_step(login_client, site, technicien, tiler, role):
    person = technicien if role == "ouvrier" else tiler
    home = "/" if role == "ouvrier" else reverse("subcontractors:home")
    page = _read(login_client(person), home)
    assert "Rien de prévu aujourd'hui." in page
    assert "Votre prochaine étape : mardi 19.01" in page
    after = page.split("Votre prochaine étape")[1]
    assert "Villa des Tilleuls – Carrelage" in after
    assert "du 19.01.2027 au 26.01.2027" in after.replace("Du ", "du ")
    assert f'href="{_sheet(site)}' in after


def test_a_working_day_does_not_show_the_next_step(login_client, site, technicien_b):
    page = _read(login_client(technicien_b), "/")
    assert "Villa des Tilleuls – Colonnes" in page
    assert "Votre prochaine étape" not in page


def test_the_tile_says_it_counts_today(login_client, site, tiler):
    page = _read(login_client(tiler), reverse("subcontractors:home"))
    assert '<span class="count">0</span> <span class="label">Chantier aujourd\'hui</span>' in page


@pytest.mark.parametrize("name", ["photo_add", "observation_add", "extra_add", "document_send"])
def test_the_next_step_is_chosen_while_none_has_begun(login_client, site, technicien, name):
    """Son étape commence dans deux semaines : elle est déjà choisie, pour une photo comme pour un
    document (recette R33-13, D-833)."""
    page = login_client(technicien).get(reverse(f"worksites:{name}", args=[site.number]))
    tiles = site.steps.get(label="Carrelage")
    assert f'<option value="{tiles.pk}" selected>' in page.content.decode()
