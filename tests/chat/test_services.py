"""Groupes et membres (US1, US5 ; FR-001 à FR-005, FR-017, FR-022) : règles, lignes
d'information et journal, sans le nom du groupe ni le texte d'un message."""

import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.chat import services
from apps.chat.models import Event, Group, Kind, Membership, Message
from apps.core.models import AuditEntry
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification
from tests import factories

pytestmark = pytest.mark.django_db


def _events(group) -> list[tuple]:
    return list(
        Message.objects.filter(group=group, kind=Kind.EVENT)
        .order_by("id")
        .values_list("event", "author__username", "subject__username")
    )


def _journal(group) -> list[tuple]:
    return list(
        AuditEntry.objects.filter(object_type="chat.group", object_id=str(group.pk))
        .order_by("id")
        .values_list("action", "field", "new_value")
    )


def test_the_office_creates_a_group_with_its_members(bureau, technicien, technicien_b):
    group = services.create_group(
        actor=bureau, name="  Chantier Rive  ", members=[technicien, technicien_b, bureau]
    )
    assert group.name == "Chantier Rive"
    assert group.created_by == bureau
    memberships = {m.user_id: m for m in group.memberships.all()}
    assert set(memberships) == {bureau.pk, technicien.pk, technicien_b.pk}
    assert memberships[bureau.pk].added_by_id is None
    assert memberships[technicien.pk].added_by_id == bureau.pk
    assert _events(group) == [
        (Event.CREATED, "bureau.test", None),
        (Event.ADDED, "bureau.test", "technicien.test"),
        (Event.ADDED, "bureau.test", "technicien.b.test"),
    ]
    # Rien de non lu : le créateur a tout lu, chacun est lu jusqu'à son arrivée (FR-002b).
    last = group.messages.order_by("-id").first().id
    assert memberships[bureau.pk].last_read_id == last
    assert _journal(group) == [
        ("chat.create", "", ""),
        ("chat.member_add", "member", str(technicien.pk)),
        ("chat.member_add", "member", str(technicien_b.pk)),
    ]
    added = Notification.objects.filter(kind=NotificationKind.CHAT_ADDED, chat_group=group)
    assert sorted(added.values_list("recipient_id", flat=True)) == sorted(
        [technicien.pk, technicien_b.pk]
    )


def test_the_direction_creates_groups_too(direction, technicien):
    group = services.create_group(
        actor=direction, name="Direction et terrain", members=[technicien]
    )
    assert group.memberships.count() == 2


def test_a_technician_cannot_create_a_group(technicien):
    with pytest.raises(PermissionDenied):
        services.create_group(actor=technicien, name="Terrain")


@pytest.mark.parametrize(
    ("name", "message"),
    [("   ", services.NAME_EMPTY), ("x" * 61, services.NAME_TOO_LONG)],
)
def test_a_group_name_is_given_and_short(bureau, name, message):
    with pytest.raises(ValidationError) as error:
        services.create_group(actor=bureau, name=name)
    assert error.value.messages == [message]


def test_an_active_group_name_is_unique_whatever_the_case(bureau, group):
    with pytest.raises(ValidationError) as error:
        services.create_group(actor=bureau, name="SECRÉTARIAT")
    assert error.value.messages == [services.NAME_TAKEN]


def test_an_inactive_account_is_never_added(bureau, technicien, outsider, group):
    outsider.is_active = False
    outsider.save(update_fields=["is_active"])
    with pytest.raises(ValidationError) as error:
        services.add_members(group, actor=bureau, users=[outsider])
    assert error.value.messages == [services.NOT_ACTIVE_ACCOUNT]
    assert not group.memberships.filter(user=outsider).exists()
    with pytest.raises(ValidationError):
        services.create_group(actor=bureau, name="Nouveau", members=[technicien, outsider])
    assert not Group.objects.filter(name="Nouveau").exists()


def test_members_are_added_once_and_told(bureau, technicien, outsider, group):
    added = services.add_members(group, actor=bureau, users=[technicien, outsider, outsider])
    assert [m.user_id for m in added] == [outsider.pk]
    membership = Membership.objects.get(group=group, user=outsider)
    assert membership.added_by == bureau
    assert membership.last_read_id == group.messages.order_by("-id").first().id
    told = Notification.objects.filter(recipient=outsider, kind=NotificationKind.CHAT_ADDED)
    assert told.count() == 1


def test_a_member_is_removed_with_a_trace(bureau, technicien, group):
    services.remove_member(group, actor=bureau, user=technicien)
    assert not group.memberships.filter(user=technicien).exists()
    assert _events(group)[-1] == (Event.REMOVED, "bureau.test", "technicien.test")
    assert _journal(group)[-1] == ("chat.member_remove", "member", str(technicien.pk))
    with pytest.raises(ValidationError) as error:
        services.remove_member(group, actor=bureau, user=technicien)
    assert error.value.messages == [services.NOT_A_MEMBER]


