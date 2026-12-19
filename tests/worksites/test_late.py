"""Prise des étapes en retard (D-223, FR-031, FR-032 ; research.md R4) : une fois par étape et
par date de fin ; jamais un chantier annulé ou facturé, une étape terminée ou retirée."""

import threading
from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.worksites import late, services, states
from apps.worksites.models import Step, Worksite
from apps.worksites.provider import PROVIDER, deadlines
from tests.worksites import make

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 15)


def _claim(today=TODAY):
    with transaction.atomic():
        return late.claim_newly_late(today)


def _step(site, actor, label, start, end=None):
    return make.step(site, actor, label=label, start=start, end=end or start)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau)


def test_a_late_step_is_claimed_once_per_end_date(site, bureau):
    step = _step(site, bureau, "Dépose", TODAY - timedelta(days=3), TODAY - timedelta(days=1))
    [found] = _claim()
    assert found.worksite == site
    assert [(s.position, s.end) for s in found.steps] == [(1, TODAY - timedelta(days=1))]
    step.refresh_from_db()
    assert step.late_notice_end == step.end_date
    assert _claim() == []  # déjà signalée
    assert _claim(TODAY + timedelta(days=5)) == []  # toujours la même date de fin


def test_a_new_end_date_that_passes_is_a_new_delay(site, bureau):
    step = _step(site, bureau, "Dépose", TODAY - timedelta(days=3), TODAY - timedelta(days=1))
    _claim()
    services.update_step(step, actor=bureau, end_date=TODAY + timedelta(days=2))
    assert _claim() == []  # pas encore passée
    assert len(_claim(TODAY + timedelta(days=3))) == 1


def test_reopening_is_signalled_only_if_never_signalled(site, bureau):
    signalled = _step(
        site, bureau, "Signalée", TODAY - timedelta(days=4), TODAY - timedelta(days=2)
    )
    _claim()
    make.finish(signalled, bureau)
    never = _step(site, bureau, "Jamais", TODAY - timedelta(days=3), TODAY - timedelta(days=1))
    make.finish(never, bureau)
    assert _claim() == []
    services.reopen_step(signalled, actor=bureau)
    services.reopen_step(never, actor=bureau)
    [found] = _claim()
    assert [s.position for s in found.steps] == [2]  # « Jamais » seulement


def test_never_for_done_removed_cancelled_or_invoiced(site, bureau):
    past = TODAY - timedelta(days=2)
    make.finish(_step(site, bureau, "Finie", past), bureau)
    services.remove_step(_step(site, bureau, "Retirée", past), actor=bureau)
    cancelled = make.worksite(bureau, name="Annulé")
    _step(cancelled, bureau, "Annulée", past)
    services.cancel(cancelled, actor=bureau)
    invoiced = make.worksite(bureau, name="Facturé")
    _step(invoiced, bureau, "Facturée", past)
    Worksite.objects.filter(pk=invoiced.pk).update(
        invoice_reference="FA-1", invoiced_at=timezone.now(), invoiced_by=bureau
    )
    assert _claim() == []
    assert Step.objects.filter(late_notice_end__isnull=False).count() == 0


def test_steps_are_grouped_by_worksite_in_their_order(site, bureau):
    other = make.worksite(bureau, name="Second")
    _step(site, bureau, "C", TODAY - timedelta(days=2))
    _step(site, bureau, "A", TODAY - timedelta(days=6))
    _step(site, bureau, "Pas en retard", TODAY + timedelta(days=1))
    _step(other, bureau, "B", TODAY - timedelta(days=1))
    found = _claim()
    assert [item.worksite for item in found] == [site, other]
    assert [s.position for s in found[0].steps] == [1, 2]
    assert [s.position for s in found[1].steps] == [1]


@pytest.mark.parametrize("done", [False, True])
@pytest.mark.parametrize(("start", "end"), [(-5, -2), (-3, -1), (-2, 0), (0, 0), (1, 3)])
def test_the_claim_uses_the_rule_of_the_marks(site, bureau, technicien, done, start, end):
    """Parité (revue R4) : la prise en SQL, les comptes de la liste, le terrain et les
    échéances disent le même retard que l'état affiché."""
    step = make.step(
        site,
        bureau,
        label="Étape",
        start=TODAY + timedelta(days=start),
        end=TODAY + timedelta(days=end),
        team=[technicien],
    )
    if done:
        make.finish(step, bureau)
    shown = states.step_state(
        done=done, start_date=step.start_date, end_date=step.end_date, today=TODAY
    )
    is_late = shown == states.LATE
    assert late.pending(TODAY).filter(pk=step.pk).exists() == is_late
    row = Worksite.objects.filter(pk=site.pk).with_progress(TODAY).get()
    assert row.steps_late == int(is_late)
    assert bool(PROVIDER.field(technicien, TODAY).late) == is_late
    lines = deadlines(TODAY)
    assert [line.late for line in lines] == ([] if done else [is_late])


@pytest.mark.django_db(transaction=True)
def test_two_claims_at_once_take_each_step_once(bureau):
    with transaction.atomic():
        site = make.worksite(bureau)
        for n in range(4):
            _step(site, bureau, f"Étape {n}", TODAY - timedelta(days=5 + n))
    results, errors = [], []
    barrier = threading.Barrier(2)

    def claim():
        try:
            barrier.wait()
            results.append(_claim())
        except Exception as error:  # noqa: BLE001 — vérifiée après
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    taken = [s.position for found in results for item in found for s in item.steps]
    assert sorted(taken) == [1, 2, 3, 4]
