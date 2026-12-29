"""Documents d'un employé (lot L6, spec 010, US8, FR-027 à FR-031, D-422).

Contrat, permis, attestation, certificat de formation : la Direction range et retire, la
personne ouvre les siens, et personne d'autre n'en sait rien, pas même qu'ils existent. Les
essais négatifs couvrent chaque autre rôle, chaque adresse et chaque liste de l'application.
Fichiers fictifs seulement.
"""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core import search
from apps.core.models import AuditEntry
from apps.staff import documents
from apps.staff.forms import DocumentForm
from apps.staff.models import DOCUMENT_MAX_SIZE, PAPER_KINDS, DocumentKind, EmployeeDocument
from tests import factories, files

pytestmark = pytest.mark.django_db

# Mot qui ne se trouve nulle part ailleurs : il ne doit paraître dans aucune autre page.
TRAP = "Sentinelle"
FILE_NAME = f"{TRAP} contrat.pdf"


@pytest.fixture
def document(direction, technicien) -> EmployeeDocument:
    """Un contrat fictif de Tom Terrain, rangé par la Direction."""
    return documents.add(technicien, kind="contrat", uploaded=files.pdf(FILE_NAME), actor=direction)


def _page(response) -> str:
    return response.content.decode().replace("&#x27;", "'")


def _direction_urls(document) -> list[str]:
    person = document.employee_id
    return [
        reverse("staff:documents", args=[person]),
        reverse("staff:document_file", args=[person, document.pk]),
        reverse("staff:document_remove", args=[person, document.pk]),
    ]


def test_an_empty_list_is_the_common_card(login_client, direction, technicien):
    """D-F9, D-606 : la carte des listes vides, des deux côtés, avant le premier document."""
    card = '<div class="card empty-state"><span class="row-icon i-file" aria-hidden="true"></span>'
    theirs = reverse("staff:documents", args=[technicien.pk])
    mine = reverse("staff:my_documents")
    office, field = login_client(direction), login_client(technicien)
    assert f"{card}<p>Aucun document pour le moment.</p></div>" in _page(office.get(theirs))
    assert f"{card}<p>Aucun document pour le moment&nbsp;: contrat" in _page(field.get(mine))
    documents.add(technicien, kind="contrat", uploaded=files.pdf(FILE_NAME), actor=direction)
    assert "empty-state" not in _page(office.get(theirs)) + _page(field.get(mine))


# La Direction range, ouvre et retire --------------------------------------------------------------


@pytest.mark.parametrize("kind", dict(PAPER_KINDS))
def test_the_direction_adds_every_kind(login_client, direction, technicien, kind):
    client = login_client(direction)
    url = reverse("staff:documents", args=[technicien.pk])
    response = client.post(url, {"kind": kind, "file": files.pdf("papier.pdf")}, follow=True)
    assert response.redirect_chain == [(url, 302)]
    page = _page(response)
    assert "Document ajouté." in page
    document = EmployeeDocument.objects.get()
    assert (document.employee, document.kind, document.uploaded_by) == (technicien, kind, direction)
    assert f'<span class="doc-row-title">{DocumentKind(kind).label}</span>' in page
    assert "papier.pdf</span>" in page and "par Dana Direction" in page
    assert "Documents rangés (1)" in page
    # Nom aléatoire dans son propre dossier : ni le nom d'origine, ni celui de la personne.
    assert document.file.name.startswith("staff-documents/")
    assert "papier" not in document.file.name


@pytest.mark.parametrize(
    ("upload", "content_type"),
    [
        (lambda: files.pdf("a.pdf"), "application/pdf"),
        (lambda: files.image("a.png", "PNG"), "image/png"),
        (lambda: files.image("a.jpg", "JPEG"), "image/jpeg"),
        (lambda: files.image("a.webp", "WEBP"), "image/webp"),
    ],
)
def test_a_document_is_served_as_stored_and_never_cached(
    login_client, direction, technicien, upload, content_type
):
    documents.add(technicien, kind="permis", uploaded=upload(), actor=direction)
    document = EmployeeDocument.objects.get()
    for user, url in (
        (direction, reverse("staff:document_file", args=[technicien.pk, document.pk])),
        (technicien, reverse("staff:my_document_file", args=[document.pk])),
    ):
        response = login_client(user).get(url)
        assert response.status_code == 200
        assert response["Content-Type"] == content_type
        assert response["Cache-Control"] == "no-store"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert response["Content-Disposition"].startswith('inline; filename="a.')
        assert len(b"".join(response.streaming_content)) == document.size


