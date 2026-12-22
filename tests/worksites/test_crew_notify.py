"""Porte des messages d'équipe des chantiers (spec 024, US5, FR-015 à FR-017, D-496, D-499 ;
contracts/crew-notify.md ; research.md R9 et R10 ; revue technique RV2 et RV3).

Un auditeur d'essai remplace ceux de l'application : ces essais lisent ce que la porte donne,
les textes des notifications se lisent dans tests/notifications/test_crews.py.
"""

import inspect
import logging
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.db import transaction
from django.utils import timezone

from apps.worksites import notify, services
from tests.subcontractors.test_signals import SENDS_TEAM_CHANGED
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def heard(monkeypatch):
    """Chaque envoi reçu par un auditeur d'essai : (changements, auteur)."""
    calls = []
    monkeypatch.setattr(notify, "_listeners", [])
    notify.register(lambda changes, actor: calls.append((changes, actor)))
    return calls


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    """La validation : les appels confiés à ``on_commit`` pendant le bloc sont lancés."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name="Villa des Messages")


def _step(site, actor, team, *, label="Gros œuvre", start=MONDAY, end=None, **moment):
    return services.add_step(
        site,
        actor=actor,
        label=label,
        start_date=start,
        end_date=end or start,
        team=team,
        **moment,
    )


def _later(days: int) -> date:
    return MONDAY + timedelta(days=days)


def _summary(changes) -> list[tuple]:
    return [(change.person_id, change.kind, change.facts) for change in changes]


def test_a_service_alone_opens_its_own_record(heard, commit, site, bureau, technicien):
    with commit():
        _step(site, bureau, [technicien])
    ((changes, actor),) = heard
    assert actor == bureau
    assert _summary(changes) == [
        (technicien.pk, "crew_added", "étape 1 « Gros œuvre », le 14.12.2026")
    ]
    assert changes[0].worksite.pk == site.pk


def test_a_record_gathers_the_services_inside_it_into_one_send(
    heard, commit, site, bureau, technicien
):
    with commit(), notify.record(bureau):
        _step(site, bureau, [technicien], label="Dépose")
        _step(site, bureau, [technicien], start=_later(1), end=_later(4))
    ((changes, _),) = heard
    assert _summary(changes) == [
        (
            technicien.pk,
            "crew_added",
            "étape 1 « Dépose », le 14.12.2026 ; étape 2 « Gros œuvre », du 15.12 au 18.12.2026",
        )
    ]


def test_a_record_left_on_an_error_sends_nothing(heard, commit, site, bureau, technicien):
    with commit(), pytest.raises(RuntimeError), notify.record(bureau):
        _step(site, bureau, [technicien])
        raise RuntimeError
    assert heard == []


def test_a_step_undone_by_a_savepoint_is_not_told(
    heard, commit, site, bureau, technicien, technicien_b
):
    """RV2 : le relevé fait dans un point de sauvegarde défait part avec lui."""
    with commit(), notify.record(bureau):
        try:
            with transaction.atomic():
                _step(site, bureau, [technicien], label="Défaite")
                raise RuntimeError
        except RuntimeError:
            pass
        _step(site, bureau, [technicien_b], label="Gardée")
    ((changes, _),) = heard
    assert [(change.person_id, change.kind) for change in changes] == [
        (technicien_b.pk, "crew_added")
    ]


def test_a_person_moved_to_another_step_gets_one_message_of_the_strongest_kind(
    heard, commit, site, bureau, technicien, technicien_b
):
    """Test indépendant de l'US5 : retrait d'une étape et ajout à une autre en un seul
    enregistrement, un seul message « Retrait » qui dit les deux ; rien pour qui reste."""
    first = _step(site, bureau, [technicien], label="Dépose")
    second = _step(site, bureau, [technicien_b], start=_later(1), end=_later(4))
    with commit(), notify.record(bureau):
        services.update_step(first, actor=bureau, team=[technicien_b])
        services.update_step(second, actor=bureau, team=[technicien_b, technicien])
    ((changes, _),) = heard
    by_person = {change.person_id: change for change in changes}
    assert by_person[technicien.pk].kind == "crew_removed"
    assert by_person[technicien.pk].facts == (
        "retrait : étape 1 « Dépose » ; ajout : étape 2 « Gros œuvre », du 15.12 au 18.12.2026"
    )
    assert by_person[technicien.pk].short == "retrait : 1 étape ; ajout : 1 étape"
    assert by_person[technicien_b.pk].kind == "crew_added"  # ajoutée à la Dépose


def test_a_new_moment_moves_the_step_and_a_new_label_says_nothing(
    heard, commit, site, bureau, technicien
):
    step = _step(site, bureau, [technicien], start=_later(1), end=_later(5))
    with commit():
        services.update_step(
            step, actor=bureau, slot="heure", start_time=time(10), end_time=time(15, 30)
        )
    with commit():
        services.update_step(step, actor=bureau, label="Gros œuvre et chape")
    ((changes, _),) = heard
    assert _summary(changes) == [
        (
            technicien.pk,
            "crew_moved",
            "étape 1 « Gros œuvre », du 15.12 au 19.12.2026, de 10:00 à 15:30",
        )
    ]


def test_a_removed_step_tells_its_team(heard, commit, site, bureau, technicien):
    step = _step(site, bureau, [technicien], label="Dépose", start=_later(1))
    with commit():
        services.remove_step(step, actor=bureau)
    ((changes, _),) = heard
    assert _summary(changes) == [(technicien.pk, "crew_removed", "étape 1 « Dépose »")]


def test_nothing_for_a_done_step_a_past_step_or_the_author(
    heard, commit, site, bureau, technicien, technicien_b
):
    """FR-017 : étape terminée au moment du geste ; fin avant aujourd'hui avant et après ;
    l'auteur du geste."""
    done = _step(site, bureau, [technicien], label="Dépose")
    services.finish_step(done, actor=bureau, without_photo=True)
    past = _step(site, bureau, [technicien], label="Reprise", start=_later(-7), end=_later(-3))
    with commit(), notify.record(bureau):
        services.update_step(done, actor=bureau, team=[technicien, technicien_b])
        services.update_step(past, actor=bureau, team=[technicien_b], end_date=_later(-2))
    with commit():
        _step(site, technicien, [technicien], label="Par lui-même", start=_later(2))
    assert heard == []


