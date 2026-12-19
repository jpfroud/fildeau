"""Retards des chantiers signalés à la Direction (lot F5, D-223, D-274, FR-031 à FR-033) :
jours ouvrés dès 7 h, Direction active seulement, un message par chantier, sans nom, adresse
ni prix ; aucune lecture avant 7 h, une seule sans étape à signaler."""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.interventions import closures
from apps.notifications import push, services
from apps.notifications.models import Kind, Notification
from apps.notifications.worksites import facts, notify_late_steps
from apps.worksites.late import LateStep
from apps.worksites.models import Step
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
# Lundi 14.12.2026, heure suisse (UTC+1 en hiver).
AT_SEVEN = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
BEFORE_SEVEN = datetime(2026, 12, 14, 5, 59, tzinfo=UTC)
SATURDAY_NOON = datetime(2026, 12, 19, 11, 0, tzinfo=UTC)


@pytest.fixture
def late_site(bureau):
    site = make.worksite(bureau, name="Villa des Essais")
    make.step(
        site,
        bureau,
        label="Dépose",
        start=MONDAY - timedelta(days=5),
        end=MONDAY - timedelta(days=3),
    )
    make.step(
        site,
        bureau,
        label="Colonnes",
        start=MONDAY - timedelta(days=3),
        end=MONDAY - timedelta(days=1),
    )
    make.step(site, bureau, label="Finitions", start=MONDAY + timedelta(days=1))
    return site


def _notes():
    return list(Notification.objects.filter(kind=Kind.WORKSITE_LATE).order_by("recipient_id"))


def test_direction_gets_one_message_per_worksite(late_site, bureau, direction, make_user):
    second = make_user("dir.deux", role="direction", first_name="Dora", last_name="Deux")
    retired = make_user("dir.ancien", role="direction", is_active=False)
    other = make.worksite(bureau, name="Immeuble Essai")
    make.step(other, bureau, start=MONDAY - timedelta(days=2))
    assert notify_late_steps(AT_SEVEN) == 3
    notes = _notes()
    assert {note.recipient for note in notes} == {direction, second}
    assert retired not in {note.recipient for note in notes} and bureau not in {
        n.recipient for n in notes
    }
    texts = sorted({note.text for note in notes})
    assert texts == sorted(
        [
            f"Chantier n° {late_site.number} : étapes 1 et 2 en retard "
            "(fin prévue le 11.12.2026 et le 13.12.2026)",
            f"Chantier n° {other.number} : étape 1 en retard (fin prévue le 12.12.2026)",
        ]
    )
    for note in notes:
        for secret in ("Villa", "Essai", make.STREET, make.CITY, make.CLIENT, make.QUOTE_REFERENCE):
            assert secret not in note.text
    assert notify_late_steps(AT_SEVEN + timedelta(hours=1)) == 0  # une seule fois


def test_nothing_before_seven_and_no_query(late_site, direction, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert notify_late_steps(BEFORE_SEVEN) == 0
    assert _notes() == []


def test_one_query_when_nothing_is_late(bureau, direction, django_assert_num_queries):
    make.step(make.worksite(bureau), bureau, start=MONDAY + timedelta(days=2))
    with django_assert_num_queries(1):
        assert notify_late_steps(AT_SEVEN) == 0


def test_never_on_a_weekend_or_a_closed_day(late_site, direction):
    assert notify_late_steps(SATURDAY_NOON) == 0
    with closures.use(lambda start, end: closures.ClosedDays({MONDAY: "Fermeture"})):
        assert notify_late_steps(AT_SEVEN) == 0
    assert Step.objects.filter(late_notice_end__isnull=False).count() == 0
    assert notify_late_steps(AT_SEVEN) == 2


def test_company_hours_decide_the_working_days(late_site, direction):
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday in (0, 5, 6)  # fermé le lundi
        else WorkingDay(weekday=weekday, morning_start=time(8), morning_end=time(12))
        for weekday in range(7)
    )
    assert notify_late_steps(AT_SEVEN) == 0
    assert notify_late_steps(AT_SEVEN + timedelta(days=1)) == 2


def test_without_an_active_direction_nothing_is_taken(late_site, direction):
    direction.is_active = False
    direction.save()
    assert notify_late_steps(AT_SEVEN) == 0
    assert Step.objects.filter(late_notice_end__isnull=False).count() == 0
    direction.is_active = True
    direction.save()
    assert notify_late_steps(AT_SEVEN + timedelta(minutes=1)) == 2  # au contrôle suivant


def test_the_bell_links_the_worksite_and_the_device_says_little(late_site, direction, login_client):
    notify_late_steps(AT_SEVEN)
    [note] = _notes()
    [row] = services.rows(direction, [note])
    assert row.url == reverse("worksites:detail", args=[late_site.number])
    assert row.title == "Villa des Essais"  # lu à l'affichage, selon les droits du moment
    assert (
        push.push_text(note.kind, late_site.number) == f"Chantier en retard n° {late_site.number}"
    )
    client = login_client(direction)
    page = client.get(reverse("notifications:list")).content.decode()
    assert "Villa des Essais" in page and note.text in page
    opened = client.get(reverse("notifications:open", args=[note.pk]))
    assert opened.status_code == 302
    assert opened.url == reverse("worksites:detail", args=[late_site.number])
    assert not note.info.urgent


def test_facts_wording():
    one = LateStep(2, date(2027, 11, 18))
    assert facts([one]) == "étape 2 en retard (fin prévue le 18.11.2027)"
    three = [LateStep(1, date(2027, 11, 16)), LateStep(2, date(2027, 11, 16)), one]
    assert facts(three) == (
        "étapes 1, 2 et 2 en retard (fin prévue le 16.11.2027 et le 18.11.2027)"
    )