def test_the_page_says_no_health_document_just_above_its_button(
    login_client, direction, technicien
):
    page = _page(login_client(direction).get(reverse("staff:documents", args=[technicien.pk])))
    sentence = page.index("Pas de certificat médical ni de document de santé.")
    button = page.index("Ajouter le document</button>")
    assert sentence < button
    assert "<input" not in page[sentence:button] and "<label" not in page[sentence:button]
    # Aucune sorte ne correspond à un document de santé ; la fiche de salaire a sa page (D-864).
    papers = {"Contrat", "Permis", "Attestation", "Certificat de formation"}
    assert {label for _, label in DocumentForm.base_fields["kind"].choices} == papers
    assert set(DocumentKind.labels) == papers | {"Fiche de salaire"}


def test_the_removal_asks_first_then_erases_the_row_and_the_file(
    login_client, direction, technicien, document, django_capture_on_commit_callbacks
):
    client = login_client(direction)
    url = reverse("staff:document_remove", args=[technicien.pk, document.pk])
    page = _page(client.get(url))
    assert "Retirer ce document ?" in page and FILE_NAME in page
    assert "Il ne pourra pas être récupéré." in page
    assert '<button type="submit" class="danger">Retirer le document</button>' in page
    assert f'href="{reverse("staff:documents", args=[technicien.pk])}">Annuler</a>' in page
    assert EmployeeDocument.objects.count() == 1
    assert default_storage.exists(document.file.name)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(url)
    assert response.url == reverse("staff:documents", args=[technicien.pk])
    assert not EmployeeDocument.objects.exists()
    assert not default_storage.exists(document.file.name)
    # Deux retraits en même temps : le second ne trouve plus rien et le dit.
    again = client.post(url, follow=True)
    assert "Ce document était déjà retiré." in _page(again)
    assert AuditEntry.objects.filter(action="employee_document.remove").count() == 1


def test_the_file_stays_when_the_removal_does_not_go_through(
    direction, technicien, document, django_capture_on_commit_callbacks
):
    """Le fichier n'est effacé qu'une fois le retrait enregistré."""
    with (
        django_capture_on_commit_callbacks(execute=True),
        pytest.raises(RuntimeError),
        transaction.atomic(),
    ):
        documents.remove(technicien, document.pk, actor=direction)
        raise RuntimeError("transaction annulée")
    assert EmployeeDocument.objects.filter(pk=document.pk).exists()
    assert default_storage.exists(document.file.name)


def test_a_file_that_cannot_be_erased_is_logged_without_its_real_name(
    monkeypatch, caplog, direction, technicien, document, django_capture_on_commit_callbacks
):
    def refuse(storage, name):
        raise OSError("disque en lecture seule")

    monkeypatch.setattr(FileSystemStorage, "delete", refuse)
    with django_capture_on_commit_callbacks(execute=True):
        assert documents.remove(technicien, document.pk, actor=direction) is True
    assert "fichier non effacé" in caplog.text
    assert TRAP not in caplog.text


# Fichiers refusés ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (lambda: files.pdf("vide.pdf", b""), "est vide"),
        (
            lambda: files.pdf("programme.pdf", b"MZ\x90\x00 pas un document"),
            "n'est ni un PDF ni une image",
        ),
        (lambda: files.image("photo.pdf", "PNG"), "ne correspond pas à son contenu"),
        (
            lambda: SimpleUploadedFile("page.html", b"<script>alert(1)</script>"),
            "n'est ni un PDF ni une image",
        ),
        (files.big_pdf, "dépasse 20 Mo"),
    ],
)
def test_a_refused_file_is_explained_and_leaves_nothing(
    login_client, direction, technicien, media, upload, message
):
    response = login_client(direction).post(
        reverse("staff:documents", args=[technicien.pk]), {"kind": "contrat", "file": upload()}
    )
    assert response.status_code == 200
    page = _page(response)
    assert message in page
    assert "Le document n'est pas enregistré" in page
    assert not EmployeeDocument.objects.exists()
    assert files.stored_files(media) == []
    assert not AuditEntry.objects.filter(action__startswith="employee_document").exists()


def test_a_missing_choice_is_explained(login_client, direction, technicien):
    client = login_client(direction)
    url = reverse("staff:documents", args=[technicien.pk])
    page = _page(client.post(url, {}))
    assert "Choisissez la sorte du document." in page and "Choisissez un fichier." in page
    page = _page(client.post(url, {"kind": "certificat_medical", "file": files.pdf()}))
    assert "Le document n'est pas enregistré" in page
    assert not EmployeeDocument.objects.exists()


