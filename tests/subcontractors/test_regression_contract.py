"""Contrat de non-régression du lot F11 (revue R8 du plan, tâche T004).

Écrit et vert sur le code d'avant le lot ; il reste vert, sans changement, jusqu'à la fin du
lot. Il fixe ce que les autres rôles voient et font aujourd'hui là où le lot touche le code :
double authentification du bureau, chantiers du technicien, conversation d'un groupe, pages
du personnel, planning de la semaine, réponses 404, groupes et membres. Données fictives.
"""

from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import TwoFactor
from apps.chat import services as chat_services
from apps.chat.models import Membership
from apps.interventions import planning
from apps.staff.models import Employee
from apps.staff.search import EmployeeSearch
from apps.worksites import files
from apps.worksites.models import DocumentKind
from tests import factories, pages
from tests import files as test_files
from tests.conftest import PASSWORD, post_login
from tests.worksites import make

pytestmark = pytest.mark.django_db

STAFF_NAMES = ("Direction", "Bureau", "Terrain", "Lavabo")


def _document(site, actor, name, *, visible=True, prices=False):
    return files.add_document(
        site,
        test_files.pdf(name),
        actor=actor,
        kind=DocumentKind.DOCUMENT,
        label="",
        has_prices=prices,
        team_visible=visible,
    )


# (1) Compte du bureau sans application : refusé après ses 7 jours (D-162) --------------------


def test_1_office_account_without_app_is_refused_after_its_seven_days(bureau):
    assert post_login(Client(), "bureau.test", PASSWORD).status_code == 302
    left = TwoFactor.objects.get(user=bureau).deadline - timezone.now()
    assert timedelta(days=6, hours=23) < left <= timedelta(days=7)
    TwoFactor.objects.filter(user=bureau).update(deadline=timezone.now() - timedelta(minutes=1))
    late = Client()
    assert post_login(late, "bureau.test", PASSWORD).status_code == 403
    assert "_auth_user_id" not in late.session


# (2) Technicien : ses chantiers, 404 ailleurs, encadrés et fichiers --------------------------


@pytest.fixture
def sites(bureau, technicien):
    as_manager = make.worksite(bureau, name="Chantier Responsable", manager=technicien)
    in_team = make.worksite(bureau, name="Chantier Equipe", team=[technicien])
    in_step = make.worksite(bureau, name="Chantier Etape")
    step = make.step(in_step, bureau, label="Sanitaire", team=[technicien])
    other = make.worksite(bureau, name="Chantier Ailleurs")
    return as_manager, in_team, in_step, step, other


def test_2_technician_sees_his_worksites_and_404_elsewhere(login_client, technicien, sites):
    as_manager, in_team, in_step, _step, other = sites
    client = login_client(technicien)
    listed = client.get(reverse("worksites:list")).content.decode()
    for site in (as_manager, in_team, in_step):
        assert site.name in listed
        assert client.get(reverse("worksites:detail", args=[site.number])).status_code == 200
    assert other.name not in listed
    assert client.get(reverse("worksites:detail", args=[other.number])).status_code == 404


def test_2_technician_detail_keeps_its_building_documents(login_client, bureau, technicien, sites):
    in_step = sites[2]
    factories.document(bureau, building=in_step.building, label="Notice", team_visible=True)
    url = reverse("worksites:detail", args=[in_step.number])
    page = login_client(technicien).get(url, {"onglet": "documents"}).content.decode()
    assert "Documents (1)" in page and "Notice" in page and "Immeuble" in page


def test_2_technician_files_answer_as_before(login_client, bureau, technicien, sites):
    _manager, _team, in_step, step, other = sites
    mine = make.photo(in_step, bureau, step_=step)
    theirs = make.photo(other, bureau)
    shown = _document(in_step, bureau, "plan-visible.pdf")
    priced = _document(in_step, bureau, "devis-chiffre.pdf", visible=False, prices=True)
    hidden = _document(in_step, bureau, "note-bureau.pdf", visible=False)
    client = login_client(technicien)
    allowed = (
        reverse("worksites:photo", args=[in_step.number, mine.pk]),
        reverse("worksites:photo_thumb", args=[in_step.number, mine.pk]),
        reverse("worksites:document_file", args=[in_step.number, shown.pk]),
    )
    for url in allowed:
        assert client.get(url).status_code == 200, url
    refused = (
        reverse("worksites:photo", args=[other.number, theirs.pk]),
        reverse("worksites:photo", args=[in_step.number, theirs.pk]),
        reverse("worksites:photo_thumb", args=[other.number, theirs.pk]),
        reverse("worksites:document_file", args=[in_step.number, priced.pk]),
        reverse("worksites:document_file", args=[in_step.number, hidden.pk]),
    )
    for url in refused:
        assert client.get(url).status_code == 404, url


