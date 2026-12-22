"""Groupe de discussion d'un chantier, suivi par ses sous-traitants (spec 018, T039 et T041 ;
D-301, D-308, FR-025 à FR-027).

Le premier sous-traitant d'un chantier crée son groupe, avec le responsable, l'équipe par
défaut et les équipes des étapes (comptes actifs) ; les sous-traitants suivent ensuite les
étapes (ajoutés et prévenus, retirés), même d'un groupe archivé ; les employés se gèrent à la
main après la création. Une fin annoncée s'écrit dans le groupe au nom du sous-traitant.
Données fictives.
"""

import threading
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.chat import notify
from apps.chat import services as chat
from apps.chat.models import Event, Group, Kind, Membership, Message
from apps.subcontractors import groups
from apps.subcontractors.models import WorksiteGroup
from apps.worksites import services as worksite_services
from apps.worksites.models import Step
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def heard():
    """Ajouts et messages prévenus pendant le test."""
    found = {"added": [], "posted": []}
    with notify.isolated(
        member_added=lambda group, user, actor: found["added"].append(user),
        message_posted=lambda message, recipients, actor: found["posted"].append(
            (message, {user.pk for user in recipients})
        ),
    ):
        yield found


@pytest.fixture
def site(bureau, direction, technicien):
    return make.worksite(bureau, name="Villa Une", team=[technicien], manager=direction)


@pytest.fixture
def noa(firm):
    return factories.subcontractor(firm, first_name="Noa", last_name="Essai")


def group_of(site):
    link = WorksiteGroup.objects.filter(worksite=site).select_related("group").first()
    return link.group if link else None


def members_of(group) -> set:
    return set(Membership.objects.filter(group=group).values_list("user_id", flat=True))


def test_no_group_without_a_subcontractor(bureau, technicien, site):
    make.step(site, bureau, label="Colonnes", team=[technicien])
    assert group_of(site) is None


def test_the_first_subcontractor_creates_the_group_with_the_employees(
    heard, make_user, bureau, direction, technicien, technicien_b, subcontractor, site
):
    away = make_user("ancien.test", role="technicien", is_field_worker=True, is_active=False)
    worksite_services.update_worksite(site, actor=bureau, team=[technicien, away])
    make.step(site, bureau, label="Colonnes", team=[technicien_b])
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    assert group.name == f"{site.number} · Villa Une"
    assert members_of(group) == {
        bureau.pk,
        direction.pk,
        technicien.pk,
        technicien_b.pk,
        subcontractor.pk,
    }
    first = Message.objects.filter(group=group).order_by("id").first()
    assert (first.kind, first.event, first.author) == (Kind.EVENT, Event.CREATED, bureau)
    assert subcontractor in heard["added"]


def test_another_subcontractor_is_added_and_told(heard, bureau, subcontractor, noa, site):
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    heard["added"].clear()
    make.step(site, bureau, label="Faïence", team=[noa])
    assert group_of(site) == group and noa.pk in members_of(group)
    assert heard["added"] == [noa]


def test_leaving_his_last_step_removes_him(bureau, technicien, subcontractor, site):
    first = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    second = make.step(site, bureau, label="Faïence", team=[subcontractor])
    group = group_of(site)
    worksite_services.update_step(first, actor=bureau, team=[technicien])
    assert subcontractor.pk in members_of(group)
    worksite_services.update_step(second, actor=bureau, team=[])
    assert subcontractor.pk not in members_of(group)
    last = Message.objects.filter(group=group).order_by("id").last()
    assert (last.event, last.subject) == (Event.REMOVED, subcontractor)


def test_a_removed_step_or_a_cancelled_worksite_removes_him_until_restored(
    bureau, subcontractor, site
):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    worksite_services.remove_step(step, actor=bureau)
    assert subcontractor.pk not in members_of(group)
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    assert subcontractor.pk in members_of(group)
    worksite_services.cancel(site, actor=bureau)
    assert subcontractor.pk not in members_of(group)
    worksite_services.restore(site, actor=bureau)
    assert group_of(site) == group and subcontractor.pk in members_of(group)
    assert WorksiteGroup.objects.count() == 1


def test_an_archived_group_still_follows_the_steps(direction, bureau, subcontractor, noa, site):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    chat.archive(group, actor=direction)
    worksite_services.update_step(step, actor=bureau, team=[noa])
    assert noa.pk in members_of(group)
    assert subcontractor.pk not in members_of(group)


def test_a_long_or_taken_name_fits_in_60_characters(bureau, direction, subcontractor):
    long_site = make.worksite(bureau, name="Résidence " + "x" * 110)
    make.step(long_site, bureau, label="Carrelage", team=[subcontractor])
    name = group_of(long_site).name
    assert name.startswith(f"{long_site.number} · Résidence x") and len(name) <= 60
    taken = make.worksite(bureau, name="Villa Prise")
    chat.create_group(actor=direction, name=f"{taken.number} · VILLA PRISE")
    make.step(taken, bureau, label="Carrelage", team=[subcontractor])
    assert group_of(taken).name == f"{taken.number} · Villa Prise (2)"
    long_taken = make.worksite(bureau, name="Résidence " + "y" * 110)
    chat.create_group(actor=direction, name=groups.group_name(long_taken, 1))
    make.step(long_taken, bureau, label="Carrelage", team=[subcontractor])
    name = group_of(long_taken).name
    assert name.endswith(" (2)") and len(name) <= 60


def test_an_ended_access_keeps_him_and_a_disabled_account_is_absent(
    bureau, subcontractor, noa, site
):
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    subcontractor.access_ends_on = timezone.localdate() - timedelta(days=1)
    subcontractor.save(update_fields=["access_ends_on"])
    noa.is_active = False
    noa.save(update_fields=["is_active"])
    make.step(site, bureau, label="Faïence", team=[noa])
    assert subcontractor.pk in members_of(group)
    assert noa.pk not in members_of(group)


