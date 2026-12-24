"""Recette R41-3 (D-651) : « Valider la semaine » et « Valider pour tous » portent les totaux lus ;
s'ils ont changé depuis l'affichage, la semaine n'est pas validée, le message dit l'ancien et le
nouveau total, et la page montre les nouvelles heures. Données fictives."""

import html
import re
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.timesheets.models import WeekValidation
from tests import factories
from tests.timesheets.conftest import WEEK, hours_entry

pytestmark = pytest.mark.django_db
MONDAY = f"{WEEK:%Y-%m-%d}"


def _page(response) -> str:
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def _shown(page: str, name: str) -> str:
    found = re.search(rf'name="{name}" value="(\d+)"', page)
    assert found, f"{name} absent de la page"
    return found.group(1)


def _more_hours(direction, person):
    """L'ouvrier note deux heures de plus le mardi, pendant que la Direction lit."""
    job = factories.intervention(direction)
    hours_entry(job, person, WEEK + timedelta(days=1), minutes=120, outside=True)


def test_one_week_changed_since_display_waits(clock, login_client, direction, worker):
    client = login_client(direction)
    url = reverse("timesheets:person", args=[worker.pk])
    total = _shown(_page(client.get(url, {"semaine": MONDAY})), "total")
    _more_hours(direction, worker)
    validate = reverse("timesheets:validate", args=[worker.pk])
    page = _page(client.post(validate, {"semaine": MONDAY, "total": total}, follow=True))
    assert "Les heures ont changé depuis l'affichage" in page and "Relisez-les." in page
    assert not WeekValidation.objects.exists()
    fresh = _shown(page, "total")  # la page montre les nouvelles heures
    assert fresh != total
    client.post(validate, {"semaine": MONDAY, "total": fresh})
    assert WeekValidation.objects.filter(worker=worker).count() == 1


def test_for_all_only_the_changed_week_waits(clock, login_client, direction, worker, worker_b):
    client = login_client(direction)
    confirm = _page(client.get(reverse("timesheets:validate_all"), {"semaine": MONDAY}))
    totals = {
        f"total-{person.pk}": _shown(confirm, f"total-{person.pk}") for person in (worker, worker_b)
    }
    _more_hours(direction, worker_b)
    response = client.post(
        reverse("timesheets:validate_all"), {"semaine": MONDAY, **totals}, follow=True
    )
    page = _page(response)
    assert f"{worker_b.display_name} : Les heures ont changé depuis l'affichage" in page
    assert list(WeekValidation.objects.values_list("worker_id", flat=True)) == [worker.pk]


def test_a_page_opened_before_the_update_still_validates(clock, login_client, direction, worker):
    """D-071 : sans total envoyé, la validation passe comme avant."""
    client = login_client(direction)
    client.post(reverse("timesheets:validate", args=[worker.pk]), {"semaine": MONDAY})
    assert WeekValidation.objects.filter(worker=worker).count() == 1


@pytest.mark.parametrize("sent", ["²", "1e3", "-60", "1234567", " 60"])
def test_a_strange_total_is_ignored_never_an_error(clock, login_client, direction, worker, sent):
    """Un total illisible compte comme absent : la validation passe, jamais une erreur 500."""
    client = login_client(direction)
    validate = reverse("timesheets:validate", args=[worker.pk])
    response = client.post(validate, {"semaine": MONDAY, "total": sent})
    assert response.status_code == 302
    assert WeekValidation.objects.filter(worker=worker).count() == 1


def test_a_week_the_confirmation_did_not_show_waits(
    clock, login_client, direction, worker, worker_b
):
    """Constat R41-3 (D-848) : la confirmation ne montrait qu'une personne ; l'autre, devenue « À
    valider » depuis, attend d'être lue."""
    client = login_client(direction)
    url = reverse("timesheets:validate_all")
    confirm = _page(client.get(url, {"semaine": MONDAY}))
    total = _shown(confirm, f"total-{worker.pk}")
    client.post(url, {"semaine": MONDAY, f"total-{worker.pk}": total})
    assert list(WeekValidation.objects.values_list("worker_id", flat=True)) == [worker.pk]