# (3) Employé : toute la conversation d'un groupe ; gestes à la main inchangés -----------------


def test_3_an_employee_added_later_reads_the_whole_conversation(
    login_client, bureau, technicien, technicien_b
):
    group = chat_services.create_group(actor=bureau, name="Equipe Exemple", members=[technicien])
    earlier = factories.chat_message(group, bureau, text="Message avant son arrivee")
    attached = factories.chat_file(earlier)
    chat_services.add_members(group, actor=bureau, users=[technicien_b])
    client = login_client(technicien_b)
    page = client.get(reverse("chat:conversation", args=[group.pk])).content.decode()
    assert "Message avant son arrivee" in page
    assert client.get(reverse("chat:file", args=[attached.pk])).status_code == 200


def test_3_manual_gestures_of_the_office_are_unchanged(
    login_client, bureau, technicien, technicien_b
):
    group = chat_services.create_group(actor=bureau, name="Equipe Gestes", members=[technicien])
    office = login_client(bureau)
    response = office.post(
        reverse("chat:members", args=[group.pk]), {"action": "add", "members": [technicien_b.pk]}
    )
    assert response.status_code in (200, 302)
    assert Membership.objects.filter(group=group, user=technicien_b).exists()
    chat_services.remove_member(group, actor=bureau, user=technicien_b)
    assert not Membership.objects.filter(group=group, user=technicien_b).exists()
    removed = login_client(technicien_b)
    assert removed.get(reverse("chat:conversation", args=[group.pk])).status_code == 403


# (4) « Employés », « Congés » et groupe « Employés » de la recherche : mêmes résultats -------


def test_4_staff_pages_list_every_employee(
    login_client, direction, bureau, technicien, technicien_b
):
    office = login_client(bureau)
    employees = office.get(reverse("staff:list")).content.decode()
    leave = office.get(reverse("staff:leave")).content.decode()
    for name in STAFF_NAMES:
        assert name in employees and name in leave
    for user in (direction, bureau, technicien, technicien_b):
        assert Employee.objects.filter(user=user).exists()
        assert office.get(reverse("staff:detail", args=[user.pk])).status_code == 200
    found = EmployeeSearch().search(bureau, "Terrain")
    assert found is not None and [hit.title for hit in found.hits] == ["Tom Terrain"]


# (5) Planning de la semaine : lignes des techniciens inchangées --------------------------------


def test_5_week_rows_of_the_technicians_are_unchanged(bureau, technicien, technicien_b):
    day = make.workday()
    monday = day - timedelta(days=day.weekday())
    site = make.worksite(bureau, name="Chantier Planning")
    make.step(site, bureau, label="Carrelage", start=day, team=[technicien])
    week = planning.office_week(monday, today=day)
    assert [row.worker.username for row in week.rows] == ["technicien.b.test", "technicien.test"]
    bars = {row.worker.username: row.bars for row in week.rows}
    assert bars["technicien.test"] and not bars["technicien.b.test"]


# (6) 404 du bureau et du terrain sur une adresse inconnue et sur un objet absent ---------------


@pytest.mark.parametrize(
    ("who", "intervention"), [("bureau", "interventions:detail"), ("technicien", "field:detail")]
)
def test_6_unknown_address_and_missing_object_are_404(request, login_client, who, intervention):
    client = login_client(request.getfixturevalue(who))
    for url in (
        "/adresse-inventee-f11/",
        reverse("worksites:detail", args=["CH-2099-999"]),
        reverse(intervention, args=["2099-9999"]),
        reverse("chat:conversation", args=[999999]),
    ):
        assert client.get(url).status_code == 404, url


# (7) Liste des groupes et membres d'un groupe inchangés pour le personnel ---------------------


def test_7_groups_and_members_are_unchanged_for_the_staff(
    login_client, direction, bureau, technicien
):
    group = chat_services.create_group(actor=bureau, name="Equipe Membres", members=[technicien])
    members_url = reverse("chat:members", args=[group.pk])
    for user in (bureau, technicien):
        client = login_client(user)
        assert "Equipe Membres" in client.get(reverse("chat:groups")).content.decode()
    manager_page = pages.as_read(login_client(bureau).get(members_url).content.decode())
    assert "Tom Terrain" in manager_page and "Technicien · ajouté par" in manager_page
    assert "Retirer" in manager_page and "Ajouter des membres" in manager_page
    member_page = login_client(technicien).get(members_url).content.decode()
    assert "Basile Bureau" in member_page and "Retirer" not in member_page
    assert login_client(direction).get(members_url).status_code == 200
