"""Heures supplémentaires notées (lot F6, spec 015, US4, FR-025, FR-026, data-model.md).

Pour soi seul dans « Mes heures », pour toute personne suivie au bureau ; aujourd'hui ou un jour
passé, jamais avant l'entrée ni dans une semaine validée ; un chantier seulement si une de ses
étapes compte la personne ce jour-là (D-271) ; retrait par l'auteur ou le bureau ; au journal,
sans notification. Le jour de la semaine du critère compte ces heures en plus.
"""

import html
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.notifications.models import Notification
from apps.timesheets import days, guard, overtime, weeks
from apps.timesheets.models import Overtime
from apps.worksites import services as worksites
from tests.worksites import make

from .conftest import AFTER_WEEK, WEEK, at, entered

pytestmark = pytest.mark.django_db

TUESDAY = WEEK + timedelta(days=1)
CHRISTMAS = WEEK + timedelta(days=4)


def _page(response) -> str:
    assert response.status_code == 200, response.status_code
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def _after(client, response) -> str:
    assert response.status_code == 302, response.status_code
    return _page(client.get(response.url))


def _add(person, actor, day=TUESDAY, minutes=90, **extra):
    return overtime.add(person, actor=actor, day=day, minutes=minutes, **extra)


def _journal(action):
    return list(
        AuditEntry.objects.filter(object_type="overtime", action=action)
        .order_by("pk")
        .values_list("field", "old_value", "new_value")
    )


@pytest.fixture
def site(bureau, worker):
    """Chantier dont l'étape du lundi au vendredi de la semaine compte Tom (Noël compris)."""
    site = make.worksite(bureau, name="Villa des Heures")
    make.step(site, bureau, start=WEEK, end=CHRISTMAS, team=[worker])
    return site


# Pour soi -----------------------------------------------------------------------------------


def test_a_person_notes_overtime_for_herself_only(clock, login_client, worker, worker_b):
    client = login_client(worker)
    page = _page(client.get(reverse("timesheets:my_overtime_add")))
    assert "Noter des heures supplémentaires" in page
    response = client.post(
        reverse("timesheets:my_overtime_add"),
        {
            "day": TUESDAY.isoformat(),
            "duration_h": "1",
            "duration_min": "30",
            "note": "Essai",
            "worker": worker_b.pk,
        },
    )
    assert response.url == f"{reverse('timesheets:mine')}?semaine={WEEK:%Y-%m-%d}"
    entry = Overtime.objects.get()
    assert (entry.worker, entry.entered_by, entry.minutes, entry.note) == (
        worker,
        worker,
        90,
        "Essai",
    )
    page = _page(client.get(response.url))
    assert "Heures supplémentaires notées : 1 h 30 le 22.12.2026." in page
    assert "Mardi 22.12.2026, 1 h 30 : Essai" in page
    assert "notées par Tom Terrain" in page


@pytest.mark.parametrize(
    ("hours", "minutes"),
    [("0", ""), ("0", "00"), ("1", "07"), ("12", "05"), ("13", ""), ("-1", ""), ("abc", "")]
    + [("", ""), ("1", "60"), ("1,5", "30")],
)
def test_a_wrong_duration_is_refused(clock, login_client, worker, hours, minutes):
    client = login_client(worker)
    typed = {"day": TUESDAY.isoformat(), "duration_h": hours, "duration_min": minutes}
    response = client.post(reverse("timesheets:my_overtime_add"), typed)
    assert response.status_code == 200
    assert not Overtime.objects.exists()


def test_twenty_minutes_can_be_written(clock, login_client, worker):
    """R-96 : au clavier à chiffres de l'iPhone, « 20 min » ne pouvait pas s'écrire."""
    typed = {"day": TUESDAY.isoformat(), "duration_h": "", "duration_min": "20"}
    login_client(worker).post(reverse("timesheets:my_overtime_add"), typed)
    assert Overtime.objects.get().minutes == 20


