"""Une étape datée d'une année implausible (« 0026 ») est refusée (D-885) : sa durée de deux mille
ans se recalculait jour par jour à chaque ouverture du chantier."""

import pytest
from django.urls import reverse

from apps.core.dates import OUT_OF_RANGE
from apps.worksites.forms import PlannedStepForm, ShiftForm
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("start", "end"), [("0026-03-02", "2026-12-21"), ("9999-12-31", "9999-12-31")]
)
def test_an_implausible_step_is_refused(login_client, bureau, technicien, start, end):
    site = make.worksite(bureau, team=[technicien])
    step = {"label": "Essai", "start_date": start, "end_date": end, "slot": "journee"}
    page = login_client(bureau).post(reverse("worksites:step_add", args=[site.number]), step)
    assert page.status_code == 200 and OUT_OF_RANGE in page.content.decode()
    assert not site.steps.exists()
    assert PlannedStepForm(step).errors["start_date"] == [OUT_OF_RANGE]


def test_the_rest_cannot_shift_to_an_implausible_date(bureau):
    site = make.worksite(bureau)
    step = make.step(site, bureau)
    form = ShiftForm({"etape": step.pk, "debut": "0026-01-05"}, steps=[(1, step)])
    assert form.errors["debut"] == [OUT_OF_RANGE]
