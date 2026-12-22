"""Groupe de l'entreprise (spec 018, US9 ; lot L7, rang 14 ; D-512 à D-514, D-519, TM-099).

Créé au premier compte dont l'accès court, tenu à chaque geste sur un compte de l'entreprise,
archivé quand plus aucun accès ne court et réactivé quand un accès reprend ; la nuit, sans
ligne ni auteur. Données fictives seulement.
"""

import io
from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from apps.chat import services as chat
from apps.chat.models import Event, Group, Membership, Message
from apps.core.management.commands.purge_expired import HOOK_FAILED
from apps.core.models import AuditEntry
from apps.notifications.models import Notification
from apps.subcontractors import groups, services
from apps.subcontractors.models import CompanyGroup, WorksiteGroup
from tests import factories, pages
from tests.accounts.test_account_management import PROVISIONAL
from tests.locks import race
from tests.worksites import make

pytestmark = pytest.mark.django_db


def day(offset: int):
    return timezone.localdate() + timedelta(days=offset)


def create(actor, firm, username, ends=30, **names):
    names.setdefault("first_name", "Lou")
    names.setdefault("last_name", "Fontaine")
    return services.create_subcontractor(
        actor=actor,
        username=username,
        phone="",
        email="",
        company=services.CompanyChoice(firm),
        access_ends_on=day(ends),
        password=PROVISIONAL,
        **names,
    )


def update(person, actor, firm, **values):
    values.setdefault("access_ends_on", person.access_ends_on)
    values.setdefault("first_name", person.first_name)
    values.setdefault("last_name", person.last_name)
    values.setdefault("phone", person.phone)
    values.setdefault("email", person.email)
    return services.update_subcontractor(
        person, actor=actor, company=services.CompanyChoice(firm), **values
    )


def link_of(firm) -> CompanyGroup:
    return CompanyGroup.objects.select_related("group").get(company=firm)


def members(group) -> set[int]:
    return set(Membership.objects.filter(group=group).values_list("user_id", flat=True))


def lines(group) -> list[str]:
    return list(
        Message.objects.filter(group=group, kind="event")
        .order_by("pk")
        .values_list("event", flat=True)
    )


def test_the_first_account_creates_the_group_with_the_office(
    bureau, direction, technicien, make_user, firm
):
    gone = make_user("bureau.parti.test", role="bureau", is_active=False)
    person = create(bureau, firm, "lou.fontaine.test")
    link = link_of(firm)
    assert link.group.name == firm.name
    assert link.access_open and link.group.is_active
    assert members(link.group) == {bureau.pk, direction.pk, person.pk}
    assert technicien.pk not in members(link.group) and gone.pk not in members(link.group)
    assert lines(link.group)[0] == Event.CREATED


def test_an_account_whose_access_ended_creates_nothing(bureau, firm):
    person = factories.subcontractor(firm, ends_on=day(-1))
    update(person, bureau, firm)
    assert not CompanyGroup.objects.exists()


def test_a_second_account_joins_and_a_moved_one_changes_group(bureau, direction, firm):
    first = create(bureau, firm, "lou.fontaine.test")
    second = create(bureau, firm, "noa.martin.test", first_name="Noa", last_name="Martin")
    group = link_of(firm).group
    assert {first.pk, second.pk} <= members(group)
    other = factories.company(bureau, name="Carrelage Essai SA", trade="Carrelage")
    update(second, bureau, other)
    assert second.pk not in members(group)
    assert second.pk in members(link_of(other).group)
    assert first.pk not in members(link_of(other).group)


def test_a_deactivated_account_leaves_at_the_next_gesture(bureau, firm):
    first = create(bureau, firm, "lou.fontaine.test")
    second = create(bureau, firm, "noa.martin.test", first_name="Noa", last_name="Martin")
    second.is_active = False
    second.save(update_fields=["is_active"])
    update(first, bureau, firm)
    assert second.pk not in members(link_of(firm).group)


def test_ending_the_last_access_archives_and_a_new_date_reactivates(bureau, firm):
    person = create(bureau, firm, "lou.fontaine.test")
    assert services.end_access(person, actor=bureau)
    link = link_of(firm)
    assert not link.group.is_active and not link.access_open
    assert link.group.archived_by == bureau
    assert lines(link.group)[-1] == Event.ARCHIVED
    person.refresh_from_db()
    update(person, bureau, firm, access_ends_on=day(20))
    link = link_of(firm)
    assert link.group.is_active and link.access_open
    assert lines(link.group)[-1] == Event.REACTIVATED