def test_today_or_a_past_day_never_before_the_entry(clock, worker):
    clock(at(TUESDAY, 18))
    assert _add(worker, worker, day=TUESDAY).day == TUESDAY
    with pytest.raises(ValidationError, match="aujourd'hui ou un jour passé"):
        _add(worker, worker, day=TUESDAY + timedelta(days=1))
    entered(worker, TUESDAY)
    with pytest.raises(ValidationError, match="avant l'entrée en fonction"):
        _add(worker, worker, day=WEEK)


def test_never_in_a_validated_week(clock, direction, worker):
    kept = _add(worker, worker, day=WEEK)
    weeks.validate([worker.pk], WEEK, actor=direction)
    with pytest.raises(ValidationError) as caught:
        _add(worker, worker)
    assert caught.value.messages == [guard.locked_message(worker, WEEK, actor=worker)]
    with pytest.raises(ValidationError, match="validée"):
        overtime.remove(kept.pk, actor=worker, mine=True)
    assert Overtime.objects.get(pk=kept.pk).removed_at is None
    assert Overtime.objects.count() == 1


def test_an_untracked_person_gets_no_overtime(clock, bureau, worker):
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    with pytest.raises(ValidationError, match="n'intervient pas sur le terrain"):
        _add(worker, bureau)


def test_a_technician_cannot_note_for_someone_else(clock, worker, worker_b):
    with pytest.raises(PermissionDenied):
        _add(worker_b, worker)


# Chantier (D-271) ---------------------------------------------------------------------------


def test_a_worksite_only_when_one_of_its_steps_counts_the_person_that_day(
    clock, bureau, worker, worker_b, site
):
    entry = _add(worker, worker, worksite=site)
    assert entry.worksite == site
    assert _journal("overtime.add") == [
        ("Tom Terrain", "", f"1 h 30 le 22.12.2026, chantier {site.number}")
    ]
    # Pas dans l'équipe, après l'étape, un jour férié : refusé.
    with pytest.raises(ValidationError, match="n'a pas d'étape de Lou Lavabo"):
        _add(worker_b, worker_b, worksite=site)
    with pytest.raises(ValidationError, match="n'a pas d'étape"):
        _add(worker, worker, day=CHRISTMAS + timedelta(days=3), worksite=site)
    with pytest.raises(ValidationError, match="n'a pas d'étape"):
        _add(worker, worker, day=CHRISTMAS, worksite=site)
    # Le même jour sans chantier : permis.
    assert _add(worker, worker, day=CHRISTMAS).worksite is None


def test_a_removed_step_or_a_cancelled_worksite_is_not_offered(clock, bureau, worker, site):
    assert overtime.site_choices(worker, TUESDAY) == [site]
    worksites.cancel(site, actor=bureau)
    assert overtime.site_choices(worker, TUESDAY) == []
    with pytest.raises(ValidationError, match="n'a pas d'étape"):
        _add(worker, worker, worksite=site)
    worksites.restore(site, actor=bureau)
    worksites.remove_step(site.steps.get(), actor=bureau)
    assert overtime.site_choices(worker, TUESDAY) == []


def test_a_worksite_is_not_offered_after_its_step_was_finished(clock, bureau, worker, site):
    """Recette du 22.12.2026 (R37-2, D-672) : l'étape terminée le lundi ne compte plus le mardi."""
    clock(at(WEEK, 16))
    make.finish(site.steps.get(), bureau)
    clock(AFTER_WEEK)
    with pytest.raises(ValidationError, match="n'a pas d'étape"):
        _add(worker, worker, day=TUESDAY, worksite=site)
    assert _add(worker, worker, day=WEEK, worksite=site).worksite == site
    assert overtime.site_choices(worker, WEEK) == [site]
    assert overtime.site_choices(worker, TUESDAY) == []


