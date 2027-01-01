"""Chantiers fictifs (T040, research.md R9) : refusés sur des données réelles, jamais en double,
les états du tableau de bord représentés (en préparation, en cours, en retard, à facturer,
facturé) ; suivi financier du lot F7 (T029) : travaux dans les trois états, dont un noté après la
facture, deux acomptes, un budget et un coût horaire."""

import io

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import states
from apps.worksites.models import (
    Deposit,
    Document,
    ExtraWork,
    ExtraWorkState,
    LabourCost,
    Photo,
    Worksite,
)

pytestmark = pytest.mark.django_db


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def test_seed_is_refused_on_real_data(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("bureau.demo", "bureau")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo_worksites")
    assert not Worksite.objects.exists()


def test_seed_needs_the_demo_accounts(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_worksites")


def test_seed_loads_each_state_once(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    assert "Chantiers fictifs prêts : CH-" in _run("seed_demo_worksites")
    assert "déjà chargés" in _run("seed_demo_worksites")
    today = timezone.localdate()
    found = {
        site.name: (summary.state, summary.late)
        for site in Worksite.objects.with_progress(today)
        for summary in [states.summary(site, today)]
    }
    assert len(found) == 6
    assert max(map(len, found)) >= 80  # un nom long, pour voir ce qu'il fait aux écrans
    assert found["Appartement des Cèdres"] == (states.INVOICED, False)
    assert found["Maison du Verger"] == (states.PREPARATION, False)
    assert found["Chalet des Essences"] == (states.FINISHED, False)
    assert found["Immeuble Les Glycines"] == (states.RUNNING, True)
    assert found["Villa des Tilleuls"] == (states.RUNNING, False)
    assert Worksite.objects.filter(cover__isnull=True).count() == 0
    assert Photo.objects.filter(observation__isnull=False).exists()
    assert not Document.objects.filter(has_prices=True, team_visible=True).exists()


def test_seed_adds_the_finance_examples_once(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    _run("seed_demo_worksites")
    _run("seed_demo_worksites")  # relancé : rien en double
    assert set(ExtraWork.objects.values_list("state", flat=True)) == set(ExtraWorkState.values)
    late = ExtraWork.objects.filter(after_invoice=True)
    assert [(work.state, work.worksite.is_invoiced) for work in late] == [
        (ExtraWorkState.TO_CLASSIFY, True)
    ]
    assert Photo.objects.filter(extra_work__isnull=False).exists()
    assert Deposit.objects.count() == 2
    assert Worksite.objects.filter(hours_budget__isnull=False).count() == 1
    assert LabourCost.objects.count() == 1
    assert AuditEntry.objects.filter(action="labour_cost.update").count() == 1