def test_one_open_account_keeps_the_group_open(bureau, firm):
    first = create(bureau, firm, "lou.fontaine.test")
    create(bureau, firm, "noa.martin.test", first_name="Noa", last_name="Martin")
    services.end_access(first, actor=bureau)
    assert link_of(firm).group.is_active


def test_a_name_taken_meanwhile_is_suffixed_at_reactivation(bureau, firm):
    person = create(bureau, firm, "lou.fontaine.test")
    services.end_access(person, actor=bureau)
    chat.create_group(actor=bureau, name=firm.name, members=[])
    person.refresh_from_db()
    update(person, bureau, firm, access_ends_on=day(20))
    group = link_of(firm).group
    assert group.is_active and group.name == f"{firm.name} (2)"


def test_the_night_archives_without_line_and_reactivation_waits_for_a_change(
    bureau, direction, firm
):
    person = create(bureau, firm, "lou.fontaine.test", ends=1)
    group = link_of(firm).group
    before = lines(group)
    night = groups.nightly(today=day(2))
    group.refresh_from_db()
    assert night.archived == 1 and not group.is_active
    assert group.archived_by is None and lines(group) == before
    entry = AuditEntry.objects.filter(action="chat.archive").latest("pk")
    assert entry.actor is None
    chat.reactivate(group, actor=direction)  # à la main : il reste actif
    assert groups.nightly(today=day(3)).archived == 0
    group.refresh_from_db()
    assert group.is_active
    assert person.pk in members(group)


def test_a_manual_archive_stays_while_the_access_runs(bureau, direction, firm):
    create(bureau, firm, "lou.fontaine.test")
    group = link_of(firm).group
    chat.archive(group, actor=direction)
    assert groups.nightly().reactivated == 0
    group.refresh_from_db()
    assert not group.is_active


def test_the_night_counts_only_what_it_changed(bureau, direction, firm):
    """Revue GStack du lot L7 : un groupe déjà archivé à la main n'est pas compté « archivé »
    quand l'accès de l'entreprise prend fin ; l'état de l'accès est quand même noté."""
    create(bureau, firm, "lou.fontaine.test", ends=1)
    chat.archive(link_of(firm).group, actor=direction)
    assert groups.nightly(today=day(2)).archived == 0
    assert not link_of(firm).access_open


def test_the_night_creates_the_group_of_an_older_company(bureau, direction, firm):
    person = factories.subcontractor(firm)
    night = groups.nightly()
    link = link_of(firm)
    assert night.created == 1
    assert link.group.created_by == firm.created_by
    assert {bureau.pk, direction.pk, person.pk} <= members(link.group)
    assert groups.nightly().created == 0


def test_the_night_line_counts_only(bureau, firm):
    factories.subcontractor(firm)
    assert groups.nightly().line() == (
        "Groupes des entreprises : 1 créé(s), 0 archivé(s), 0 réactivé(s), 0 en erreur."
    )
    assert groups.nightly().line() == ""


def test_a_failing_company_does_not_stop_the_others(bureau, firm, monkeypatch):
    other = factories.company(bureau, name="Carrelage Essai SA", trade="Carrelage")
    factories.subcontractor(firm)
    factories.subcontractor(other)
    real = groups._night

    def broken(pk, today):
        if pk == firm.pk:
            raise RuntimeError("panne")
        return real(pk, today)

    monkeypatch.setattr(groups, "_night", broken)
    night = groups.nightly()
    assert (night.created, night.failed) == (1, 1)
    assert CompanyGroup.objects.filter(company=other).exists()


def test_a_name_too_long_is_cut_to_60_characters(bureau):
    firm = factories.company(bureau, name="Entreprise " + "très longue " * 8)
    create(bureau, firm, "lou.fontaine.test")
    assert len(link_of(firm).group.name) <= 60


def test_the_members_page_says_why_he_comes_and_goes(login_client, bureau, direction, firm):
    """R-67 et lot L7 : dans le groupe de son entreprise, le sous-traitant suit son compte ; dans
    celui d'un chantier, ses étapes (la fin d'accès n'y change rien)."""
    worker = create(bureau, firm, "lou.fontaine.test")
    client = login_client(bureau)
    url = reverse("chat:members", args=[link_of(firm).group.pk])
    # Le « · » est dessiné ({% dot %}, D-407) : la page se lit comme on la voit.
    assert "il entre et sort tout seul, avec son compte · " in pages.as_read(
        client.get(url).content.decode()
    )
    site = make.worksite(bureau, name="Villa Deux", manager=direction)
    make.step(site, bureau, label="Carrelage", team=[worker])
    group = WorksiteGroup.objects.get(worksite=site).group
    page = pages.as_read(client.get(reverse("chat:members", args=[group.pk])).content.decode())
    assert "il entre et sort tout seul, selon ses étapes · " in page


