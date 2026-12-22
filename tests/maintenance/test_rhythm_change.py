"""Le rythme change, la prochaine échéance suit (recette, constat R08-2, D-776).

Un entretien tous les 12 mois, dont la demande du 10.01.2027 est déjà créée, passe à tous les
3 mois. « Prochaine échéance » restait au 10.01.2028 : les visites d'avril, de juillet et d'octobre
ne venaient jamais, sans un mot. Elle se compte maintenant depuis la dernière échéance servie,
tant que personne n'en a écrit une autre.
"""

import datetime
import re

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.maintenance import generate, schedule, services
from apps.maintenance.models import Occurrence, Unit
from tests import factories, pages

pytestmark = pytest.mark.django_db

D = datetime.date
NOW = D(2026, 12, 22)


@pytest.fixture(autouse=True)
def now(monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: NOW)


@pytest.fixture
def yearly(bureau):
    """Tous les 12 mois depuis le 10.01.2027 ; la demande de cette échéance est déjà créée."""
    rule = factories.maintenance_rule(
        bureau, every=12, first_due=D(2027, 1, 10), counts_from=D(2026, 12, 1)
    )
    assert len(generate.run(NOW).created) == 1
    rule.refresh_from_db()
    assert services.next_due(rule) == D(2028, 1, 10)
    return rule


def _data(rule, **changes) -> dict:
    data = {
        "location": rule.location.pk,
        "requester_id": rule.requester.pk,
        "subject": rule.subject,
        "description": rule.description,
        "every": "12",
        "unit": "month",
        "next_due": "2028-01-10",
        "proposed_due": "2028-01-10",
        "ends_on": "",
        "lead_days": "30",
        "version": str(rule.version),
    }
    data.update(changes)
    return {name: value for name, value in data.items() if value is not None}


def _edit(office, rule, **changes):
    return office.post(reverse("maintenance:edit", args=[rule.pk]), _data(rule, **changes))


def _preview(office, rule, **changes) -> str:
    sent = {
        "entretien": str(rule.pk),
        "every": "12",
        "unit": "month",
        "next_due": "2028-01-10",
        "proposed_due": "2028-01-10",
        "ends_on": "",
        "lead_days": "30",
        **changes,
    }
    return pages.as_read(office.get(reverse("maintenance:preview"), sent).content.decode())


def _dues(rule) -> list[datetime.date]:
    return sorted(Occurrence.objects.filter(rule=rule).values_list("due_date", flat=True))


# Enregistrer ---------------------------------------------------------------------------------


def test_a_shorter_rhythm_loses_no_visit(login_client, bureau, yearly):
    """Le cas de la recette : personne n'a touché « Prochaine échéance »."""
    response = _edit(login_client(bureau), yearly, every="3")
    assert response.status_code == 302
    yearly.refresh_from_db()
    assert services.next_due(yearly) == D(2027, 4, 10)
    [said] = [str(message) for message in get_messages(response.wsgi_request)]
    assert said == (
        "Entretien modifié. Prochaine échéance le 10.04.2027, 3 mois après celle du 10.01.2027."
    )
    for day in (D(2027, 3, 11), D(2027, 6, 10), D(2027, 9, 10)):
        generate.run(day)
    assert _dues(yearly) == [D(2027, 1, 10), D(2027, 4, 10), D(2027, 7, 10), D(2027, 10, 10)]


def test_a_page_opened_before_the_update_follows_too(login_client, bureau, yearly):
    """Sans le champ caché (D-071) : la date envoyée est encore celle de l'entretien."""
    _edit(login_client(bureau), yearly, every="3", proposed_due=None)
    yearly.refresh_from_db()
    assert services.next_due(yearly) == D(2027, 4, 10)


def test_a_date_changed_by_hand_stands(login_client, bureau, yearly):
    _edit(login_client(bureau), yearly, every="3", next_due="2027-05-20")
    yearly.refresh_from_db()
    assert services.next_due(yearly) == D(2027, 5, 20)