def test_the_last_office_member_may_leave_and_the_direction_still_manages(
    bureau, direction, technicien, group
):
    services.remove_member(group, actor=bureau, user=bureau)
    assert _events(group)[-1] == (Event.REMOVED, "bureau.test", "bureau.test")
    services.remove_member(group, actor=direction, user=technicien)
    assert set(group.memberships.values_list("user__username", flat=True)) == {"technicien.b.test"}


@pytest.mark.parametrize("action", ["rename", "add", "remove"])
def test_a_technician_member_never_manages(technicien, technicien_b, outsider, group, action):
    with pytest.raises(PermissionDenied):
        if action == "rename":
            services.rename(group, actor=technicien, name="Autre")
        elif action == "add":
            services.add_members(group, actor=technicien, users=[outsider])
        else:
            services.remove_member(group, actor=technicien, user=technicien_b)


def test_an_office_account_outside_the_group_does_not_manage_it(make_user, group):
    other = make_user("bureau.b.test", role="bureau", first_name="Noé", last_name="Nouveau")
    with pytest.raises(PermissionDenied):
        services.rename(group, actor=other, name="Autre")


def test_renaming_writes_a_line_and_a_journal_entry_without_the_name(bureau, direction, group):
    assert services.rename(group, actor=bureau, name="Équipe du lundi") is True
    group.refresh_from_db()
    assert group.name == "Équipe du lundi"
    line = group.messages.order_by("-id").first()
    assert (line.event, line.text) == (Event.RENAMED, "Équipe du lundi")
    assert _journal(group)[-1] == ("chat.rename", "", "")
    assert services.rename(group, actor=direction, name="Équipe du lundi") is False
    assert group.messages.count() == 1  # la ligne du renommage, pas une de plus


def test_renaming_to_a_name_taken_by_an_active_group_is_refused(bureau, group):
    factories.chat_group(bureau, name="Chantiers")
    with pytest.raises(ValidationError) as error:
        services.rename(group, actor=bureau, name="chantiers")
    assert error.value.messages == [services.NAME_TAKEN]


def test_the_direction_joins_a_group_once(direction, group):
    assert services.join(group, actor=direction) is True
    membership = Membership.objects.get(group=group, user=direction)
    assert membership.added_by == direction
    assert _events(group)[-1] == (Event.ADDED, "direction.test", "direction.test")
    assert services.join(group, actor=direction) is False
    assert not Notification.objects.filter(recipient=direction).exists()


def test_only_the_direction_joins_archives_and_reactivates(bureau, group):
    for action in (services.join, services.archive, services.reactivate):
        with pytest.raises(PermissionDenied):
            action(group, actor=bureau)


def test_archiving_and_reactivating(direction, bureau, technicien, group):
    services.archive(group, actor=direction)
    group.refresh_from_db()
    assert not group.is_active
    assert group.archived_by == direction
    with pytest.raises(services.WrongState):
        services.archive(group, actor=direction)
    for write in (
        lambda: services.rename(group, actor=bureau, name="Autre"),
        lambda: services.add_members(group, actor=bureau, users=[technicien]),
        lambda: services.remove_member(group, actor=bureau, user=technicien),
        lambda: services.join(group, actor=direction),
        lambda: services.post(group, author=technicien, text="Bonjour", token=uuid.uuid4()),
    ):
        with pytest.raises(services.Archived):
            write()
    services.reactivate(group, actor=direction)
    group.refresh_from_db()
    assert group.is_active
    assert group.archived_by is None
    with pytest.raises(services.WrongState):
        services.reactivate(group, actor=direction)
    assert [entry[0] for entry in _journal(group)] == ["chat.archive", "chat.reactivate"]
    assert [event for event, _, _ in _events(group)] == [Event.ARCHIVED, Event.REACTIVATED]


def test_an_archived_group_frees_its_name_until_it_comes_back(direction, bureau, group):
    services.archive(group, actor=direction)
    services.create_group(actor=bureau, name="Secrétariat")
    with pytest.raises(ValidationError) as error:
        services.reactivate(group, actor=direction)
    assert error.value.messages == [services.NAME_TAKEN]
    group.refresh_from_db()
    assert not group.is_active


def test_the_journal_never_holds_a_group_name_or_a_message(bureau, technicien, group):
    services.rename(group, actor=bureau, name="Nom secret")
    posted = services.post(group, author=technicien, text="Texte secret", token=uuid.uuid4())
    services.retract(group, posted.message.pk, actor=technicien)
    entries = AuditEntry.objects.filter(action__startswith="chat.")
    assert entries.exists()
    for values in entries.values_list("object_id", "field", "old_value", "new_value"):
        assert not any("secret" in value.lower() for value in values)
        assert not any("secrétariat" in value.lower() for value in values)
    assert entries.get(action="chat.retract").new_value == str(posted.message.pk)
