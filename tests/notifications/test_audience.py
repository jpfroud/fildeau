"""« Notifications sur mes appareils » dit à chacun ce qu'il recevra (constat P43-12), d'après
les types que Fildeau lui envoie vraiment. Données fictives."""

import html

import pytest
from django.urls import reverse

from apps.notifications import audience
from apps.notifications.models import CREW_KINDS, DIRECTION_KINDS, OFFICE_KINDS, Kind
from apps.notifications.services import GROUP_KINDS
from tests import factories

pytestmark = pytest.mark.django_db


def _kinds(user) -> set:
    return set().union(*(kinds for _text, kinds in audience.parts(user)))


def test_each_one_is_told_what_they_receive_and_nothing_else(make_user, direction, technicien):
    bureau = make_user("bureau.seul.test", role="bureau")
    boss_on_site = make_user("patron.terrain.test", role="direction", is_field_worker=True)
    sub = factories.subcontractor(factories.company(direction))
    field = audience.FIELD[1]
    # Un sous-traitant : ses étapes et ses groupes, les seuls que services.notify lui envoie.
    assert _kinds(sub) == CREW_KINDS | GROUP_KINDS
    assert _kinds(bureau) >= OFFICE_KINDS
    assert not _kinds(bureau) & (DIRECTION_KINDS | field)
    assert _kinds(direction) >= OFFICE_KINDS | DIRECTION_KINDS
    assert not _kinds(direction) & field
    assert field <= _kinds(boss_on_site)
    assert not _kinds(technicien) & (OFFICE_KINDS | DIRECTION_KINDS)
    # Chaque type envoyé est annoncé à quelqu'un.
    everyone = (direction, bureau, technicien, boss_on_site, sub)
    assert set().union(*(_kinds(user) for user in everyone)) == set(Kind)


def test_the_devices_page_says_it_in_one_sentence(login_client, push_keys, direction, technicien):
    sub = factories.subcontractor(factories.company(direction))
    assert audience.devices_sentence(sub) == (
        "Recevez sur cet appareil les changements de vos étapes de chantier et les messages de "
        "vos groupes, même quand Fildeau est fermé."
    )
    assert audience.devices_sentence(technicien) == (
        "Recevez sur cet appareil les urgences, vos interventions (prévues, changées ou "
        "annulées), vos étapes de chantier, ce qui change dans vos heures, vos congés et "
        "absences, vos rendez-vous et les messages de vos groupes, même quand Fildeau est fermé."
    )
    said = audience.devices_sentence(direction)
    assert "les échéances des véhicules" in said and "vos interventions" not in said
    for user in (direction, technicien, sub):
        page = login_client(user).get(reverse("notifications:devices")).content.decode()
        assert html.escape(audience.devices_sentence(user)) in page