def test_a_past_step_brought_back_or_a_coming_step_pushed_into_the_past_is_told(
    heard, commit, site, bureau, technicien, technicien_b
):
    """D-496 : la règle de l'étape passée vaut seulement si elle l'est avant et après."""
    past = _step(site, bureau, [technicien], label="Reprise", start=_later(-7), end=_later(-3))
    coming = _step(site, bureau, [technicien_b], label="Finitions", start=_later(2))
    with commit(), notify.record(bureau):
        services.update_step(past, actor=bureau, end_date=_later(1))
        services.update_step(coming, actor=bureau, start_date=_later(-3), end_date=_later(-1))
    ((changes, _),) = heard
    assert {(change.person_id, change.kind) for change in changes} == {
        (technicien.pk, "crew_moved"),
        (technicien_b.pk, "crew_moved"),
    }


def test_cancel_and_restore_tell_the_teams_of_the_active_steps(
    heard, commit, site, bureau, technicien, technicien_b
):
    _step(site, bureau, [technicien], label="Dépose", start=_later(1))
    _step(site, bureau, [technicien, technicien_b], start=_later(2), end=_later(4))
    with commit():
        services.cancel(site, actor=bureau)
    with commit():
        services.restore(site, actor=bureau)
    (cancelled, _), (restored, _) = heard
    assert _summary(cancelled) == [
        (technicien.pk, "site_cancelled", "étapes 1 et 2"),
        (technicien_b.pk, "site_cancelled", "étape 2"),
    ]
    assert _summary(restored)[1] == (
        technicien_b.pk,
        "site_restored",
        "étape 2 « Gros œuvre », du 16.12 au 18.12.2026",
    )


def test_a_past_step_tells_no_one_when_added_or_when_the_worksite_is_cancelled(
    heard, commit, site, bureau, technicien, technicien_b
):
    """FR-017 (revue GStack, passe 3) : une étape finie avant aujourd'hui ne dit rien quand on
    l'ajoute, ni à l'annulation du chantier ; l'équipe d'une étape à venir est prévenue."""
    with commit():
        _step(site, bureau, [technicien], label="Reprise", start=_later(-7), end=_later(-3))
    assert heard == []
    _step(site, bureau, [technicien_b], label="Finitions", start=_later(2))
    with commit():
        services.cancel(site, actor=bureau)
    ((changes, _),) = heard
    assert [(change.person_id, change.kind) for change in changes] == [
        (technicien_b.pk, "site_cancelled")
    ]


def test_dates_across_new_year_and_three_steps_are_written_whole(
    heard, commit, site, bureau, technicien
):
    """Textes des messages (revue GStack, passe 3) : l'année de chaque date quand l'étape passe
    le Nouvel An ; trois étapes du chantier annulé : « étapes 1, 2 et 3 »."""
    with commit():
        _step(site, bureau, [technicien], start=date(2026, 12, 28), end=date(2027, 1, 5))
    ((added, _),) = heard
    assert _summary(added) == [
        (technicien.pk, "crew_added", "étape 1 « Gros œuvre », du 28.12.2026 au 05.01.2027")
    ]
    _step(site, bureau, [technicien], label="Suite", start=_later(1))
    _step(site, bureau, [technicien], label="Fin", start=_later(2))
    with commit():
        services.cancel(site, actor=bureau)
    (cancelled, _) = heard[-1]
    assert _summary(cancelled) == [(technicien.pk, "site_cancelled", "étapes 1, 2 et 3")]


def test_a_failing_listener_is_logged_by_its_type_and_the_others_still_hear(
    monkeypatch, commit, site, bureau, technicien, caplog
):
    monkeypatch.setattr(notify, "_listeners", [])
    heard = []

    def broken(changes, actor):
        raise ValueError("Villa des Messages")

    notify.register(broken)
    notify.register(lambda changes, actor: heard.append(changes))
    with commit(), caplog.at_level(logging.ERROR, logger="apps.worksites.notify"):
        step = _step(site, bureau, [technicien])
    assert step.pk is not None and len(heard) == 1
    assert "ValueError" in caplog.text and "Villa" not in caplog.text


def test_every_service_that_sends_team_changed_records_its_steps():
    """RV3 : la liste vient de l'essai des signaux des sous-traitants."""
    for name in sorted(SENDS_TEAM_CHANGED):
        assert "notify.record(" in inspect.getsource(getattr(services, name)), name