def test_an_employee_added_to_a_step_joins_the_group(
    heard, bureau, technicien_b, subcontractor, site
):
    """Constat R45-5, V6 du cahier (D-624) : un employé ajouté à une étape après la création du
    groupe y entre, prévenu comme tout ajout (aucune nouvelle sorte d'alerte) ; retiré de sa
    dernière étape, il y reste : le bureau l'enlève s'il le veut."""
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    step = make.step(site, bureau, label="Faïence", team=[technicien_b])
    assert technicien_b.pk in members_of(group)
    assert technicien_b in heard["added"]
    assert Message.objects.filter(group=group, event=Event.ADDED, subject=technicien_b).exists()
    worksite_services.remove_step(step, actor=bureau)
    assert technicien_b.pk in members_of(group)


def test_an_employee_the_office_took_out_does_not_come_back_alone(
    bureau, technicien, technicien_b, subcontractor, noa, site
):
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    chat.remove_member(group, actor=bureau, user=technicien)
    make.step(site, bureau, label="Faïence", team=[noa, technicien])
    assert technicien.pk not in members_of(group)
    chat.add_members(group, actor=bureau, users=[technicien_b])
    make.step(site, bureau, label="Joints", team=[noa])
    assert technicien_b.pk in members_of(group)


def test_an_employee_who_arrives_joins_and_is_never_removed_alone(
    heard, bureau, technicien, technicien_b, subcontractor, site
):
    """Cahier de recette V6 : un ouvrier mis dans une étape après la création du groupe y entre
    (ligne d'information, prévenu) ; sorti de l'étape, il reste dans le groupe."""
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    assert technicien_b.pk not in members_of(group)
    heard["added"].clear()
    step = make.step(site, bureau, label="Faïence", team=[technicien_b])
    assert technicien_b.pk in members_of(group)
    assert heard["added"] == [technicien_b]
    assert Message.objects.filter(
        group=group, kind=Kind.EVENT, event=Event.ADDED, subject=technicien_b
    ).exists()
    worksite_services.update_step(step, actor=bureau, team=[])
    assert technicien_b.pk in members_of(group)


def test_an_employee_removed_by_hand_is_not_added_back(bureau, technicien, subcontractor, site):
    make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    chat.remove_member(group, actor=bureau, user=technicien)
    make.step(site, bureau, label="Faïence", team=[technicien])
    make.step(site, bureau, label="Joints", team=[subcontractor])
    assert technicien.pk not in members_of(group)


def test_an_error_of_the_reconciliation_cancels_the_step_change(
    monkeypatch, bureau, subcontractor, site
):
    def broken(**kwargs):
        raise RuntimeError("réconciliation en panne")

    monkeypatch.setattr(chat, "linked_create", broken)
    with pytest.raises(RuntimeError), transaction.atomic():
        make.step(site, bureau, label="Carrelage", team=[subcontractor])
    assert not Step.objects.filter(label="Carrelage").exists()
    assert group_of(site) is None


def test_reads_stay_bounded(bureau, technicien, subcontractor, site):
    make.step(site, bureau, label="Carrelage", team=[subcontractor])

    def reads() -> int:
        with CaptureQueriesContext(connection) as queries:
            groups.reconcile(site, actor=bureau)
        return len(queries)

    few = reads()
    for number in range(5):
        make.step(site, bureau, label=f"Étape {number}", team=[technicien, subcontractor])
    assert reads() == few


@pytest.mark.django_db(transaction=True)
def test_two_team_changes_at_once_make_one_group(bureau, firm):
    with transaction.atomic():
        site = make.worksite(bureau, name="Villa Deux")
        people = [
            factories.subcontractor(firm, first_name=name, last_name="Essai")
            for name in ("Alex", "Lou")
        ]
    errors = []
    barrier = threading.Barrier(2)

    def add(person):
        try:
            barrier.wait()
            with transaction.atomic():
                make.step(site, bureau, label=f"Étape {person.first_name}", team=[person])
        except Exception as error:  # noqa: BLE001 — vérifiée après
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=add, args=(person,)) for person in people]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert WorksiteGroup.objects.filter(worksite=site).count() == 1
    assert {person.pk for person in people} <= members_of(group_of(site))


# --- Fin annoncée dans le groupe (T041) -------------------------------------------------------


def test_an_announced_end_is_written_in_his_name(heard, bureau, technicien, subcontractor, site):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    end = timezone.localdate() + timedelta(days=6)
    worksite_services.announce_end(step, actor=subcontractor, end=end, note="Joints le matin")
    message = Message.objects.filter(group=group).order_by("id").last()
    assert (message.kind, message.author) == (Kind.MESSAGE, subcontractor)
    assert message.text == (
        f"Fin annoncée pour l'étape « Carrelage » : le {end:%d.%m.%Y}.\nJoints le matin"
    )
    [(posted, recipients)] = heard["posted"]
    assert posted == message and technicien.pk in recipients


def test_no_line_in_an_archived_group(heard, direction, bureau, subcontractor, site):
    step = make.step(site, bureau, label="Carrelage", team=[subcontractor])
    group = group_of(site)
    chat.archive(group, actor=direction)
    before = Message.objects.filter(group=group).count()
    worksite_services.announce_end(step, actor=subcontractor, end=timezone.localdate())
    assert Message.objects.filter(group=group).count() == before
    assert heard["posted"] == []
    assert Group.objects.get(pk=group.pk).archived_at is not None
