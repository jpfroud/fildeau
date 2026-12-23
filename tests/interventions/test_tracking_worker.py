"""« Suivi », « Plus de filtres » : les travaux d'un intervenant (recette du 22.12.2026, R22-1,
D-796). Son nom tapé dans la recherche ne trouve que ses homonymes du répertoire. Comptes et
interventions fictifs.
"""

import io
import re
import zipfile
from datetime import date, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.interventions.models import Assignment, TimeEntry
from tests import factories

from .searches import SUIVI, tracking

pytestmark = pytest.mark.django_db

EXPORTS = [reverse("exports:list_csv"), reverse("exports:list_xlsx")]
DAY = date(2026, 11, 3)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _hours(intervention, worker, by, **extra) -> TimeEntry:
    return TimeEntry.objects.create(
        intervention=intervention,
        worker=worker,
        day=DAY,
        duration_minutes=60,
        entered_by=by,
        **extra,
    )


def _choices(client) -> list[str]:
    """Ce que montre la liste « Intervenant » : chaque choix, et le titre de chaque groupe."""
    page = client.get(SUIVI).content.decode()
    options = re.search(r'<select name="intervenant".*?</select>', page, re.S)[0]
    return re.findall(r'(?<=label=")[^"]+|(?<=>)[^<>]+(?=</option>)', options)


@pytest.fixture
def works(bureau, technicien, technicien_b):
    """Une prévue pour Tom, une pour l'autre où Tom a des heures, une sans personne."""
    his = factories.planned(bureau, [technicien], DAY)
    helped = factories.planned(bureau, [technicien_b], DAY)
    _hours(helped, technicien, bureau)
    factories.intervention(bureau)
    return his, helped


def test_the_works_of_a_person_planned_or_with_hours(office, works, technicien, technicien_b):
    his, helped = works
    assert set(tracking(office, "", intervenant=technicien.pk)) == {his.number, helped.number}
    assert tracking(office, "", intervenant=technicien_b.pk) == [helped.number]


def test_hours_taken_back_no_longer_count(office, bureau, works, technicien_b):
    his, helped = works
    _hours(his, technicien_b, bureau, removed_at=timezone.now(), removed_by=bureau)
    assert tracking(office, "", intervenant=technicien_b.pk) == [helped.number]


def test_it_adds_up_with_the_other_filters_and_stays_in_the_address(office, works, technicien):
    his, _ = works
    street = his.location.building.street
    page = office.get(SUIVI, {"intervenant": technicien.pk, "adresse": street, "q": his.number})
    page = page.content.decode()
    assert page.count('<td class="number">') == 1 and his.number in page
    name = technicien.display_name
    assert f"Intervenant : <strong>{name}</strong>" in page
    assert '>Plus de filtres<span id="more-filters-active"><span aria-hidden="true"> (2)' in page
    assert f'<option value="{technicien.pk}" selected>{name}</option>' in page


def test_the_field_team_first_then_those_who_left(office, bureau, make_user, works, technicien):
    """L'équipe du terrain à son nom ; quelqu'un du bureau qui a des heures ; à la fin, sous
    « Partis », les comptes fermés qui ont travaillé, jamais les autres."""
    left = make_user("ada.partie.test", "technicien", first_name="Ada", last_name="Ancienne")
    never = make_user("zoe.jamais.test", "technicien", first_name="Zoé", last_name="Jamais")
    make_user("eva.bureau.test", "bureau", first_name="Eva", last_name="Bureau")
    _hours(works[0], left, bureau)
    _hours(works[0], bureau, bureau)
    for worker in (left, never):
        worker.is_active = False
        worker.save()
    shown = _choices(office)
    assert shown[0] == "Tous" and shown[-2:] == ["Partis", "Ada Ancienne"]
    assert technicien.display_name in shown and bureau.display_name in shown
    assert "Zoé Jamais" not in shown and "Eva Bureau" not in shown
    assert tracking(office, "", intervenant=left.pk) == [works[0].number]
    page = office.get(SUIVI, {"etat": "toutes", "intervenant": left.pk}).content.decode()
    assert "Intervenant : <strong>Ada Ancienne</strong>" in page


def test_nobody_gone_no_empty_group(office, works):
    assert "Partis" not in _choices(office)


def test_a_subcontractor_is_proposed_once_he_has_a_work(office, bureau, direction, works):
    """Il ne travaille que sur les chantiers : proposé d'office, il ne trouverait jamais rien."""
    sam = factories.subcontractor(factories.company(direction))
    assert sam.display_name not in _choices(office)
    Assignment.objects.create(intervention=works[0], worker=sam, assigned_by=bureau)
    assert sam.display_name in _choices(office) and "Partis" not in _choices(office)
    assert tracking(office, "", intervenant=sam.pk) == [works[0].number]
    sam.access_ends_on = timezone.localdate() - timedelta(days=1)
    sam.save()
    assert _choices(office)[-2:] == ["Partis", sam.display_name]


@pytest.mark.parametrize("value", ["0", "999999", "abc", "1 OR 1"])
def test_an_unknown_person_shows_no_misleading_list(office, works, value):
    page = office.get(SUIVI, {"etat": "toutes", "intervenant": value}).content.decode()
    assert "Aucune liste n'est affichée" in page and '<td class="number">' not in page


@pytest.mark.parametrize("url", EXPORTS)
def test_the_file_keeps_the_rows_and_never_the_name(office, works, technicien, url):
    """D-593 : les fichiers n'ont pas de colonne « Intervenant », ni son nom dans le leur."""
    response = office.get(url, {"etat": "toutes", "intervenant": technicien.pk})
    content = response.content
    if url.endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(content)) as book:
            content = b"".join(book.read(name) for name in book.namelist())
    assert response.status_code == 200
    assert all(work.number.encode() in content for work in works)
    said = content + response["Content-Disposition"].encode()
    for word in (*technicien.display_name.split(), technicien.username):
        assert word.encode() not in said


@pytest.mark.parametrize("role", ["technicien", "sous_traitant"])
def test_only_the_office_filters_by_person(
    login_client, direction, works, technicien, technicien_b, role
):
    """Un ouvrier ne lit jamais les travaux d'un autre par ce filtre, ni les siens ici."""
    worker = technicien
    if role == "sous_traitant":
        worker = factories.subcontractor(factories.company(direction))
    client = login_client(worker)
    for url in (SUIVI, *EXPORTS):
        for person in (worker, technicien_b):
            response = client.get(url, {"etat": "toutes", "intervenant": person.pk})
            assert response.status_code == 403
            assert not any(work.number.encode() in response.content for work in works)


def test_one_read_for_the_whole_list(
    office, bureau, make_user, works, django_assert_max_num_queries
):
    """Dix intervenants de plus ne coûtent pas une lecture de plus."""
    with CaptureQueriesContext(connection) as before:
        office.get(SUIVI, {"etat": "toutes"})
    for number in range(10):
        make_user(f"equipe{number}.test", "technicien", first_name="Equipe", last_name=f"N{number}")
    with django_assert_max_num_queries(len(before)):
        office.get(SUIVI, {"etat": "toutes"})