def test_the_form_offers_the_worksites_of_the_chosen_day(clock, login_client, bureau, worker, site):
    """Constat R43-3 (D-841) : la liste suit la date ; les autres chantiers seraient refusés."""
    client = login_client(worker)
    name = f"{site.number} · Villa des Heures"
    assert name not in _page(client.get(reverse("timesheets:my_overtime_add")))
    assert name not in _page(
        client.get(reverse("timesheets:my_overtime_add"), {"day": CHRISTMAS.isoformat()})
    )
    chosen = {"day": TUESDAY.isoformat(), "worksite": site.pk}
    page = _page(client.get(reverse("timesheets:my_overtime_add"), chosen))
    assert f'<option value="{site.pk}" selected>{name}' in page
    assert f"{site.number} · Villa des Heures" in page
    assert "Un chantier où vous travaillez ce jour-là." in page
    # Au bureau, l'aide parle de la personne, pas de celle qui note.
    url = reverse("timesheets:overtime_add", args=[worker.pk])
    page = _page(login_client(bureau).get(url, {"jour": TUESDAY.isoformat()}))
    assert name in page
    assert "Un chantier où la personne travaille ce jour-là." in page
    assert "vous travaillez" not in page


def test_a_worksite_sent_outside_the_choices_is_refused(
    clock, login_client, bureau, worker, worker_b, site
):
    client = login_client(worker_b)
    response = client.post(
        reverse("timesheets:my_overtime_add"),
        {"day": TUESDAY.isoformat(), "duration": "1 h", "worksite": site.pk},
    )
    assert response.status_code == 200
    assert not Overtime.objects.exists()


# Retrait ------------------------------------------------------------------------------------


def test_the_author_removes_what_he_noted(clock, login_client, worker):
    entry = _add(worker, worker)
    client = login_client(worker)
    page = _page(client.get(reverse("timesheets:mine"), {"semaine": WEEK.isoformat()}))
    url = reverse("timesheets:my_overtime_remove", args=[entry.pk])
    assert f'action="{url}"' in page
    page = _after(client, client.post(url))
    assert "Heures supplémentaires retirées." in page
    entry.refresh_from_db()
    assert (entry.removed_at is not None, entry.removed_by) == (True, worker)
    assert _journal("overtime.remove") == [("Tom Terrain", "1 h 30 le 22.12.2026", "")]
    page = _after(client, client.post(url))
    assert overtime.GONE in page


def test_the_office_removes_any_but_a_technician_never_removes_theirs(
    clock, login_client, bureau, worker, worker_b
):
    by_office = _add(worker, bureau)
    theirs = _add(worker_b, worker_b)
    client = login_client(worker)
    page = _page(client.get(reverse("timesheets:mine"), {"semaine": WEEK.isoformat()}))
    assert "notées par Basile Bureau" in page
    assert reverse("timesheets:my_overtime_remove", args=[by_office.pk]) not in page
    for entry in (by_office, theirs):
        url = reverse("timesheets:my_overtime_remove", args=[entry.pk])
        assert client.post(url).status_code == 404
        assert (
            client.post(reverse("timesheets:overtime_remove", args=[entry.pk])).status_code == 403
        )
    office = login_client(bureau)
    page = _page(office.get(reverse("timesheets:person", args=[worker.pk]), {"semaine": WEEK}))
    url = reverse("timesheets:overtime_remove", args=[by_office.pk])
    assert f'action="{url}"' in page
    response = office.post(url)
    assert response.url == f"{reverse('timesheets:person', args=[worker.pk])}?semaine={WEEK}"
    assert Overtime.objects.get(pk=by_office.pk).removed_by == bureau
    assert Overtime.objects.get(pk=theirs.pk).removed_at is None


def test_a_validated_week_shows_no_remove_button(clock, login_client, direction, worker):
    entry = _add(worker, worker, day=WEEK)
    weeks.validate([worker.pk], WEEK, actor=direction)
    page = _page(login_client(worker).get(reverse("timesheets:mine"), {"semaine": WEEK}))
    assert "Lundi 21.12.2026, 1 h 30" in page
    assert reverse("timesheets:my_overtime_remove", args=[entry.pk]) not in page


