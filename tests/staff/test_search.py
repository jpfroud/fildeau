"""Groupe « Employés » de la recherche globale et liste « Employés » (lot F8, T013 ; R5, R7).

Une seule règle pour les deux : un morceau du prénom, du nom ou de la fonction (et de
l'identifiant pour la Direction), accents ignorés ; le Bureau ne voit que les comptes actifs.
Données fictives seulement.
"""

from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.staff.models import Employee
from apps.staff.search import employees_for, searched

pytestmark = pytest.mark.django_db


def _group(user, text):
    return dict(search.providers())["employes"].search(user, text)


@pytest.fixture
def staff(make_user):
    helene = make_user("helene.e", role="technicien", first_name="Hélène", last_name="Évêque")
    Employee.objects.filter(user=helene).update(job_title="Monteuse sanitaire")
    former = make_user(
        "ines.a", role="technicien", first_name="Inès", last_name="Ancienne", is_active=False
    )
    return {"helene": helene, "former": former}


@pytest.mark.parametrize("typed", ["helene", "HELENE", "eveque", "vequ", "monteuse sanit"])
def test_accents_are_ignored_in_the_list_and_the_group(login_client, bureau, staff, typed):
    page = login_client(bureau).get(reverse("staff:list"), {"q": typed}).content.decode()
    assert staff["helene"].display_name in page
    assert [hit.title for hit in _group(bureau, typed).hits] == ["Hélène Évêque"]


def test_the_group_counts_like_the_list(login_client, bureau, direction, staff, make_user):
    for index in range(12):
        make_user(f"monteur.{index}", role="technicien", last_name=f"Monteur{index}")
    for user in (bureau, direction):
        group = _group(user, "monteur")
        listed = searched(employees_for(user), "monteur", direction=user.allows("direction"))
        assert group.total == listed.count() == 12
        assert len(group.hits) == search.SHOWN
        assert group.more_url == f"{reverse('staff:list')}?{urlencode({'q': 'monteur'})}"


def test_the_bureau_never_finds_a_deactivated_account(bureau, direction, staff):
    assert _group(bureau, "ancienne") is None
    (hit,) = _group(direction, "ancienne").hits
    assert hit.title == "Inès Ancienne" and "compte désactivé" in hit.detail


def test_only_the_direction_searches_usernames(bureau, direction, staff):
    assert _group(bureau, "helene.e") is None
    assert _group(direction, "helene.e").total == 1


def test_a_hit_shows_the_job_or_the_role(bureau, staff):
    (hit,) = _group(bureau, "helene").hits
    assert hit.detail == "Monteuse sanitaire"
    assert hit.url == reverse("staff:detail", args=[staff["helene"].pk])
    Employee.objects.filter(user=staff["helene"]).update(job_title="")
    assert _group(bureau, "helene").hits[0].detail == "Technicien"


def test_an_account_without_card_is_still_found_by_its_name(bureau, staff):
    Employee.objects.filter(user=staff["helene"]).delete()
    assert _group(bureau, "helene").total == 1


def test_the_technician_gets_no_group(technicien, staff):
    assert _group(technicien, "helene") is None


def test_one_query_for_the_group(bureau, staff, django_assert_num_queries):
    with django_assert_num_queries(1):
        _group(bureau, "helene")