def test_the_old_date_put_back_by_hand_stands(login_client, bureau, yearly):
    """L'écran avait écrit le 10.04.2027 ; le bureau remet le 10.01.2028 : c'est son choix."""
    _edit(login_client(bureau), yearly, every="3", proposed_due="2027-04-10")
    yearly.refresh_from_db()
    assert (yearly.every, services.next_due(yearly)) == (3, D(2028, 1, 10))


def test_saving_before_the_screen_caught_up_counts_the_last_rhythm(login_client, bureau, yearly):
    """« 3 » puis « 6 », enregistré avant la réponse de l'aperçu : 6 mois après le 10.01.2027."""
    _edit(login_client(bureau), yearly, every="6", next_due="2027-04-10", proposed_due="2027-04-10")
    yearly.refresh_from_db()
    assert services.next_due(yearly) == D(2027, 7, 10)


def test_the_old_rhythm_typed_again_changes_nothing(login_client, bureau, yearly):
    before = (yearly.first_due, yearly.counts_from, yearly.version)
    _edit(login_client(bureau), yearly, next_due="2027-04-10", proposed_due="2027-04-10")
    yearly.refresh_from_db()
    assert (yearly.first_due, yearly.counts_from, yearly.version) == before


def test_without_a_served_visit_the_first_one_stays(login_client, bureau):
    rule = factories.maintenance_rule(
        bureau, every=12, first_due=D(2027, 3, 10), counts_from=D(2026, 12, 1)
    )
    _edit(login_client(bureau), rule, every="3", next_due="2027-03-10", proposed_due="2027-03-10")
    rule.refresh_from_db()
    assert (rule.every, services.next_due(rule)) == (3, D(2027, 3, 10))


def test_a_refused_page_shows_the_recounted_date(login_client, bureau, yearly):
    """Un autre champ à corriger : la date, son champ caché et l'aperçu disent la même chose."""
    page = pages.as_read(
        _edit(login_client(bureau), yearly, every="3", subject="").content.decode()
    )
    assert "n'est pas enregistré" in page
    assert re.search(r'name="next_due" value="2027-04-10"', page)
    assert re.search(r'name="proposed_due" id="id_proposed_due" value="2027-04-10"', page)
    assert "<strong>10.04.2027</strong>, 3 mois après celle du 10.01.2027 · demande prévue" in page


# Pendant la frappe ---------------------------------------------------------------------------


def test_the_field_and_the_preview_follow_while_typing(login_client, bureau, yearly):
    office = login_client(bureau)
    page = _preview(office, yearly, every="3")
    assert "<strong>10.04.2027</strong>, 3 mois après celle du 10.01.2027 · demande prévue" in page
    # Le champ et son champ caché sont remplacés hors bande.
    field = re.search(r'<input type="date"[^>]*>', page).group(0)
    assert 'value="2027-04-10"' in field and 'id="id_next_due"' in field
    assert 'hx-swap-oob="true"' in field
    hidden = re.search(r'<input type="hidden"[^>]*>', page).group(0)
    assert 'value="2027-04-10"' in hidden and 'hx-swap-oob="true"' in hidden
    # « 6 » tapé ensuite : la date écrite par Fildeau suit encore.
    again = _preview(office, yearly, every="6", next_due="2027-04-10", proposed_due="2027-04-10")
    assert "<strong>10.07.2027</strong>, 6 mois après celle du 10.01.2027" in again
    # Le rythme d'origine : la date d'origine.
    back = _preview(office, yearly, next_due="2027-04-10", proposed_due="2027-04-10")
    assert 'value="2028-01-10"' in back and "après celle du" not in back


def test_a_date_typed_by_hand_is_never_replaced(login_client, bureau, yearly):
    page = _preview(login_client(bureau), yearly, every="3", next_due="2027-05-20")
    assert "<strong>20.05.2027</strong> · demande prévue" in page
    assert "hx-swap-oob" not in page and "après celle du" not in page


