"""Un téléphone à qui Excel a retiré son 0 le retrouve à l'import (constat R56-10, D-732).

L'aperçu dit combien sont complétés : ceux des clients à créer seulement, puisque la fiche d'un
client déjà là n'est pas changée.
"""

import pytest

from apps.directory.models import Requester
from apps.tables.imports import directory, flow
from tests import factories
from tests.tables import files

pytestmark = pytest.mark.django_db

HEAD = ("Type de client", "Nom du client", "Téléphone", "Rue", "Numéro", "NPA", "Localité")
NO_PLACE = ("", "", "", "")


def _verify(rows, user) -> tuple[flow.Preview, bytes]:
    content = files.xlsx([HEAD, *rows])
    return flow.verify(directory.KIND, "clients.xlsx", content, user), content


def _row(name, phone, place=NO_PLACE):
    return ("Régie", name, phone, *place)


def test_the_zero_comes_back_and_the_preview_counts_it(direction):
    rows = [
        _row("Un", 220000099),  # un nombre d'Excel, son 0 perdu
        _row("Deux", 220000099.0),
        _row("Trois", "78 000 00 11"),
        _row("Quatre", "022 000 00 99"),
        _row("Cinq", "+41 22 000 00 99"),
        _row("Six", "0041 22 000 00 99"),
        _row("Sept", None),
    ]
    preview, content = _verify(rows, direction)
    assert preview.announced == ["3 téléphones complétés par un 0."]
    done = flow.run(directory.KIND, "clients.xlsx", content, direction, preview.token)
    assert done.created == 7
    assert dict(Requester.objects.values_list("name", "phone")) == {
        "Un": "022 000 00 99",
        "Deux": "022 000 00 99",
        "Trois": "078 000 00 11",
        "Quatre": "022 000 00 99",
        "Cinq": "+41 22 000 00 99",
        "Six": "0041 22 000 00 99",
        "Sept": "",
    }


def test_only_the_phones_really_written_are_counted(direction):
    """Client déjà là : son téléphone n'est pas changé ; client sur deux lignes : le premier de ses
    téléphones est écrit, une fois."""
    factories.requester(name="Déjà là", phone="022 111 11 11")
    here = ("Rue des Essais", "1", "1200", "Genève")
    there = ("Rue des Essais", "2", "1200", "Genève")
    rows = [
        _row("Déjà là", 220000099, here),
        _row("Nouvelle", 780000011, here),
        _row("Nouvelle", 780000011, there),
    ]
    preview, content = _verify(rows, direction)
    assert preview.announced == ["1 téléphone complété par un 0."]
    flow.run(directory.KIND, "clients.xlsx", content, direction, preview.token)
    assert Requester.objects.get(name="Déjà là").phone == "022 111 11 11"
    assert Requester.objects.get(name="Nouvelle").phone == "078 000 00 11"


def test_a_file_without_such_a_phone_says_nothing(direction):
    preview, _content = _verify([_row("Un", "022 000 00 99")], direction)
    assert preview.announced == []


def test_a_client_written_on_two_lines_keeps_the_first_phone_and_the_first_email(direction):
    """La fiche naît de la première ligne ; ce qui lui manque vient des suivantes, sans rien
    remplacer : un téléphone écrit sur la deuxième ligne n'est plus perdu."""
    head = (*HEAD, "E-mail")
    rows = [
        ("Régie", "Nouvelle", "", "Rue des Essais", "1", "1200", "Genève", ""),
        ("Régie", "Nouvelle", 780000011, "Rue des Essais", "2", "1200", "Genève", "un@example.com"),
        ("Régie", "Nouvelle", 780000022, "Rue des Essais", "3", "1200", "Genève", "x@example.com"),
    ]
    content = files.xlsx([head, *rows])
    preview = flow.verify(directory.KIND, "clients.xlsx", content, direction)
    assert preview.announced == ["1 téléphone complété par un 0."]
    flow.run(directory.KIND, "clients.xlsx", content, direction, preview.token)
    client = Requester.objects.get()
    assert (client.phone, client.email) == ("078 000 00 11", "un@example.com")
