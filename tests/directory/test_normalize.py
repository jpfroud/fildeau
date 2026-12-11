"""Normalisation des noms, adresses et lieux : base des doublons évités (FR-023, D-023)."""

import pytest

from apps.directory import normalize


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("  Régie  Fictive & Fils SA ", "regie fictive fils sa"),
        ("ÉCOLE", "ecole"),
        ("Saint-Jean", "saint jean"),
        ("l'Écluse", "l ecluse"),
        ("", ""),
        (None, ""),
    ],
)
def test_text_ignores_case_accents_spaces_and_punctuation(value, expected):
    assert normalize.text(value) == expected


def test_same_address_written_differently_gives_the_same_key():
    written = normalize.building_key("Avenue de Sainte-Clotilde", "12 A", "1205", "Genève")
    abbreviated = normalize.building_key("av. de Ste Clotilde", "12a", "1205", "GENEVE")
    assert written == abbreviated == "avenue de sainte clotilde 12a 1205 geneve"


@pytest.mark.parametrize(
    ("short", "long"),
    [
        ("ch. des Vignes", "Chemin des Vignes"),
        ("Rte de Berne", "route de berne"),
        ("Bd du Pont", "Boulevard du Pont"),
        ("Pl. du Marché", "Place du Marché"),
        ("St-Laurent", "Saint-Laurent"),
    ],
)
def test_common_street_abbreviations(short, long):
    assert normalize.building_key(short, "1", "1000", "X") == normalize.building_key(
        long, "1", "1000", "X"
    )


def test_number_typed_in_the_street_field_gives_the_same_key():
    assert normalize.building_key("Rue du Rhône 8", "", "1204", "Genève") == (
        normalize.building_key("rue du rhone", "8", "1204", "geneve")
    )


def test_postal_code_keeps_digits_only():
    assert normalize.building_key("Rue A", "1", " 1000 ", "X") == normalize.building_key(
        "Rue A", "1", "1000", "X"
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2e", "2"),
        ("2ème étage", "2"),
        ("2", "2"),
        ("1er", "1"),
        ("Rez", "rez"),
        ("RDC", "rez"),
        ("rez-de-chaussée", "rez"),
        ("Sous-sol", "ss"),
        ("-1", "-1"),
        ("Combles", "combles"),
        ("", ""),
    ],
)
def test_floor_key(value, expected):
    assert normalize.floor_key(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("App. 12", "12"),
        ("N° 12", "12"),
        ("appartement 12", "12"),
        ("12", "12"),
        ("App", "app"),
        ("Buanderie", "buanderie"),
        ("Cage d'escalier", "cage d escalier"),
        ("Maison", "maison"),
    ],
)
def test_designation_key(value, expected):
    assert normalize.designation_key(value) == expected


def test_search_tokens():
    assert normalize.tokens("  Genève, rue ") == ["geneve", "rue"]
    assert normalize.tokens("St-Jean") == ["st", "jean"]
    assert normalize.tokens("") == []


def test_address_search_tokens_expand_abbreviations_like_the_key():
    assert normalize.address_tokens("av. St-Jean 3") == ["avenue", "saint", "jean", "3"]
