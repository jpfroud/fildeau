"""Sources des tableaux (lot F15, research.md R2) : une fonction par tableau, qui lit ses lignes
par les fonctions publiques des apps, en un nombre fixe de requêtes quel que soit le nombre de
lignes (requêtes épinglées : tests/tables/test_queries.py)."""


def intervention_place(location) -> str:
    """Lieu d'une intervention ou d'un entretien : « immeuble, logement »."""
    return f"{location.building}, {location.place}" if location.place else str(location.building)
