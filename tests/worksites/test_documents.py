"""Plans et documents (FR-040 à FR-042, TM-026) : le bureau les ajoute et choisit ; le terrain
n'ouvre que ceux visibles par l'équipe et sans prix, ni dans l'onglet ni par l'adresse."""

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.worksites import files
from apps.worksites.models import Document, DocumentKind
from tests import files as test_files
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def _add(site, actor, name, *, kind=DocumentKind.DOCUMENT, prices=False, visible=False):
    return files.add_document(
        site,
        test_files.pdf(name),
        actor=actor,
        kind=kind,
        label="",
        has_prices=prices,
        team_visible=visible,
    )


def _file_url(site, document):
    return reverse("worksites:document_file", args=[site.number, document.pk])


def test_office_adds_a_plan_shown_to_the_team(office, field, site):
    response = office.post(
        reverse("worksites:document_add", args=[site.number]),
        {"file": test_files.pdf("plan-sous-sol.pdf"), "kind": "plan", "team_visible": "on"},
    )
    assert response.status_code == 302
    document = Document.objects.get()
    assert (document.kind, document.team_visible, document.has_prices) == ("plan", True, False)
    assert document.file.name.startswith("chantiers/documents/")
    detail = reverse("worksites:detail", args=[site.number])
    assert "plan-sous-sol.pdf" in field.get(detail, {"onglet": "plans"}).content.decode()
    response = field.get(_file_url(site, document))
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert AuditEntry.objects.filter(action="worksite.document_add").count() == 1


def test_priced_and_visible_together_is_refused(office, site):
    response = office.post(
        reverse("worksites:document_add", args=[site.number]),
        {
            "file": test_files.pdf("devis.pdf"),
            "kind": "document",
            "has_prices": "on",
            "team_visible": "on",
        },
    )
    assert response.status_code == 200
    assert "jamais visible par l&#x27;équipe" in response.content.decode()
    assert not Document.objects.exists()


def test_team_never_reaches_a_priced_or_office_document(field, office, site, bureau):
    priced = _add(site, bureau, "devis-signe.pdf", prices=True)
    office_only = _add(site, bureau, "notes-bureau.pdf")
    shown = _add(site, bureau, "schema.pdf", visible=True)
    detail = reverse("worksites:detail", args=[site.number])
    page = field.get(detail, {"onglet": "documents"}).content.decode()
    assert "schema.pdf" in page
    pages.assert_absent(
        page, ("devis-signe.pdf", "notes-bureau.pdf", "Contient des prix", "Bureau seulement")
    )
    assert "Documents (1)" in field.get(detail).content.decode()
    for hidden in (priced, office_only):
        assert field.get(_file_url(site, hidden)).status_code == 404
        assert office.get(_file_url(site, hidden)).status_code == 200
    assert field.get(_file_url(site, shown)).status_code == 200
    page = office.get(detail, {"onglet": "documents"}).content.decode()
    assert "Contient des prix" in page and "Bureau seulement" in page


def test_a_priced_document_cannot_be_shared_afterwards(office, site, bureau):
    priced = _add(site, bureau, "devis.pdf", prices=True)
    url = reverse("worksites:document_edit", args=[site.number, priced.pk])
    response = office.post(url, {"kind": "document", "has_prices": "on", "team_visible": "on"})
    assert response.status_code == 200
    priced.refresh_from_db()
    assert priced.team_visible is False
    response = office.post(url, {"kind": "plan", "label": "Devis signé", "has_prices": "on"})
    assert response.status_code == 302
    entries = AuditEntry.objects.filter(action="worksite.document_update").order_by("field")
    assert [entry.field for entry in entries] == ["kind", "label"]


def test_removed_document_is_gone_for_everyone(office, field, site, bureau):
    shown = _add(site, bureau, "schema.pdf", visible=True)
    response = office.post(reverse("worksites:document_remove", args=[site.number, shown.pk]))
    assert response.status_code == 302
    shown.refresh_from_db()
    assert shown.removed_at is not None  # la trace reste (B-77)
    assert field.get(_file_url(site, shown)).status_code == 404
    assert office.get(_file_url(site, shown)).status_code == 404
    assert AuditEntry.objects.filter(action="worksite.document_remove").count() == 1


def test_removing_a_plan_or_a_document_asks_first(office, site, bureau):
    """Le retrait efface le fichier : un toucher ouvre d'abord une page de confirmation (D-376),
    et « Modifier » et « Retirer » restent côte à côte, dans un même bloc."""
    plan = _add(site, bureau, "schema.pdf", kind=DocumentKind.PLAN, visible=True)
    url = reverse("worksites:document_remove", args=[site.number, plan.pk])
    detail = reverse("worksites:detail", args=[site.number])
    tab = office.get(detail, {"onglet": "plans"}).content.decode()
    assert f'<a class="button secondary i-trash" href="{url}">Retirer' in tab
    assert '<div class="ws-doc-actions">' in tab and '<p class="ws-doc-actions">' not in tab
    assert 'class="ws-inline-form"' not in tab
    page = office.get(url).content.decode()
    assert f"Retirer « {plan.title} » ?" in page
    assert "Le plan n'apparaîtra plus dans le chantier et son fichier sera effacé." in page
    assert '<form method="post" class="request-form">' in page and "Retirer le plan" in page
    assert f'href="{detail}?onglet=plans">Annuler' in page
    plan.refresh_from_db()
    assert plan.removed_at is None
    response = office.post(url)
    assert response.status_code == 302 and response.url == f"{detail}?onglet=plans"
    plan.refresh_from_db()
    assert plan.removed_at is not None


def test_technician_cannot_change_documents(field, site, bureau):
    shown = _add(site, bureau, "schema.pdf", visible=True)
    for name in ("worksites:document_edit", "worksites:document_remove"):
        url = reverse(name, args=[site.number, shown.pk])
        assert field.get(url).status_code == 403
        assert field.post(url, {"kind": "document"}).status_code == 403
    shown.refresh_from_db()
    assert shown.removed_at is None and shown.team_visible


def test_a_document_belongs_to_its_worksite(office, site, bureau):
    other = make.worksite(bureau, name="Autre chantier")
    document = _add(other, bureau, "plan.pdf")
    assert office.get(_file_url(site, document)).status_code == 404


def test_a_fake_pdf_is_refused(office, site):
    response = office.post(
        reverse("worksites:document_add", args=[site.number]),
        {"file": test_files.pdf("faux.pdf", content=b"<html>pas un pdf</html>"), "kind": "plan"},
    )
    assert response.status_code == 200
    assert not Document.objects.exists()