def test_others_never_get_in(login_client, bureau, technicien, firm):
    create(bureau, firm, "lou.fontaine.test")
    group = link_of(firm).group
    other = factories.company(bureau, name="Carrelage Essai SA", trade="Carrelage")
    stranger = create(bureau, other, "sami.evier.test", first_name="Sami", last_name="Évier")
    assert stranger.pk not in members(group)
    assert (
        login_client(technicien).get(reverse("chat:conversation", args=[group.pk])).status_code
        == 403
    )


@pytest.mark.django_db(transaction=True)
def test_two_first_accounts_at_once_make_one_group(bureau, direction, firm):
    race(
        lambda: create(bureau, firm, "lou.fontaine.test"),
        lambda: create(direction, firm, "noa.martin.test", first_name="Noa", last_name="Martin"),
    )
    assert Group.objects.count() == 1
    assert len(members(link_of(firm).group)) == 4


def test_the_night_creates_silently_in_the_name_of_who_registered_the_company(
    bureau, direction, make_user
):
    """Entreprise d'avant le lot (revue R2, D-514) : personne n'est prévenu ; journal sans auteur ;
    la personne qui l'a enregistrée, partie depuis, n'en est pas membre."""
    gone = make_user("bureau.parti.test", role="bureau", is_active=False)
    older = factories.company(gone, name="Ancienne Entreprise SA")
    person = factories.subcontractor(older)
    notified = Notification.objects.count()
    assert groups.nightly().created == 1
    group = link_of(older).group
    assert group.created_by == gone
    assert members(group) == {bureau.pk, direction.pk, person.pk}
    assert Notification.objects.count() == notified
    assert lines(group)[0] == Event.CREATED
    assert set(Message.objects.filter(group=group).values_list("author_id", flat=True)) == {gone.pk}
    entries = AuditEntry.objects.filter(action__startswith="chat.", object_id=group.pk)
    assert entries.exists() and not entries.filter(actor__isnull=False).exists()


def test_a_form_saved_without_change_puts_back_a_missing_member(bureau, firm):
    """Revue Q3 : la fiche enregistrée sans changement tient quand même le groupe."""
    person = create(bureau, firm, "lou.fontaine.test")
    group = link_of(firm).group
    Membership.objects.filter(group=group, user=person).delete()
    person.refresh_from_db()
    assert update(person, bureau, firm) == []
    assert person.pk in members(group)


def test_the_night_failure_of_a_company_makes_the_purge_fail_after_the_others(
    bureau, firm, monkeypatch
):
    """Revue R6, D-519 : la surveillance de l'effacement de la nuit alerte."""
    other = factories.company(bureau, name="Carrelage Essai SA", trade="Carrelage")
    factories.subcontractor(firm)
    factories.subcontractor(other)
    real = groups._night

    def broken(pk, today):
        if pk == firm.pk:
            raise RuntimeError("panne")
        return real(pk, today)

    monkeypatch.setattr(groups, "_night", broken)
    with pytest.raises(CommandError) as raised:
        call_command("purge_expired", stdout=io.StringIO())
    assert raised.value.returncode == HOOK_FAILED
    assert CompanyGroup.objects.filter(company=other).exists()
    assert not CompanyGroup.objects.filter(company=firm).exists()


@pytest.mark.django_db(transaction=True)
def test_two_crossed_moves_at_once_both_succeed(bureau, firm):
    """Revue R5 : les entreprises verrouillées ensemble, dans l'ordre des identifiants."""
    other = factories.company(bureau, name="Carrelage Essai SA", trade="Carrelage")
    first = create(bureau, firm, "lou.fontaine.test")
    second = create(bureau, other, "noa.martin.test", first_name="Noa", last_name="Martin")
    race(lambda: update(first, bureau, other), lambda: update(second, bureau, firm))
    assert first.pk in members(link_of(other).group) and first.pk not in members(
        link_of(firm).group
    )
    assert second.pk in members(link_of(firm).group) and second.pk not in members(
        link_of(other).group
    )
