"""Les photos d'un chantier (recette du 22.12.2026) : chacune s'ouvre en grand dans l'application,
avec ses voisines (R33-2, R33-3, D-679) ; l'onglet « Photos » les range par étape (R33-4, D-680) ;
l'étape en cours de la personne est déjà choisie quand elle en ajoute (R33-11, D-681). Comptes et
données fictifs."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.worksites import extras, files, services
from apps.worksites.models import Photo
from tests import factories
from tests import files as test_files
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _at(photo, minutes):
    """Une photo ajoutée il y a tant de minutes : l'ordre ne dépend pas de la vitesse du test."""
    at = timezone.now() - timedelta(minutes=minutes)
    Photo.objects.filter(pk=photo.pk).update(uploaded_at=at)
    photo.refresh_from_db()
    return photo


def _open(site, photo, within="") -> str:
    url = reverse("worksites:photo_open", args=[site.number, photo.pk])
    return f"{url}?dans={within}" if within else url


def _read(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200, url
    return response.content.decode()


def _link(page, rel) -> str:
    """Adresse d'un lien par son ``rel`` (« prev », « next ») ; vide s'il n'y est pas."""
    found = re.search(rf'<a [^>]*rel="{rel}"[^>]*>', page)
    return re.search(r'href="([^"]*)"', found.group()).group(1) if found else ""


def _close(page) -> str:
    return re.search(r"<a [^>]*data-viewer-close[^>]*>", page).group()


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes et attentes", team=[technicien])


@pytest.fixture
def four(site, step, technicien):
    """Quatre photos de l'étape, la plus récente d'abord, et une du chantier sans étape."""
    photos = [
        _at(make.photo(site, technicien, step_=step, name=f"colonne-{rank}.png"), rank)
        for rank in range(1, 5)
    ]
    _at(make.photo(site, technicien, name="facade.png"), 0)
    return photos


def test_a_photo_opens_in_the_application(field, site, step, four):
    """La photo entière, son étape, qui et quand, « Fermer » : ni menu, ni onglets autour."""
    photo = four[1]
    page = _read(field, _open(site, photo))
    assert f'src="{reverse("worksites:photo", args=[site.number, photo.pk])}"' in page
    assert re.search(r"<h1[^>]*>Colonnes et attentes</h1>", page)
    assert "Tom Terrain" in page
    assert f"{timezone.localtime(photo.uploaded_at):%d.%m.%Y à %H:%M}" in page
    assert "Fermer" in _close(page) + page and "?onglet=photos" in _close(page)
    assert 'class="tabbar"' not in page and 'id="site-nav"' not in page


def test_the_photos_of_a_step_follow_one_another(field, site, step, four):
    """« +2 » mène aux photos de l'étape, et d'elle seule : la plus récente d'abord, sans tourner
    en rond ; « Fermer » revient à l'étape."""
    pages = [_read(field, _open(site, photo, "etape")) for photo in four]
    for rank, page in enumerate(pages, start=1):
        assert f"{rank} sur 4" in page
        assert f"#etape-{step.pk}" in _close(page)
        assert page.count("/vignette/") == 4  # les quatre en petit, d'un coup d'œil
    links = [_open(site, photo, "etape") for photo in four]
    assert [_link(page, "next") for page in pages] == [*links[1:], ""]
    assert [_link(page, "prev") for page in pages] == ["", *links[:3]]


def test_the_sheet_opens_each_photo_with_its_neighbours(field, site, step, four, technicien):
    """Une photo touchée sur une étape s'ouvre avec celles de l'étape, « +2 » compris ; celle
    d'une observation, avec celles de l'observation."""
    note = files.add_observation(
        site,
        actor=technicien,
        text="Vanne à changer",
        step=step,
        reduced=files.reduce_all([test_files.image(name="vanne.png", size=(32, 24))]),
    )
    noted = note.photos.get()
    page = _read(field, reverse("worksites:detail", args=[site.number]))
    assert f'href="{_open(site, noted, "etape")}"' in page
    assert f'href="{_open(site, noted, "observation")}"' in page
    assert "+3" in page
    alone = _read(field, _open(site, noted, "observation"))
    assert "Fermer" in alone and not _link(alone, "next") and not _link(alone, "prev")
    tab = _read(field, reverse("worksites:detail", args=[site.number]) + "?onglet=photos")
    assert f'href="{_open(site, four[0])}"' in tab


def test_all_the_photos_follow_the_order_of_the_tab(field, site, step, four):
    """Ouverte depuis « Photos », la suite est celle de l'onglet : par étape, « Sans étape » à la
    fin."""
    last = _read(field, _open(site, four[3]))
    without = Photo.objects.get(step=None)
    assert "4 sur 5" in last and _link(last, "next") == _open(site, without)
    assert re.search(r"<h1[^>]*>Sans étape</h1>", _read(field, _open(site, without)))


def test_who_may_open_a_photo(login_client, make_user, site, step, four, bureau, technicien_b):
    """Mêmes droits que la photo elle-même, contrôlés à chaque demande : 404 pour un autre ouvrier,
    403 pour un autre sous-traitant (comme toute adresse qui n'est pas la sienne)."""
    mine = factories.subcontractor(factories.company(bureau))
    stranger = factories.subcontractor(factories.company(bureau, name="Autre Exemple Sàrl"))
    step.team.add(mine)
    url = _open(site, four[0], "etape")
    expected = [
        (make_user("direction.voir", role="direction"), 200),
        (bureau, 200),
        (step.team.get(username="technicien.test"), 200),
        (technicien_b, 404),
    ]
    for person, status in expected:
        assert login_client(person).get(url).status_code == status, person
    for person, status in ((mine, 200), (stranger, 403)):
        activate_two_factor(person)
        assert login_client(person).get(url).status_code == status, person


def test_a_photo_taken_away_or_of_another_worksite_does_not_open(field, site, four, bureau):
    other = make.worksite(bureau, name="Autre chantier")
    assert field.get(_open(other, four[0])).status_code == 404
    files.remove_photo(four[0], actor=bureau)
    assert field.get(_open(site, four[0])).status_code == 404
    assert "3 sur 3" in _read(field, _open(site, four[3], "etape"))


def test_a_subcontractor_never_learns_of_an_extra_work(
    login_client, site, step, bureau, technicien
):
    """Une photo d'un travail supplémentaire : l'équipe la voit avec celles du travail ; un
    sous-traitant n'apprend jamais qu'il existe, même par l'adresse (D-330)."""
    work = extras.add(
        site,
        actor=technicien,
        text="Second lavabo demandé par le client",
        step=step,
        reduced=files.reduce_all([test_files.image(name="lavabo.png", size=(32, 24))]),
    )
    photo = work.photos.get()
    make.photo(site, technicien, step_=step)
    sub = factories.subcontractor(factories.company(bureau))
    step.team.add(sub)
    activate_two_factor(sub)
    team = _read(login_client(technicien), _open(site, photo, "travail"))
    assert f"#travail-{work.pk}" in _close(team) and not _link(team, "next")
    page = _read(login_client(sub), _open(site, photo, "travail"))
    assert "?onglet=photos" in _close(page) and "2 sur 2" in page
    assert "travail" not in page.lower().replace("?dans=travail", "")


def test_the_tab_puts_the_photos_under_their_step(field, site, step, four, bureau, technicien):
    """Le nom de l'étape en titre, dans l'ordre du chantier, la photo la plus récente d'abord ;
    « Sans étape » à la fin ; une étape sans photo n'a pas de titre."""
    before = make.step(site, bureau, label="Dépose", start=make.today() - timedelta(days=9))
    make.step(site, bureau, label="Finitions", start=make.today() + timedelta(days=9))
    old = make.photo(site, technicien, step_=before, name="ancienne.png")
    page = _read(field, reverse("worksites:detail", args=[site.number]) + "?onglet=photos")
    tab = page[page.index('class="ws-photos-block"') :]
    titles = re.findall(r"<h3[^>]*>\s*(.*?)\s*</h3>", tab, flags=re.DOTALL)
    assert [re.sub(r"<[^>]+>|\s+", " ", title).split("(")[0].strip() for title in titles] == [
        "Dépose",
        "Colonnes et attentes",
        "Sans étape",
    ]
    shown = [int(pk) for pk in re.findall(r"/photos/(\d+)/voir/", tab)]
    assert shown == [old.pk, *[photo.pk for photo in four], Photo.objects.get(step=None).pk]


# Étape déjà choisie (R33-11) -----------------------------------------------------------------


def _chosen(client, name, site, query="") -> str:
    """Étape déjà choisie dans la liste d'un formulaire d'ajout ; vide : « sans étape »."""
    page = _read(client, reverse(f"worksites:{name}", args=[site.number]) + query)
    select = re.search(r'<select name="step".*?</select>', page, flags=re.DOTALL).group()
    found = re.search(r'<option value="(\d*)" selected', select)
    return found.group(1) if found else ""


@pytest.mark.parametrize("name", ["photo_add", "observation_add", "extra_add"])
def test_the_current_step_is_already_chosen(field, site, step, bureau, technicien_b, name):
    """Celle où la personne travaille : ni celle d'une autre équipe, ni une étape à venir ; un
    bouton « Photo » d'une autre étape garde la sienne."""
    other = make.step(site, bureau, label="Carrelage", team=[technicien_b])
    services.update_step(
        other, actor=bureau, label="Carrelage", start_date=make.today(),
        end_date=make.today() + timedelta(days=3), team=[technicien_b],
    )  # fmt: skip
    assert _chosen(field, name, site) == str(step.pk)
    assert _chosen(field, name, site, f"?etape={other.pk}") == str(other.pk)


def test_the_next_step_is_chosen_and_nothing_after_the_last(field, site, step, technicien):
    """Aucune étape en cours : sa prochaine (recette R33-13, D-833), et « Le chantier (sans étape) »
    quand tout est terminé ; une étape en retard est encore celle où l'on travaille."""
    late = make.today() - timedelta(days=4)
    services.update_step(
        step, actor=technicien, label=step.label, start_date=late, end_date=late, team=[technicien]
    )
    assert _chosen(field, "photo_add", site) == str(step.pk)
    make.finish(step, technicien)
    assert _chosen(field, "photo_add", site) == ""
    soon = make.today() + timedelta(days=4)
    following = make.step(site, technicien, label="Finitions", start=soon, team=[technicien])
    assert _chosen(field, "photo_add", site) == str(following.pk)


def test_the_office_finds_the_step_in_progress(office, site, step, bureau, technicien_b):
    """Le bureau n'est d'aucune équipe : la dernière étape commencée."""
    make.step(
        site,
        bureau,
        label="Dépose",
        start=make.today() - timedelta(days=9),
        end=make.today(),
        team=[technicien_b],
    )
    assert _chosen(office, "observation_add", site) == str(step.pk)
