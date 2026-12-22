"""Initiales d'une personne (spec 002, FR-011 ; D-074, D-547) : la seule façon de les écrire."""

import pytest

from apps.core.initials import distinct_initials, own_initials


class Person:
    def __init__(self, pk, first="", last="", username=None):
        self.pk, self.first_name, self.last_name = pk, first, last
        self.username = username if username is not None else f"compte{pk}"


def test_initials_are_first_name_and_last_name_letters():
    assert distinct_initials([Person(1, "Tom", "Terrain"), Person(2, "élodie", "ébène")]) == {
        1: "TT",
        2: "ÉÉ",
    }


def test_same_initials_grow_until_they_differ():
    assert distinct_initials([Person(1, "Jean", "Dupont"), Person(2, "Julie", "Droz")]) == {
        1: "JDu",
        2: "JDr",
    }


def test_initials_that_differ_only_by_case_also_grow():
    found = distinct_initials([Person(1, "Ana", "Bel", username="ab"), Person(2, username="abc")])
    assert len({label.casefold() for label in found.values()}) == 2


def test_three_people_with_the_same_initials():
    found = distinct_initials(
        [Person(1, "Marc", "Muller"), Person(2, "Marie", "Martin"), Person(3, "Max", "Meyer")]
    )
    assert found == {1: "MMu", 2: "MMa", 3: "MMe"}


def test_initials_fall_back_to_the_account_name():
    assert distinct_initials([Person(1, username="technicien.test")]) == {1: "TE"}


def test_homonyms_are_numbered_and_stay_short():
    """Mêmes noms complets : numérotés dans l'ordre des comptes, jamais le compte en entier."""
    twins = distinct_initials(
        [Person(1, "Léa", "Roux", "lea.roux"), Person(2, "Léa", "Roux", "lea.r")]
    )
    assert twins == {1: "LR2", 2: "LR1"}
    many = distinct_initials([Person(n, "Essai", "Terrain", f"e2e.{n}") for n in range(1, 5)])
    assert sorted(many.values()) == ["ET1", "ET2", "ET3", "ET4"]
    accounts = distinct_initials(
        [Person(1, username="e2e.bureau.1"), Person(2, username="e2e.bureau.2")]
    )
    assert sorted(accounts.values()) == ["E21", "E22"]


def test_digits_of_a_name_are_kept():
    found = distinct_initials([Person(1, "Démo", "Technicien"), Person(2, "Démo", "Technicien 2")])
    assert found == {1: "DT", 2: "DT2"}
    assert distinct_initials([Person(3, "Équipe 3")]) == {3: "ÉQ3"}


def test_initials_with_only_one_name():
    assert distinct_initials([Person(1, "Tom")]) == {1: "TO"}


@pytest.mark.parametrize(
    ("first", "last", "username", "mark"),
    [
        ("Camille", "Exemple", "camille", "CE"),
        ("émile", "zola", "emile", "ÉZ"),
        ("Démo", "Technicien 2", "technicien.demo2", "DT2"),
        ("Noé", "", "noe", "NO"),
        ("", "", "bureau.demo", "BU"),
        ("", "", "", "?"),
    ],
)
def test_my_own_mark_is_the_short_one(first, last, username, mark):
    """Sa propre pastille est à côté de son nom entier : rien à distinguer."""
    assert own_initials(Person(1, first, last, username)) == mark
