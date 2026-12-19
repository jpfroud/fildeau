"""Groupe « Groupes de discussion » de la recherche globale (lot F8, T014 ; FR-020).

Le nom seulement, jamais un message ni un fichier ; les groupes dont on est membre, tous pour
la Direction ; aucun « Voir tout ». Données fictives seulement.
"""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from tests import factories

pytestmark = pytest.mark.django_db


def _group(user, text):
    return dict(search.providers())["groupes"].search(user, text)


def test_the_name_by_the_start_of_words_without_accents(bureau):
    group = factories.chat_group(bureau, name="Équipe Chantier Pâquis")
    for typed in ("equipe", "PAQUIS", "chantier paq"):
        (hit,) = _group(bureau, typed).hits
        assert hit.title == "Équipe Chantier Pâquis", typed
        assert hit.url == reverse("chat:conversation", args=[group.pk])
    assert _group(bureau, "quipe") is None


def test_never_a_message_nor_a_file(bureau):
    group = factories.chat_group(bureau, name="Groupe fictif")
    message = factories.chat_message(group, bureau, text="Robinet introuvable")
    factories.chat_file(message, name="plan-robinet.pdf")
    assert _group(bureau, "robinet") is None


def test_the_bureau_finds_only_its_groups(bureau, direction, make_user):
    other = make_user("autre.bureau", role="bureau")
    factories.chat_group(other, name="Groupe Témoin des autres")
    assert _group(bureau, "temoin") is None


def test_the_direction_finds_every_group(direction, make_user):
    other = make_user("autre.bureau", role="bureau")
    foreign = factories.chat_group(other, name="Groupe Témoin des autres")
    own = factories.chat_group(direction, name="Groupe Témoin à soi")
    hits = {hit.title: hit for hit in _group(direction, "temoin").hits}
    assert hits["Groupe Témoin à soi"].url == reverse("chat:conversation", args=[own.pk])
    # Pas membre : la page des membres, celle que la Direction ouvre (FR-002a).
    assert hits["Groupe Témoin des autres"].url == reverse("chat:members", args=[foreign.pk])
    assert hits["Groupe Témoin des autres"].detail.endswith("vous n'en êtes pas membre")


def test_archived_groups_come_after_and_say_so(bureau):
    archived = factories.chat_group(
        bureau, name="Groupe Témoin ancien", archived_at=timezone.now(), archived_by=bureau
    )
    factories.chat_group(bureau, name="Groupe Témoin actif")
    group = _group(bureau, "temoin")
    assert [hit.title for hit in group.hits] == ["Groupe Témoin actif", "Groupe Témoin ancien"]
    assert group.hits[1].url == reverse("chat:conversation", args=[archived.pk])
    assert "archivé" in group.hits[1].detail


def test_no_see_all_and_one_query(bureau, django_assert_num_queries):
    for index in range(12):
        factories.chat_group(bureau, name=f"Groupe Témoin {index}")
    with django_assert_num_queries(1):
        group = _group(bureau, "temoin")
    assert group.total == 12 and len(group.hits) == search.SHOWN
    assert group.more_url == ""


def test_the_technician_gets_no_group(technicien):
    factories.chat_group(technicien, name="Groupe Témoin")
    assert _group(technicien, "temoin") is None