def test_the_file_is_erased_when_its_row_cannot_be_saved(monkeypatch, direction, technicien, media):
    def fail(*args, **kwargs):
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(documents, "record", fail)
    with pytest.raises(RuntimeError):
        documents.add(technicien, kind="contrat", uploaded=files.pdf(), actor=direction)
    assert not EmployeeDocument.objects.exists()
    assert files.stored_files(media) == []


def test_a_missing_file_is_not_found_and_not_logged_as_opened(login_client, technicien, document):
    default_storage.delete(document.file.name)
    url = reverse("staff:my_document_file", args=[document.pk])
    assert login_client(technicien).get(url).status_code == 404
    assert not AuditEntry.objects.filter(action="employee_document.open").exists()


def test_the_database_refuses_an_unknown_kind_type_or_size(direction, technicien, document):
    for change in (
        {"kind": "medical"},
        {"content_type": "text/html"},
        {"size": 0},
        {"size": DOCUMENT_MAX_SIZE + 1},
    ):
        with transaction.atomic(), pytest.raises(IntegrityError):
            EmployeeDocument.objects.filter(pk=document.pk).update(**change)


# Droits : la Direction et la personne, personne d'autre (FR-028) ----------------------------------


@pytest.mark.parametrize("role", ["bureau", "technicien_b", "technicien"])
def test_only_the_direction_reaches_the_employee_pages(request, login_client, document, role):
    """Même la personne : elle passe par son profil, jamais par la fiche."""
    client = login_client(request.getfixturevalue(role))
    entries = AuditEntry.objects.count()
    for url in _direction_urls(document):
        for response in (client.get(url), client.post(url, {"kind": "permis"})):
            assert response.status_code == 403, url
            assert TRAP not in _page(response)
    assert EmployeeDocument.objects.get() == document
    assert AuditEntry.objects.count() == entries


def test_a_field_office_account_has_no_more_rights_than_the_office(
    login_client, make_user, document
):
    """Bureau « aussi intervenant » : les droits du Bureau, pas un de plus."""
    both = make_user("mixte.test", role="bureau", is_field_worker=True)
    client = login_client(both)
    for url in _direction_urls(document):
        assert client.get(url).status_code == 403, url
        assert client.post(url).status_code == 403, url
    assert TRAP not in _page(client.get(reverse("staff:my_documents")))
    assert client.get(reverse("staff:my_document_file", args=[document.pk])).status_code == 404


def test_a_subcontractor_reaches_nothing(login_client, direction, document):
    outside = factories.subcontractor(factories.company(direction))
    client = login_client(outside)
    mine = [reverse("staff:my_documents"), reverse("staff:my_document_file", args=[document.pk])]
    for url in _direction_urls(document) + mine:
        response = client.get(url)
        assert response.status_code == 403, url
        assert TRAP not in _page(response)
    assert "Mes documents" not in _page(client.get(reverse("accounts:profile")))


def test_without_a_session_every_address_leads_to_the_login(client, document):
    mine = [reverse("staff:my_documents"), reverse("staff:my_document_file", args=[document.pk])]
    for url in _direction_urls(document) + mine:
        response = client.get(url)
        assert response.status_code == 302, url
        assert response.url.startswith("/connexion/")


@pytest.mark.parametrize("role", ["direction", "bureau", "technicien_b"])
def test_nobody_opens_the_document_of_another_from_the_profile(
    request, login_client, document, role
):
    """« Mes documents » ne montre que les siens, même à la Direction (elle a la fiche)."""
    client = login_client(request.getfixturevalue(role))
    page = _page(client.get(reverse("staff:my_documents")))
    assert "Aucun document pour le moment" in page and TRAP not in page
    response = client.get(reverse("staff:my_document_file", args=[document.pk]))
    assert response.status_code == 404
    assert not AuditEntry.objects.filter(action="employee_document.open").exists()


def test_the_person_reads_hers_and_changes_nothing(login_client, technicien, document):
    client = login_client(technicien)
    profile = _page(client.get(reverse("accounts:profile")))
    assert f'href="{reverse("staff:my_documents")}">Mes documents</a>' in profile
    page = _page(client.get(reverse("staff:my_documents")))
    assert FILE_NAME in page and "Contrat" in page
    assert reverse("staff:my_document_file", args=[document.pk]) in page
    # En lecture : ni ajout, ni retrait, ni adresse de la fiche.
    assert "Retirer" not in page and 'type="file"' not in page
    assert "/employes/" not in page
    assert client.post(reverse("staff:my_documents")).status_code == 405


