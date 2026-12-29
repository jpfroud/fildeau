"""Fiches de salaire (spec 010, US11, FR-043 à FR-046, D-864).

Le Bureau et la Direction les déposent, les ouvrent et les retirent ; la personne lit les
siennes dans « Profil ». Les autres documents d'un employé restent inconnus du Bureau (D-422) :
aucune adresse des fiches de salaire ne les ouvre, ni l'inverse. Fichiers fictifs seulement.
"""

from datetime import UTC, date, datetime

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from apps.core.models import AuditEntry
from apps.staff import documents, purge
from apps.staff.forms import payslip_months
from apps.staff.models import DOCUMENT_MAX_SIZE, Employee, EmployeeDocument
from tests import factories, files

pytestmark = pytest.mark.django_db

TRAP = "Sentinelle"
FILE_NAME = f"{TRAP} salaire.pdf"
CONTRACT = f"{TRAP} contrat.pdf"
MONTH = date(2026, 11, 1)


def _page(response) -> str:
    return response.content.decode().replace("&#x27;", "'")


def _add(user, actor, month=MONTH, name=FILE_NAME) -> EmployeeDocument:
    return documents.add_payslip(user, month=month, uploaded=files.pdf(name), actor=actor)


@pytest.fixture
def payslip(bureau, technicien) -> EmployeeDocument:
    """Une fiche fictive de Tom Terrain, déposée par le Bureau."""
    return _add(technicien, bureau)


@pytest.fixture
def contract(direction, technicien) -> EmployeeDocument:
    return documents.add(technicien, kind="contrat", uploaded=files.pdf(CONTRACT), actor=direction)


def _office_urls(payslip) -> list[str]:
    person = payslip.employee_id
    return [
        reverse("staff:payslips", args=[person]),
        reverse("staff:payslip_file", args=[person, payslip.pk]),
        reverse("staff:payslip_remove", args=[person, payslip.pk]),
    ]


def _my_urls(payslip) -> list[str]:
    return [reverse("staff:my_payslips"), reverse("staff:my_payslip_file", args=[payslip.pk])]


# Le bureau dépose, ouvre et retire ---------------------------------------------------------------


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_office_deposits_a_payslip(request, login_client, technicien, role):
    actor = request.getfixturevalue(role)
    client = login_client(actor)
    url = reverse("staff:payslips", args=[technicien.pk])
    page = _page(client.get(url))
    today = timezone.localdate()
    assert "Aucune fiche de salaire pour le moment." in page
    assert f'<option value="{today:%Y-%m}" selected>' in page
    data = {"month": f"{today:%Y-%m}", "file": files.pdf("papier.pdf")}
    response = client.post(url, data, follow=True)
    assert response.redirect_chain == [(url, 302)]
    page = _page(response)
    assert "Fiche de salaire ajoutée" in page and "Il y a maintenant" not in page
    assert "Fiches déposées (1)" in page and "papier.pdf</span>" in page
    row = EmployeeDocument.objects.get()
    assert (row.employee, row.kind, row.period) == (technicien, "salaire", today.replace(day=1))
    assert row.uploaded_by == actor
    assert row.file.name.startswith("staff-documents/") and "papier" not in row.file.name


def test_the_list_starts_with_the_latest_month(login_client, bureau, technicien):
    """Le mois compte, pas le jour du dépôt."""
    for month in (date(2026, 10, 1), date(2026, 12, 1), date(2025, 12, 1), MONTH):
        _add(technicien, bureau, month)
    page = _page(login_client(bureau).get(reverse("staff:payslips", args=[technicien.pk])))
    labels = ["Décembre 2026", "Novembre 2026", "Octobre 2026", "Décembre 2025"]
    places = [page.index(f'<span class="doc-row-title">{label}</span>') for label in labels]
    assert places == sorted(places)


def test_a_second_payslip_of_the_month_is_said_and_accepted(login_client, bureau, technicien):
    """13e salaire : deux fiches le même mois."""
    today = timezone.localdate()
    _add(technicien, bureau, today)
    response = login_client(bureau).post(
        reverse("staff:payslips", args=[technicien.pk]),
        {"month": f"{today:%Y-%m}", "file": files.pdf()},
        follow=True,
    )
    assert "Il y a maintenant 2 fiches pour" in _page(response)
    assert documents.payslips_of(technicien).count() == 2


