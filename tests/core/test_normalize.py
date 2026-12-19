"""Règle des noms dans le socle (lot F11, revue R1 du plan, T005) : une seule règle pour le
Répertoire et les entreprises des comptes, mêmes clés qu'avant."""

from apps.core import normalize as core
from apps.directory import normalize as directory


def test_the_directory_reuses_the_rule_of_the_core():
    assert directory.text is core.text
    assert directory.name_key is core.name_key
    assert directory.NAME_KEY_LENGTH == core.NAME_KEY_LENGTH == 255


def test_keys_stay_what_they_were():
    assert core.text("  Sanitaire   Exemple  ") == "sanitaire exemple"
    assert core.name_key("Électricité Œuvre & Cie") == "electricite oeuvre cie"
    assert core.name_key("Ærø-Sanitaire SA") == "aero sanitaire sa"
    assert core.name_key("L'Atelier du Rhône, Sàrl.") == "l atelier du rhone sarl"
    assert core.text("") == "" and core.text(None) == ""


def test_a_very_long_name_is_cut_to_the_length_of_the_column():
    assert len(core.name_key("Œ" * 300)) == 255