def test_the_address_of_one_employee_never_opens_the_document_of_another(
    login_client, direction, technicien_b, document
):
    client = login_client(direction)
    for name in ("staff:document_file", "staff:document_remove"):
        assert client.get(reverse(name, args=[technicien_b.pk, document.pk])).status_code == 404
    response = client.post(
        reverse("staff:document_remove", args=[technicien_b.pk, document.pk]), follow=True
    )
    assert "Ce document était déjà retiré." in _page(response)
    assert EmployeeDocument.objects.get() == document


def test_the_services_check_the_rights_themselves(bureau, technicien, document):
    """Le contrôle ne tient pas qu'aux vues : le Bureau ni la personne n'ajoutent ni ne retirent."""
    for actor in (bureau, technicien):
        with pytest.raises(PermissionDenied):
            documents.add(technicien, kind="permis", uploaded=files.pdf(), actor=actor)
        with pytest.raises(PermissionDenied):
            documents.remove(technicien, document.pk, actor=actor)
    with pytest.raises(ValidationError):
        documents.add(technicien, kind="medical", uploaded=files.pdf(), actor=document.uploaded_by)
    assert EmployeeDocument.objects.get() == document


# Nulle part ailleurs (FR-029) ---------------------------------------------------------------------


def test_the_card_shows_the_tab_to_the_direction_only(login_client, direction, bureau, document):
    url = reverse("staff:detail", args=[document.employee_id])
    link = reverse("staff:documents", args=[document.employee_id])
    page = _page(login_client(direction).get(url))
    assert f'<a class="staff-tile i-file" href="{link}">Documents</a>' in page
    page = _page(login_client(bureau).get(url))
    assert link not in page and "staff-tile i-file" not in page


@pytest.mark.parametrize("role", ["direction", "bureau", "technicien", "technicien_b"])
def test_no_other_page_ever_shows_an_employee_document(request, login_client, document, role):
    """Ni la recherche générale, ni la rubrique « Documents » (toutes ses vues), ni le tableau de
    bord et ses « Documents récents », ni les listes des employés et des congés."""
    user = request.getfixturevalue(role)
    client = login_client(user)
    pages = [
        reverse("home"),
        reverse("documents:list"),
        f"{reverse('documents:list')}?q={TRAP.lower()}",
        f"{reverse('documents:list')}?vue=tous",
    ]
    if role in ("direction", "bureau"):
        pages.append(f"{reverse('search')}?q={TRAP.lower()}")
        pages += [reverse("staff:list"), reverse("staff:leave"), reverse("notifications:list")]
        pages.append(reverse("staff:detail", args=[document.employee_id]))
    for url in pages:
        response = client.get(url)
        assert response.status_code == 200, url
        # La recherche recopie le mot cherché : seul le nom du fichier compte.
        assert FILE_NAME not in _page(response), url
        assert document.file.name not in _page(response), url
    for _, provider in search.providers():
        assert provider.search(user, TRAP.lower()) is None


def test_the_direction_opens_the_tab_of_a_deactivated_account(
    login_client, direction, technicien, document
):
    """Un employé parti garde ses documents le temps de la conservation (FR-032)."""
    technicien.is_active = False
    technicien.save()
    client = login_client(direction)
    page = _page(client.get(reverse("staff:documents", args=[technicien.pk])))
    assert FILE_NAME in page


# Journal (FR-030) ---------------------------------------------------------------------------------


def test_the_journal_says_who_and_what_never_the_file_name(
    login_client, direction, technicien, document
):
    b"".join(
        login_client(technicien)
        .get(reverse("staff:my_document_file", args=[document.pk]))
        .streaming_content
    )
    b"".join(
        login_client(direction)
        .get(reverse("staff:document_file", args=[technicien.pk, document.pk]))
        .streaming_content
    )
    login_client(direction).post(
        reverse("staff:document_remove", args=[technicien.pk, document.pk])
    )
    entries = AuditEntry.objects.filter(action__startswith="employee_document").order_by("pk")
    assert [(entry.action, entry.actor) for entry in entries] == [
        ("employee_document.add", direction),
        ("employee_document.open", technicien),
        ("employee_document.open", direction),
        ("employee_document.remove", direction),
    ]
    for entry in entries:
        assert (entry.object_type, entry.object_id) == ("employee_document", str(document.pk))
        assert entry.new_value == f"employee={technicien.pk} kind=contrat"
        assert (entry.field, entry.old_value) == ("", "")
