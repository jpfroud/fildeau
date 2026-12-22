"""Groupes liés à un chantier et gestes à la main (spec 018, T037 ; R6, D-308, FR-028).

Trois services des groupes, appelés seulement par les sous-traitants (frontière vérifiée dans
``tests/test_boundaries.py``), écrivent les lignes d'information et les notifications
habituelles sans les contrôles « gère le groupe » ni « groupe actif » : un retrait d'équipe
retire le sous-traitant tout de suite, même d'un groupe archivé. Les gestes à la main (comptes
proposés, création, ajout, retrait) refusent un sous-traitant avec un message clair. Données
fictives.
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.chat import forms as chat_forms
from apps.chat import notify
from apps.chat import services as chat
from apps.chat.models import Event, Group, Membership, Message
from apps.core.models import AuditEntry
from tests import pages

pytestmark = pytest.mark.django_db

BY_STEPS = (
    "Un sous-traitant rejoint le groupe de ses chantiers par les étapes : "
    "ajoutez-le à l'équipe d'une étape du chantier."
)
LEAVES_BY_STEPS = (
    "Un sous-traitant quitte le groupe de ses chantiers par les étapes : "
    "retirez-le de l'équipe de ses étapes."
)


@pytest.fixture
def added():
    heard = []
    with notify.isolated(member_added=lambda group, user, actor: heard.append(user)):
        yield heard


def members_of(group) -> set:
    return set(Membership.objects.filter(group=group).values_list("user_id", flat=True))


def events_of(group) -> list:
    return list(
        Message.objects.filter(group=group, event__gt="")
        .order_by("id")
        .values_list("event", "subject_id")
    )


def test_linked_create_writes_the_usual_lines_and_notices(added, bureau, technicien, subcontractor):
    group = chat.linked_create(
        actor=bureau, name="CH-2099-001 · Villa Une", members=[technicien, subcontractor]
    )
    assert members_of(group) == {bureau.pk, technicien.pk, subcontractor.pk}
    assert events_of(group) == [
        (Event.CREATED, None),
        (Event.ADDED, technicien.pk),
        (Event.ADDED, subcontractor.pk),
    ]
    assert added == [technicien, subcontractor]
    assert AuditEntry.objects.filter(action="chat.create", object_id=str(group.pk)).exists()


def test_linked_add_and_remove_need_neither_a_manager_nor_an_active_group(
    added, direction, bureau, technicien, subcontractor
):
    group = chat.linked_create(actor=direction, name="CH-2099-002 · Villa Deux")
    chat.archive(group, actor=direction)
    # Le bureau n'est pas membre du groupe et ne le gère pas : la réconciliation passe.
    [membership] = chat.linked_add(group, actor=bureau, users=[subcontractor])
    assert membership.user == subcontractor and membership.added_by == bureau
    assert added == [subcontractor]
    assert chat.linked_add(group, actor=bureau, users=[subcontractor]) == []
    assert chat.linked_remove(group, actor=bureau, user=subcontractor)
    assert not chat.linked_remove(group, actor=bureau, user=subcontractor)
    assert subcontractor.pk not in members_of(group)
    assert events_of(group)[-2:] == [
        (Event.ADDED, subcontractor.pk),
        (Event.REMOVED, subcontractor.pk),
    ]
    assert AuditEntry.objects.filter(action="chat.member_remove", new_value=str(subcontractor.pk))


def test_a_disabled_account_is_never_added(bureau, technicien, subcontractor):
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    group = chat.linked_create(actor=bureau, name="CH-2099-003", members=[technicien])
    assert chat.linked_add(group, actor=bureau, users=[technicien]) == []
    assert members_of(group) == {bureau.pk}


def test_accounts_offered_by_hand_never_include_a_subcontractor(bureau, subcontractor):
    assert subcontractor not in chat_forms.active_accounts()
    assert bureau in chat_forms.active_accounts()


def test_manual_gestures_refuse_a_subcontractor_clearly(direction, bureau, subcontractor):
    with pytest.raises(ValidationError) as creating:
        chat.create_group(actor=bureau, name="Essai", members=[subcontractor])
    assert creating.value.messages == [BY_STEPS]
    assert not Group.objects.filter(name="Essai").exists()
    group = chat.create_group(actor=bureau, name="Essai deux")
    with pytest.raises(ValidationError) as adding:
        chat.add_members(group, actor=bureau, users=[subcontractor])
    assert adding.value.messages == [BY_STEPS]
    assert subcontractor.pk not in members_of(group)
    chat.linked_add(group, actor=bureau, users=[subcontractor])
    for actor in (bureau, direction):
        with pytest.raises(ValidationError) as removing:
            chat.remove_member(group, actor=actor, user=subcontractor)
        assert removing.value.messages == [LEAVES_BY_STEPS]
    assert subcontractor.pk in members_of(group)


def test_the_members_page_shows_his_company_without_a_remove_button(
    login_client, bureau, technicien, subcontractor, firm
):
    group = chat.linked_create(
        actor=bureau, name="CH-2099-004 · Villa Une", members=[technicien, subcontractor]
    )
    page = login_client(bureau).get(reverse("chat:members", args=[group.pk])).content.decode()
    page = pages.as_read(page)
    assert f"Sous-traitant · {firm.name}" in page
    assert f'name="user" value="{subcontractor.pk}"' not in page
    assert f'name="user" value="{technicien.pk}"' in page
