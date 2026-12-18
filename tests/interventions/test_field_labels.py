"""Libellés des écrans du téléphone (partie C2 du look, D-146 et D-148) : titre tiré de la
description quand l'objet est vide (règle commune ``text.headline``, D-190), nature « Dépannage »
et pastille « À réaliser » ; jamais un statut de facturation."""

import pytest

from apps.interventions import planning
from apps.interventions.models import Intervention, Status
from apps.interventions.text import headline

# Longueur des cas écrits pour C2 ; la même règle vaut à toute longueur (titre : 80 signes).
SHORT = 60


@pytest.mark.parametrize(
    ("description", "subject"),
    [
        ("Recherche de fuite. Fuite d'eau sous l'évier de la cuisine.", "Recherche de fuite"),
        (
            "Appeler M. Dupont avant de passer. Code de la porte au dos.",
            "Appeler M. Dupont avant de passer",
        ),
        ("Logement App. 21 : fuite au plafond", "Logement App. 21 : fuite au plafond"),
        ("Joint à changer, 2e étage. Éviter le matin.", "Joint à changer, 2e étage"),
        ("Chasse d'eau bloquée ! Elle coule sans arrêt.", "Chasse d'eau bloquée"),
        ("Fuite. suite en minuscule", "Fuite. suite en minuscule"),
        ("Fuite!Urgent", "Fuite!Urgent"),
        ("Robinet qui goutte.", "Robinet qui goutte"),
        ("\n\n  Première ligne  \nDeuxième ligne", "Première ligne"),
        ("", ""),
        ("   \n  ", ""),
        (
            "Remplacement complet de la colonne d'eau chaude et de toutes les dérivations",
            "Remplacement complet de la colonne d'eau chaude et de toutes…",
        ),
        ("X" * 70, "X" * 60 + "…"),
    ],
)
def test_short_subject(description, subject):
    assert headline(description, SHORT) == subject


def test_subject_never_exceeds_sixty_signs_and_an_ellipsis():
    subject = headline("mot " * 40, SHORT)
    assert len(subject) <= 61
    assert subject.endswith("mot…")


@pytest.mark.parametrize(
    ("status", "label"),
    [
        (Status.PLANIFIEE, "À réaliser"),
        (Status.EN_COURS, "En cours"),
        (Status.A_POURSUIVRE, "À poursuivre"),
        (Status.TERMINEE, "Terminée"),
        # Jamais un statut de facturation au terrain (FR-004, D-031).
        (Status.FACTUREE, "Terminée"),
        (Status.NON_FACTURABLE, "Terminée"),
    ],
)
def test_field_label(status, label):
    assert Intervention(status=status).field_label == label


def test_every_intervention_is_a_repair_until_the_building_sites():
    assert Intervention().kind_label == "Dépannage"
    assert planning.KIND_LABEL == "Dépannage"