# Compte et bureau ---------------------------------------------------------------------------


def test_overtime_counts_in_the_day_and_in_the_extra_hours(clock, worker):
    _add(worker, worker, day=WEEK, minutes=90)
    count = days.read([worker], WEEK, WEEK, now=AFTER_WEEK).day(worker.pk, WEEK)
    assert (count.base, count.overtime, count.total, count.extra) == (480, 90, 570, 90)


def test_the_office_notes_overtime_for_a_person_without_notifying_her(
    clock, login_client, bureau, worker
):
    before = list(Notification.objects.values_list("pk", flat=True))
    office = login_client(bureau)
    url = reverse("timesheets:overtime_add", args=[worker.pk])
    page = _page(office.get(url))
    assert "Heures supplémentaires de Tom Terrain" in page
    response = office.post(url, {"day": TUESDAY.isoformat(), "duration": "2:15"})
    assert response.url == f"{reverse('timesheets:person', args=[worker.pk])}?semaine={WEEK}"
    entry = Overtime.objects.get()
    assert (entry.worker, entry.entered_by, entry.minutes) == (worker, bureau, 135)
    assert list(Notification.objects.values_list("pk", flat=True)) == before
    page = _page(login_client(worker).get(reverse("timesheets:mine"), {"semaine": WEEK}))
    assert "notées par Basile Bureau" in page


def test_the_office_pages_are_refused_to_a_technician(clock, login_client, worker, worker_b):
    client = login_client(worker)
    url = reverse("timesheets:overtime_add", args=[worker_b.pk])
    assert client.get(url).status_code == 403
    assert client.post(url, {"day": TUESDAY.isoformat(), "duration": "1 h"}).status_code == 403
    assert not Overtime.objects.exists()


def test_a_person_never_tracked_is_not_found(clock, login_client, bureau):
    url = reverse("timesheets:overtime_add", args=[bureau.pk])
    assert login_client(bureau).get(url).status_code == 404


def test_removed_hours_stay_readable_and_do_not_count(clock, login_client, bureau, worker):
    """Constat R43-2 (D-841) : retirées par le bureau, elles restent, barrées, avec la date."""
    entry = _add(worker, worker, note="Pompe")
    overtime.remove(entry.pk, actor=bureau)
    page = _page(login_client(worker).get(reverse("timesheets:mine"), {"semaine": "2026-12-21"}))
    assert "<s>Mardi 22.12.2026, 1 h 30 : Pompe</s>" in page
    assert "retirées par Basile Bureau le 29.12.2026" in page
    assert reverse("timesheets:my_overtime_remove", args=[entry.pk]) not in page
    assert days.read([worker], TUESDAY, TUESDAY).day(worker.pk, TUESDAY).extra == 0


def test_noting_starts_from_the_week_on_screen(clock, login_client, bureau, worker):
    """Constat R43-4 (D-841) : le lundi de la semaine regardée ; aujourd'hui dans la sienne."""
    client = login_client(worker)
    url = reverse("timesheets:my_overtime_add")
    page = _page(client.get(reverse("timesheets:mine"), {"semaine": "2026-12-21"}))
    assert f'href="{url}?jour=2026-12-21"' in page
    assert f'href="{url}?jour=2026-12-29"' in _page(client.get(reverse("timesheets:mine")))
    page = _page(client.get(url, {"jour": "2026-12-21"}))
    assert f'href="{reverse("timesheets:mine")}?semaine=2026-12-21">Annuler' in page
    page = _page(
        login_client(bureau).get(
            reverse("timesheets:person", args=[worker.pk]), {"semaine": "2026-12-21"}
        )
    )
    assert f"{reverse('timesheets:overtime_add', args=[worker.pk])}?jour=2026-12-21" in page