def test_the_months_offered_go_back_three_years():
    months = payslip_months(date(2026, 1, 31))
    assert months[:2] == [("2026-01", "Janvier 2026"), ("2025-12", "Décembre 2025")]
    assert (len(months), months[-1]) == (36, ("2023-02", "Février 2023"))


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_removal_asks_first_then_erases_the_row_and_the_file(
    request, login_client, technicien, payslip, role, django_capture_on_commit_callbacks
):
    client = login_client(request.getfixturevalue(role))
    listing, _, url = _office_urls(payslip)
    page = _page(client.get(url))
    assert "Retirer cette fiche de salaire ?" in page
    assert "Novembre 2026" in page and FILE_NAME in page
    assert "Il ne pourra pas être récupéré." in page
    assert EmployeeDocument.objects.count() == 1
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(url).url == listing
    assert not EmployeeDocument.objects.exists()
    assert not default_storage.exists(payslip.file.name)
    assert "Cette fiche de salaire était déjà retirée." in _page(client.post(url, follow=True))


# Envois refusés ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (lambda: files.image("fiche.png", "PNG"), "se dépose en PDF"),
        (lambda: files.pdf("fiche.pdf", b"MZ\x90\x00 pas un document"), "se dépose en PDF"),
        (lambda: files.image("fiche.pdf", "PNG"), "ne correspond pas à son contenu"),
        (lambda: files.pdf("vide.pdf", b""), "est vide"),
        (files.big_pdf, "dépasse 20 Mo"),
    ],
)
def test_a_refused_file_is_explained_and_leaves_nothing(
    login_client, bureau, technicien, media, upload, message
):
    month = f"{timezone.localdate():%Y-%m}"
    response = login_client(bureau).post(
        reverse("staff:payslips", args=[technicien.pk]), {"month": month, "file": upload()}
    )
    assert response.status_code == 200
    page = _page(response)
    assert message in page and "La fiche de salaire n'est pas enregistrée" in page
    assert not EmployeeDocument.objects.exists()
    assert files.stored_files(media) == []
    assert not AuditEntry.objects.filter(action__startswith="employee_document").exists()


@pytest.mark.parametrize("month", ["", "2999-01", "1990-01", "décembre", "2026-13"])
def test_a_wrong_month_is_explained(login_client, bureau, technicien, month):
    response = login_client(bureau).post(
        reverse("staff:payslips", args=[technicien.pk]), {"month": month, "file": files.pdf()}
    )
    assert response.status_code == 200
    assert "Choisissez le mois." in _page(response) or "un mois de la liste" in _page(response)
    assert not EmployeeDocument.objects.exists()


def test_the_database_refuses_an_inconsistent_row(payslip, contract):
    for row, change in (
        (payslip, {"period": None}),
        (payslip, {"period": date(2026, 11, 2)}),
        (payslip, {"content_type": "image/png"}),
        (payslip, {"kind": "contrat"}),
        (payslip, {"size": DOCUMENT_MAX_SIZE + 1}),
        (contract, {"period": MONTH}),
        (contract, {"kind": "salaire"}),
    ):
        with transaction.atomic(), pytest.raises(IntegrityError):
            EmployeeDocument.objects.filter(pk=row.pk).update(**change)


# Droits ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["technicien", "technicien_b"])
def test_a_technician_never_reaches_the_office_pages(request, login_client, payslip, role):
    """Même la personne : elle passe par son profil."""
    client = login_client(request.getfixturevalue(role))
    entries = AuditEntry.objects.count()
    for url in _office_urls(payslip):
        for response in (client.get(url), client.post(url, {"month": "2026-11"})):
            assert response.status_code == 403, url
            assert TRAP not in _page(response)
    assert EmployeeDocument.objects.get() == payslip
    assert AuditEntry.objects.count() == entries


def test_a_subcontractor_reaches_nothing(login_client, direction, payslip):
    client = login_client(factories.subcontractor(factories.company(direction)))
    for url in _office_urls(payslip) + _my_urls(payslip):
        for response in (client.get(url), client.post(url)):
            assert response.status_code in (403, 405), url
            assert TRAP not in _page(response)
        assert client.get(url).status_code == 403, url
    assert "Mes fiches de salaire" not in _page(client.get(reverse("accounts:profile")))
    assert EmployeeDocument.objects.get() == payslip


def test_without_a_session_every_address_leads_to_the_login(client, payslip):
    for url in _office_urls(payslip) + _my_urls(payslip):
        response = client.get(url)
        assert response.status_code == 302 and response.url.startswith("/connexion/"), url


