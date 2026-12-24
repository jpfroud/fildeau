"""Signaux des chantiers (spec 018, T036 ; R6, D-308).

Les services des chantiers qui peuvent changer les personnes d'un chantier envoient
``team_changed`` une fois, avec le chantier et la personne qui agit, pendant le geste (dans sa
transaction, l'état déjà écrit) ; ``announce_end`` envoie ``end_announced``. Une garde classe
chaque fonction publique de ``apps/worksites/services.py`` : une fonction nouvelle non classée
fait échouer le test (elle doit dire si elle change les personnes d'un chantier). Données
fictives.
"""

import inspect
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.worksites import services, signals
from apps.worksites.models import Step
from tests.worksites import make

pytestmark = pytest.mark.django_db

# Fonctions publiques du module, classées.
SENDS_TEAM_CHANGED = {"add_step", "update_step", "remove_step", "cancel", "restore"}
SENDS_END_ANNOUNCED = {"announce_end"}
SILENT = {
    "allocate_number",
    "shown",
    "create_worksite",
    "update_worksite",
    "set_cover",
    "set_invoice",
    "same_invoice",
    "step_has_photo",
    "finish_step",
    "reopen_step",
    "check_announced_end",
    "check_steps_open",
    # Lot F13 (spec 022, FR-030) : facture relue dans bexio, sans geste sur l'équipe.
    "invoice_by_system",
}


class Heard:
    """Envois reçus d'un signal : (expéditeur, arguments), plus l'état lu pendant l'envoi."""

    def __init__(self, signal, look=None):
        self.calls = []
        self.look = look
        self.signal = signal
        signal.connect(self.receive, weak=False)

    def receive(self, sender, **kwargs):
        seen = self.look(kwargs) if self.look else None
        self.calls.append((sender, kwargs, seen))

    def close(self):
        self.signal.disconnect(self.receive)


@pytest.fixture
def team_heard():
    heard = Heard(signals.team_changed)
    yield heard
    heard.close()


@pytest.fixture
def end_heard():
    heard = Heard(signals.end_announced)
    yield heard
    heard.close()


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa Une", team=[technicien])


def test_every_public_function_of_the_services_is_classified():
    public = {
        name
        for name, value in vars(services).items()
        if inspect.isfunction(value)
        and value.__module__ == services.__name__
        and not name.startswith("_")
    }
    classified = SENDS_TEAM_CHANGED | SENDS_END_ANNOUNCED | SILENT
    assert public - classified == set(), "fonction nouvelle à classer (signal ou non)"
    assert classified - public == set(), "fonction classée disparue"


def test_adding_a_step_sends_once_with_the_state_already_written(bureau, subcontractor, site):
    heard = Heard(
        signals.team_changed,
        look=lambda kwargs: set(
            Step.objects.filter(worksite=kwargs["worksite"]).values_list("team", flat=True)
        ),
    )
    try:
        make.step(site, bureau, label="Carrelage", team=[subcontractor])
    finally:
        heard.close()
    [(sender, kwargs, seen)] = heard.calls
    assert (kwargs["worksite"].pk, kwargs["actor"]) == (site.pk, bureau)
    assert subcontractor.pk in seen


@pytest.mark.parametrize("gesture", ["update_team", "remove_step", "cancel", "restore"])
def test_each_gesture_that_changes_the_people_sends_once(
    gesture, team_heard, bureau, technicien, subcontractor, site
):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    if gesture == "restore":
        services.cancel(site, actor=bureau)
    team_heard.calls.clear()
    if gesture == "update_team":
        services.update_step(step, actor=bureau, team=[technicien])
    elif gesture == "remove_step":
        services.remove_step(step, actor=bureau)
    elif gesture == "cancel":
        services.cancel(site, actor=bureau)
    else:
        services.restore(site, actor=bureau)
    [(sender, kwargs, _)] = team_heard.calls
    assert (kwargs["worksite"].pk, kwargs["actor"]) == (site.pk, bureau)


def test_a_gesture_that_changes_nothing_sends_nothing(
    team_heard, bureau, technicien, subcontractor, site
):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    other = make.step(site, bureau, label="Colonnes", team=[technicien])
    team_heard.calls.clear()
    services.update_step(step, actor=bureau, team=[subcontractor])
    services.update_step(step, actor=bureau, label="Carrelage et faïence")
    services.update_worksite(site, actor=bureau, team=[])
    make.finish(other, bureau)
    services.reopen_step(other, actor=bureau)
    services.restore(site, actor=bureau)
    assert team_heard.calls == []


def test_a_repeated_gesture_sends_once(team_heard, bureau, subcontractor, site):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    team_heard.calls.clear()
    services.remove_step(step, actor=bureau)
    services.remove_step(step, actor=bureau)
    assert len(team_heard.calls) == 1
    services.cancel(site, actor=bureau)
    services.cancel(site, actor=bureau)
    assert len(team_heard.calls) == 2


def test_announcing_an_end_sends_end_announced_once(
    end_heard, team_heard, bureau, subcontractor, site
):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    team_heard.calls.clear()
    end = timezone.localdate() + timedelta(days=4)
    services.announce_end(step, actor=subcontractor, end=end, note="Joints")
    services.announce_end(step, actor=subcontractor, end=end, note="Joints")
    [(sender, kwargs, _)] = end_heard.calls
    assert (kwargs["step"].pk, kwargs["actor"]) == (step.pk, subcontractor)
    assert kwargs["step"].announced_end == end
    assert team_heard.calls == []