def test_nothing_moves_when_the_rhythm_stays(login_client, bureau, yearly):
    page = _preview(login_client(bureau), yearly, lead_days="10")
    assert "<strong>10.01.2028</strong> · demande prévue le 31.12.2027" in page
    assert "hx-swap-oob" not in page


def test_a_served_date_typed_again_is_not_promised(login_client, bureau, yearly):
    """Le 10.01.2027 a déjà sa demande : l'aperçu ne l'annonce pas une deuxième fois."""
    page = _preview(login_client(bureau), yearly, every="3", next_due="2027-01-10")
    assert "<strong>10.01.2027</strong>" not in page and "<strong>10.04.2027</strong>" in page


def test_the_edit_page_sends_the_date_written_by_fildeau(login_client, bureau, yearly):
    page = login_client(bureau).get(reverse("maintenance:edit", args=[yearly.pk])).content.decode()
    assert 'name="proposed_due" id="id_proposed_due" value="2028-01-10"' in page
    assert "#id_lead_days, #id_proposed_due" in page


# Le calcul -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("every", "unit", "last", "today", "expected", "note"),
    [
        (3, Unit.MONTH, D(2027, 1, 10), NOW, D(2027, 4, 10), "3 mois après celle du 10.01.2027"),
        (1, Unit.YEAR, D(2027, 1, 10), NOW, D(2028, 1, 10), "1 an après celle du 10.01.2027"),
        (2, Unit.WEEK, D(2027, 1, 10), NOW, D(2027, 1, 24), "2 semaines après celle du 10.01.2027"),
        (10, Unit.DAY, D(2027, 1, 10), NOW, D(2027, 1, 20), "10 jours après celle du 10.01.2027"),
        # La dernière visite est ancienne : jamais avant aujourd'hui, toujours sur la série.
        (
            3,
            Unit.MONTH,
            D(2026, 1, 10),
            NOW,
            D(2027, 1, 10),
            "comptée tous les 3 mois depuis celle du 10.01.2026",
        ),
        # Le jour même compte encore.
        (3, Unit.MONTH, D(2026, 9, 22), NOW, NOW, "3 mois après celle du 22.09.2026"),
    ],
)
def test_the_next_due_after_the_last_served(every, unit, last, today, expected, note):
    rhythm = schedule.Rhythm(every=12, unit=Unit.MONTH, first_due=last)
    found = schedule.restart(rhythm, every, unit, last, today)
    assert (found.due, found.note) == (expected, note)


def test_the_31st_stays_the_31st():
    """Servie le 28.02 (une série du 31) : trois mois plus tard, c'est le 31.05."""
    rhythm = schedule.Rhythm(every=6, unit=Unit.MONTH, first_due=D(2026, 8, 31))
    assert schedule.restart(rhythm, 3, Unit.MONTH, D(2027, 2, 28), NOW).due == D(2027, 5, 31)
    # Le 28.05 est passé, le 31.05 ne l'est pas encore.
    late = schedule.restart(rhythm, 3, Unit.MONTH, D(2027, 2, 28), D(2027, 5, 30))
    assert late.due == D(2027, 5, 31)
    # Une série du 10 qui a servi un 28.02 ne prend pas un autre jour.
    other = schedule.Rhythm(every=6, unit=Unit.MONTH, first_due=D(2026, 8, 10))
    assert schedule.restart(other, 3, Unit.MONTH, D(2027, 2, 28), NOW).due == D(2027, 5, 28)


def test_the_end_of_the_calendar_gives_nothing():
    rhythm = schedule.Rhythm(every=1, unit=Unit.YEAR, first_due=D(9990, 1, 1))
    assert schedule.restart(rhythm, 999, Unit.YEAR, D(9990, 1, 1), NOW) is None