def test_the_person_reads_hers_and_changes_nothing(login_client, technicien, payslip, contract):
    client = login_client(technicien)
    mine, file_url = _my_urls(payslip)
    assert f'href="{mine}">Mes fiches de salaire</a>' in _page(
        client.get(reverse("accounts:profile"))
    )
    page = _page(client.get(mine))
    assert "Novembre 2026" in page and FILE_NAME in page and file_url in page
    assert CONTRACT not in page
    assert "Retirer" not in page and 'type="file"' not in page and "/employes/" not in page
    assert client.post(mine).status_code == 405
    assert client.post(file_url).status_code == 405


@pytest.mark.parametrize("role", ["direction", "bureau", "technicien_b"])
def test_nobody_opens_the_payslip_of_another_from_the_profile(request, login_client, payslip, role):
    client = login_client(request.getfixturevalue(role))
    mine, file_url = _my_urls(payslip)
    page = _page(client.get(mine))
    assert "Aucune fiche de salaire pour le moment" in page and TRAP not in page
    assert client.get(file_url).status_code == 404
    assert not AuditEntry.objects.filter(action="employee_document.open").exists()


def test_the_address_of_one_employee_never_opens_the_payslip_of_another(
    login_client, bureau, technicien_b, payslip
):
    client = login_client(bureau)
    for name in ("staff:payslip_file", "staff:payslip_remove"):
        assert client.get(reverse(name, args=[technicien_b.pk, payslip.pk])).status_code == 404
    client.post(reverse("staff:payslip_remove", args=[technicien_b.pk, payslip.pk]))
    assert EmployeeDocument.objects.get() == payslip


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_payslip_addresses_never_open_another_document(
    request, login_client, technicien, contract, role
):
    """D-422 tient : par les fiches de salaire, le Bureau n'apprend rien du contrat."""
    client = login_client(request.getfixturevalue(role))
    listing, file_url, remove_url = _office_urls(contract)
    page = _page(client.get(listing))
    assert "Fiches déposées (0)" in page and TRAP not in page
    assert client.get(file_url).status_code == 404
    assert client.get(remove_url).status_code == 404
    client.post(remove_url)
    assert EmployeeDocument.objects.get() == contract
    mine = login_client(technicien)
    assert mine.get(reverse("staff:my_payslip_file", args=[contract.pk])).status_code == 404


def test_the_document_addresses_never_open_a_payslip(login_client, direction, technicien, payslip):
    client = login_client(direction)
    person = technicien.pk
    page = _page(client.get(reverse("staff:documents", args=[person])))
    assert TRAP not in page and "Documents rangés (0)" in page and "Fiche de salaire" not in page
    for name in ("staff:document_file", "staff:document_remove"):
        assert client.get(reverse(name, args=[person, payslip.pk])).status_code == 404
    client.post(reverse("staff:document_remove", args=[person, payslip.pk]))
    client.post(reverse("staff:documents", args=[person]), {"kind": "salaire", "file": files.pdf()})
    assert EmployeeDocument.objects.get() == payslip
    mine = login_client(technicien)
    assert TRAP not in _page(mine.get(reverse("staff:my_documents")))
    assert mine.get(reverse("staff:my_document_file", args=[payslip.pk])).status_code == 404


def test_the_office_still_ignores_the_other_documents(login_client, bureau, contract):
    client = login_client(bureau)
    for name, args in (
        ("staff:documents", [contract.employee_id]),
        ("staff:document_file", [contract.employee_id, contract.pk]),
        ("staff:document_remove", [contract.employee_id, contract.pk]),
    ):
        assert client.get(reverse(name, args=args)).status_code == 403


def test_the_services_check_the_role_and_the_kind(
    bureau, direction, technicien, technicien_b, payslip, contract
):
    for actor in (technicien, technicien_b, None):
        with pytest.raises(PermissionDenied):
            _add(technicien, actor)
        with pytest.raises(PermissionDenied):
            documents.remove_payslip(technicien, payslip.pk, actor=actor)
    with pytest.raises(ValidationError):
        documents.add(technicien, kind="salaire", uploaded=files.pdf(), actor=direction)
    with pytest.raises(ValidationError):
        _add(technicien, bureau, date(2999, 1, 1))
    assert documents.remove_payslip(technicien, contract.pk, actor=bureau) is False
    assert documents.remove(technicien, payslip.pk, actor=direction) is False
    assert EmployeeDocument.objects.count() == 2


