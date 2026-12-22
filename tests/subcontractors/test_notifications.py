"""Notifications du sous-traitant (spec 018, T048 ; R10, FR-012, FR-022).

Accès terminé : rien ne lui est créé, ni par ``notify``, ni par un message ou un ajout au
groupe du chantier, et la tâche de nuit retire ses appareils. Accès ouvert : seulement les
notifications des groupes de ses chantiers, jamais une autre sorte. Données fictives.
"""

import uuid
from datetime import date
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from apps.chat import services as chat
from apps.notifications import services
from apps.notifications.models import CREW_KINDS, Device, Kind, Notification
from apps.subcontractors.models import WorksiteGroup
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

GROUP_KINDS = {Kind.CHAT_MESSAGE, Kind.CHAT_ADDED}
# Spec 024 (FR-015) : les messages des équipes des étapes de son équipe lui parviennent aussi
# (tests/notifications/test_crews.py).
ADMITTED = GROUP_KINDS | CREW_KINDS
MONDAY = (2026, 12, 21)


@pytest.fixture
def day(geneva):
    geneva.set(*MONDAY, 10)
    return make.today()


def end_access(person, ends_on: date) -> None:
    get_user_model().objects.filter(pk=person.pk).update(access_ends_on=ends_on)
    person.refresh_from_db()


def device(user, number: int) -> Device:
    return Device.objects.create(
        user=user,
        endpoint=f"https://push.example.test/appareil-{number}",
        p256dh="cle-essai",
        auth="valeur-essai",
        name="Essai",
    )


@pytest.fixture
def group(day, bureau, technicien, subcontractor):
    """Le groupe du chantier : le bureau qui l'a créé, le technicien et le sous-traitant."""
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Carrelage", start=day, team=[technicien, subcontractor])
    return WorksiteGroup.objects.get(worksite=site).group


def kinds_of(user) -> list[str]:
    return list(Notification.objects.filter(recipient=user).values_list("kind", flat=True))


def test_his_group_notifies_him_while_his_access_is_open(group, bureau, technicien, subcontractor):
    assert kinds_of(subcontractor) == [Kind.CHAT_ADDED]
    chat.post(group, author=bureau, text="Livraison demain", token=uuid.uuid4())
    assert sorted(kinds_of(subcontractor)) == sorted(GROUP_KINDS)
    assert Kind.CHAT_MESSAGE in kinds_of(technicien)


def test_nothing_reaches_an_ended_access(group, day, bureau, technicien, subcontractor):
    Notification.objects.all().delete()
    end_access(subcontractor, date(2026, 12, 20))
    chat.post(group, author=bureau, text="Livraison demain", token=uuid.uuid4())
    assert services.notify_chat_added(group, subcontractor, bureau) == []
    created = services.notify([subcontractor, technicien], Kind.CHAT_ADDED, actor=bureau)
    assert [note.recipient for note in created] == [technicien]
    assert kinds_of(subcontractor) == []
    assert Kind.CHAT_MESSAGE in kinds_of(technicien)


def test_his_last_day_still_counts(group, day, bureau, subcontractor):
    end_access(subcontractor, day)
    chat.post(group, author=bureau, text="Dernier jour", token=uuid.uuid4())
    assert Kind.CHAT_MESSAGE in kinds_of(subcontractor)


@pytest.mark.parametrize("kind", sorted(set(Kind.values) - ADMITTED))
def test_no_other_kind_ever_reaches_him(kind, day, bureau, technicien, subcontractor):
    """Dépannage, entretien, congé, bon reçu, heures, dépôt, retard d'un chantier : jamais pour
    lui, même si un expéditeur le mettait parmi les destinataires."""
    created = services.notify([subcontractor, technicien], kind, actor=bureau)
    assert [note.recipient for note in created] == [technicien]
    assert kinds_of(subcontractor) == []


def test_the_night_task_removes_the_devices_of_ended_accesses(day, firm, technicien, subcontractor):
    still = factories.subcontractor(firm, first_name="Lou", last_name="Essai", ends_on=day)
    end_access(subcontractor, date(2026, 12, 20))
    gone = device(subcontractor, 1)
    kept = {device(still, 2).pk, device(technicien, 3).pk}
    out = StringIO()
    call_command("purge_expired", stdout=out)
    assert not Device.objects.filter(pk=gone.pk).exists()
    assert set(Device.objects.values_list("pk", flat=True)) == kept
    assert "Appareils des accès terminés retirés : 1." in out.getvalue()
    out = StringIO()
    call_command("purge_expired", stdout=out)
    assert "accès terminés" not in out.getvalue()
