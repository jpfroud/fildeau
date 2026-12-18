"""Objet et titre d'une intervention (F1, D-190, FR-001 à FR-003, R6).

Une seule règle de titre (``text.headline``) : l'objet, sinon la première phrase de la
description coupée à 80 caractères ; le tableau de bord coupe le titre plus court.
"""

import pytest

from apps.interventions import planning
from apps.interventions.models import Intervention, Priority
from apps.interventions.text import TITLE_CHARS, headline, squeeze
from tests import factories

pytestmark = pytest.mark.django_db

LONG = (
    "Remplacement du chauffe-eau électrique de 100 litres dans la buanderie, au sous-sol. "
    "Clés chez le concierge."
)


def test_headline_cuts_the_first_sentence_at_80_characters_on_a_whole_word():
    title = headline(LONG)
    assert title == "Remplacement du chauffe-eau électrique de 100 litres dans la buanderie, au…"
    assert len(title) <= TITLE_CHARS + 1
    assert headline("Fuite d'eau. Le locataire a coupé l'eau.") == "Fuite d'eau"


def test_squeeze_reduces_spaces_and_empties_blank_values():
    assert squeeze("  Fuite   sous\névier ") == "Fuite sous évier"
    assert squeeze("   ") == ""
    assert squeeze(None) == ""


def test_title_is_the_subject_when_given(bureau):
    item = factories.intervention(bureau, description=LONG)
    Intervention.objects.filter(pk=item.pk).update(subject="Chauffe-eau à remplacer")
    item.refresh_from_db()
    assert item.title == "Chauffe-eau à remplacer"


def test_title_without_subject_is_the_start_of_the_description(bureau):
    item = factories.intervention(bureau, description=LONG)
    item.refresh_from_db()
    assert item.subject == ""
    assert item.title == headline(LONG)


def test_dashboard_label_is_the_title_cut_short(bureau):
    item = factories.intervention(bureau, description=LONG, priority=Priority.URGENT)
    Intervention.objects.filter(pk=item.pk).update(subject="Chauffe-eau à remplacer d'urgence")
    lines = planning.urgent_open(Intervention.objects.all())
    assert lines[0].label == "Chauffe-eau à remplacer…"