def test_only_the_direction_reads_the_payslips_of_a_closed_account(
    login_client, direction, bureau, technicien, payslip
):
    """Comme le reste de sa fiche : 404 pour le Bureau (revue R10)."""
    technicien.is_active = False
    technicien.save()
    office, boss = login_client(bureau), login_client(direction)
    for url in _office_urls(payslip):
        assert office.get(url).status_code == 404, url
        assert office.post(url).status_code in (404, 405), url
        assert boss.get(url).status_code == 200, url
    assert EmployeeDocument.objects.get() == payslip


# Tuile, fichier servi, journal, listes, conservation ----------------------------------------------


def test_the_card_shows_the_tile_to_the_office(login_client, direction, bureau, technicien):
    link = reverse("staff:payslips", args=[technicien.pk])
    tile = f'<a class="staff-tile i-receipt" href="{link}">Fiches de salaire</a>'
    for user, count in ((direction, 6), (bureau, 5)):
        page = _page(login_client(user).get(reverse("staff:detail", args=[technicien.pk])))
        assert tile in page
        assert page.count('class="staff-tile ') == count


def test_a_payslip_is_never_cached(login_client, direction, bureau, technicien, payslip):
    _, office_url, _ = _office_urls(payslip)
    for user, url in (
        (direction, office_url),
        (bureau, office_url),
        (technicien, _my_urls(payslip)[1]),
    ):
        response = login_client(user).get(url)
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert response["Cache-Control"] == "no-store"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert len(b"".join(response.streaming_content)) == payslip.size


def test_the_journal_says_the_month_never_the_file_name(login_client, bureau, technicien, payslip):
    b"".join(login_client(technicien).get(_my_urls(payslip)[1]).streaming_content)
    _, file_url, remove_url = _office_urls(payslip)
    client = login_client(bureau)
    b"".join(client.get(file_url).streaming_content)
    client.post(remove_url)
    entries = AuditEntry.objects.filter(action__startswith="employee_document").order_by("pk")
    assert [(entry.action, entry.actor) for entry in entries] == [
        ("employee_document.add", bureau),
        ("employee_document.open", technicien),
        ("employee_document.open", bureau),
        ("employee_document.remove", bureau),
    ]
    told = f"employee={technicien.pk} kind=salaire period=2026-11"
    assert {entry.new_value for entry in entries} == {told}


@pytest.mark.parametrize("role", ["direction", "bureau", "technicien", "technicien_b"])
def test_no_other_page_ever_shows_a_payslip(request, login_client, payslip, role):
    user = request.getfixturevalue(role)
    client = login_client(user)
    pages = [
        reverse("home"),
        reverse("documents:list"),
        f"{reverse('documents:list')}?q={TRAP.lower()}",
        f"{reverse('documents:list')}?vue=tous",
        reverse("staff:my_documents"),
    ]
    if role in ("direction", "bureau"):
        pages.append(f"{reverse('search')}?q={TRAP.lower()}")
        pages += [reverse("staff:list"), reverse("staff:detail", args=[payslip.employee_id])]
    for url in pages:
        response = client.get(url)
        assert response.status_code == 200, url
        assert FILE_NAME not in _page(response), url
        assert payslip.file.name not in _page(response), url
    for _, provider in search.providers():
        assert provider.search(user, TRAP.lower()) is None


def test_the_payslips_of_a_leaver_follow_the_chosen_duration(
    login_client, direction, technicien, payslip, django_capture_on_commit_callbacks
):
    """Même conservation que ses autres documents (FR-032), et sa page le dit."""
    page = _page(login_client(direction).get(reverse("staff:retention")))
    assert "fiches de salaire" in page
    technicien.is_active = False
    technicien.save()
    Employee.objects.filter(user=technicien).update(inactive_since=date(2026, 12, 1))
    added = datetime(2026, 11, 30, tzinfo=UTC)
    EmployeeDocument.objects.filter(pk=payslip.pk).update(uploaded_at=added)
    purge.save_retention(2, actor=direction)
    with django_capture_on_commit_callbacks(execute=True):
        purge.purge(date(2028, 11, 30))
    assert EmployeeDocument.objects.get() == payslip
    with django_capture_on_commit_callbacks(execute=True):
        assert "1 document(s)" in purge.purge(date(2028, 12, 2))
    assert not EmployeeDocument.objects.exists()
    assert not default_storage.exists(payslip.file.name)
