"""Numéros mal lus sur un bon : référence, numéro de rue, étage (D-896, D-899). Textes fictifs."""

import pytest

from apps.intake import proposals

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Bon de travail 2026", ""),
        ("Référence : 2026", ""),
        ("Notre référence : 021 000 00 00", ""),
        ("Bon de travail n° 2026 - 118", "2026-118"),
        ("Bon de travail n° 2026-118", "2026-118"),
        ("Commande No: 4500 123 456", "4500 123 456"),
        ("Bon de travail 4512 079 000 00 00", "4512"),
        ("Mandat 4512 12 rue des Essais", "4512"),
        ("Bon n° 4711 18.12.2026", "4711"),
        ("Bon n° 2026 - 18.12.2026", ""),
        ("N/réf. : AB/12.34", "AB/12.34"),
        ("Mandat 12", ""),
    ],
)
def test_reference(line, expected):
    assert proposals.reference_in([line]) == expected


def test_a_year_lets_the_real_reference_through():
    lines = ["Bon de travail 2026", "Référence : AB-4711"]
    assert proposals.reference_in(lines) == "AB-4711"


@pytest.mark.parametrize("number", ["3bis", "3 bis", "3ter", "3", "3A"])
@pytest.mark.parametrize("pattern", ["Chemin du Moulin {}, 1000 X", "{} chemin du Moulin, 1000 X"])
def test_street_number(number, pattern):
    line = pattern.format(number).replace("1000 X", "1000 Exempleville")
    address = proposals.propose(f"Bon n° BT-55\nImmeuble : {line}\nTravaux : robinet").address
    assert address and address.number.replace(" ", "") == number.replace(" ", "")
    assert address.postal_code == "1000"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("Logement : -1er étage", "-1er"),
        ("Buanderie, étage -1", "-1"),
        ("Logement : 1er étage", "1er"),
        ("Mme Exemple - 1er étage", "1er"),
        ("Appartement 12 -1er étage", "1er"),
    ],
)
def test_floor(line, expected):
    text = f"Bon n° 4711\nImmeuble : Rue des Essais 12, 1000 Exempleville\n{line}\nTravaux : pompe"
    assert proposals.propose(text).floor == expected
