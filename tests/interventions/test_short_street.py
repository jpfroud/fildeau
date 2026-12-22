"""Rue d'une barre étroite du planning (G7, D-362, D-452) : sans son type de voie ni son article."""

import pytest

from apps.interventions.planning import Bar, short_street


@pytest.mark.parametrize(
    ("line", "short"),
    [
        ("Rue de Modèleville 42", "Modèleville 42"),
        ("Rue du Rhône 12", "Rhône 12"),
        ("Rue des Fontaines 3", "Fontaines 3"),
        ("Rue de l'Exemple 12", "Exemple 12"),
        ("Rue de l’Arquebuse 10", "Arquebuse 10"),
        ("Chemin de la Montagne 15", "Montagne 15"),
        ("Avenue de Champel 24", "Champel 24"),
        ("Route de Saint-Julien 120", "Saint-Julien 120"),
        ("Boulevard Carl-Vogt 5", "Carl-Vogt 5"),
        ("Quai du Mont-Blanc 3", "Mont-Blanc 3"),
        ("Place du Molard 3", "Molard 3"),
        ("Ruelle du Four 2", "Four 2"),
        ("Allée des Tilleuls 4", "Tilleuls 4"),
        ("Promenade des Bastions 1", "Bastions 1"),
        ("Ch. des Vignes 3", "Vignes 3"),
        ("Av. de Frontenex 7", "Frontenex 7"),
        ("rte de Chêne 12", "Chêne 12"),
        ("Rue Pierre-Fatio 7", "Pierre-Fatio 7"),
        ("Rue de la Croix-Rouge 5", "Croix-Rouge 5"),
        (
            "Chemin des Grands-Champs-de-la-Vieille-Ferme 147bis",
            "Grands-Champs-de-la-Vieille-Ferme 147bis",
        ),
    ],
)
def test_a_narrow_bar_drops_the_road_type_and_its_article(line, short):
    assert short_street(line) == short


@pytest.mark.parametrize(
    "line",
    [
        "Grand-Rue 12",  # le type fait partie du nom
        "Chêne-Bourg 3",  # « Ch » collé au nom : pas une abréviation
        "Plateau de Champel 2",  # « Pl » collé au nom
        "Rue 12",  # il ne resterait qu'un numéro
        "Route",
        "",
    ],
)
def test_a_line_without_a_road_type_stays_whole(line):
    assert short_street(line) == line


@pytest.mark.parametrize(
    ("street", "long"),
    [
        ("Rue de l'Exemple 100", False),  # 20 caractères : tient dans une barre de 9,75 rem
        ("Rue de l'Exemple 1000", True),  # 21 : elle s'abrège plus tôt, son numéro se lit
    ],
)
def test_a_street_of_more_than_twenty_letters_shortens_early(street, long):
    bar = Bar(entry=None, start=1, span=2, before=False, after=False, place=street)
    assert bar.is_long_place is long
