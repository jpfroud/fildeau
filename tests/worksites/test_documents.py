"""Plans et documents (FR-040 à FR-042, TM-026) : le bureau les ajoute et choisit ; le terrain
n'ouvre que ceux visibles par l'équipe et sans prix, ni dans l'onglet ni par l'adresse."""

from pathlib import Path

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import files, services
from apps.worksites.models import Document, DocumentKind, Worksite
from tests import factories, pages
from tests import files as test_files
from tests.subcontractors.conftest import activate_two_factor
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
        {"uploads": test_files.pdf("plan-sous-sol.pdf"), "is_plan": "on", "visibility": "equipe"},
    )
    assert response.status_code == 302
    document = Document.objects.get()
    assert (document.kind, document.team_visible, document.has_prices) == ("plan", True, False)
    assert document.file.name.startswith("chantiers/documents/")
    detail = reverse("worksites:detail", args=[site.number])
    tab = field.get(detail, {"onglet": "plans"}).content.decode()
    assert "plan-sous-sol.pdf" in tab
    # Un plan s'ouvre à part : le chantier garde son retour (T2c-3).
    assert f'href="{_file_url(site, document)}" target="_blank" rel="noopener"' in tab
    response = field.get(_file_url(site, document))
    assert response.status_code == 200
    # Servi par plages, comme une vidéo (D-694) : jamais gardé ni transformé en chemin.
    assert response["Cache-Control"] == "no-store, no-transform"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert AuditEntry.objects.filter(action="worksite.document_add").count() == 1


def test_priced_and_visible_together_is_refused(office, site):
    response = office.post(
        reverse("worksites:document_add", args=[site.number]),
        {
            "uploads": test_files.pdf("devis.pdf"),
            "has_prices": "on",
            "visibility": "equipe",
        },
    )
    assert response.status_code == 200
    assert "Un document qui contient des prix reste au bureau" in response.content.decode()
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
    assert "doc-price-mark" in page and "Bureau seulement" in page


def test_each_line_says_who_sent_the_document(
    office, field, login_client, site, bureau, technicien
):
    """R34-3 : la date puis l'auteur, comme la rubrique « Documents » ; un sous-traitant avec son
    entreprise, comme sous ses photos. Les mêmes mots pour chacun."""
    person = factories.subcontractor(factories.company(bureau, name="Carrelage Exemple"))
    activate_two_factor(person)
    step = make.step(site, bureau, label="Colonnes", team=[technicien, person])
    _add(site, bureau, "consignes.pdf", visible=True)
    for author, name in ((technicien, "bon.pdf"), (person, "faience.pdf")):
        files.add_team_document(site, test_files.pdf(name), actor=author, step=step, label="")
    day = f"{timezone.localdate():%d.%m.%Y}"
    url = reverse("worksites:detail", args=[site.number])
    for client in (office, field, login_client(person)):
        page = pages.as_read(client.get(url, {"onglet": "documents"}).content.decode())
        for title, who in (
            ("consignes.pdf", bureau.display_name),
            ("bon.pdf", technicien.display_name),
            ("faience.pdf", f"{person.display_name} (Carrelage Exemple)"),
        ):
            line = page[page.index(title) :]
            assert f"{day} · {who}" in line[: line.index("</a>")]


def test_a_file_name_stays_whole_and_a_title_wraps_as_text(office, site, bureau):
    """« photo- » puis « facade.pdf » sur deux lignes : un nom de fichier reste sur la sienne
    (``file_name``), titre ou nom d'origine ; un titre écrit à la main passe à la ligne."""
    _add(site, bureau, "photo-facade.pdf")
    titled = _add(site, bureau, "plan-masse-v2.pdf")
    files.update_document(titled, actor=bureau, label="Plan-masse du rez")
    url = reverse("worksites:detail", args=[site.number])
    page = office.get(url, {"onglet": "documents"}).content.decode()
    assert '<span class="ws-doc-title"><span class="file-name" title="photo-facade.pdf">' in page
    assert '<span class="ws-doc-title">Plan-masse du rez</span>' in page
    assert page.count('<span class="file-name" title="plan-masse-v2.pdf">') == 1


def test_a_priced_document_cannot_be_shared_afterwards(office, site, bureau):
    priced = _add(site, bureau, "devis.pdf", prices=True)
    url = reverse("worksites:document_edit", args=[site.number, priced.pk])
    response = office.post(url, {"has_prices": "on", "visibility": "equipe"})
    assert response.status_code == 200
    priced.refresh_from_db()
    assert priced.team_visible is False
    data = {"is_plan": "on", "label": "Devis signé", "has_prices": "on", "visibility": "bureau"}
    response = office.post(url, data)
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
    dans une carte comme les autres, « Annuler » sous le bouton rouge (D-614) ; « Modifier » et
    « Retirer » restent côte à côte, dans un même bloc."""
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
    assert '<form method="post" class="stack card">' in page and "Retirer le plan" in page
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
        {
            "uploads": test_files.pdf("faux.pdf", content=b"<html>pas un pdf</html>"),
            "is_plan": "on",
        },
    )
    assert response.status_code == 200
    assert not Document.objects.exists()


def _order(page: str, names: list[str]) -> list[int]:
    return [page.index(f'name="{name}"') for name in names]


def test_both_add_forms_ask_the_same_things_in_the_same_order(office, site):
    """C-G11, point 2 de f4 dans « décidé contre fait » : fichiers, plan ou document, titre,
    contient des prix, qui le voit, avec les mêmes mots ; le chantier garde son rangement et la
    rubrique son « Rattaché à » (D-538). La case des prix impose « Bureau seulement » (field.js)."""
    on_site = office.get(reverse("worksites:document_add", args=[site.number])).content.decode()
    in_rubric = office.get(reverse("documents:add")).content.decode()
    positions = _order(on_site, ["uploads", "is_plan", "label", "has_prices", "visibility"])
    assert positions == sorted(positions)
    positions = _order(in_rubric, ["fichiers", "rattachement", "plan", "libelle", "prix"])
    assert positions == sorted(positions) and positions[-1] < in_rubric.index('name="visibilite"')
    for page, group in ((on_site, "visibility"), (in_rubric, "visibilite")):
        for words in ("Choisir des fichiers", "C&#x27;est un plan", "Titre", "Contient des prix"):
            assert words in page, words
        assert "Bureau seulement" in page and "Montré à l&#x27;équipe" in page
        assert "Un document qui contient des prix reste au bureau." in page
        assert f'data-office-only="{group}"' in page
        # Les mêmes fichiers des deux côtés, en une ligne (D-409, D-694).
        assert "PDF, photo, tableur : 20 Mo ; vidéo : 50 Mo." in page  # R52-3
    assert "Classer dans" not in on_site


def test_several_files_are_added_at_once_or_not_at_all(office, site):
    url = reverse("worksites:document_add", args=[site.number])
    two = [test_files.pdf("plan-a.pdf"), test_files.pdf("plan-b.pdf")]
    response = office.post(
        url, {"uploads": two, "is_plan": "on", "visibility": "bureau"}, follow=True
    )
    assert "2 plans ajoutés." in response.content.decode()
    assert sorted(Document.objects.values_list("original_name", "kind")) == [
        ("plan-a.pdf", "plan"),
        ("plan-b.pdf", "plan"),
    ]
    fake = test_files.pdf("faux.pdf", content=b"<html>pas un pdf</html>")
    response = office.post(
        url, {"uploads": [test_files.pdf("bon.pdf"), fake], "visibility": "bureau"}
    )
    assert response.status_code == 200 and Document.objects.count() == 2
    titled = [test_files.pdf("c.pdf"), test_files.pdf("d.pdf")]
    response = office.post(
        url, {"uploads": titled, "label": "Un seul titre", "visibility": "bureau"}
    )
    assert response.status_code == 200 and Document.objects.count() == 2
    assert "Un titre se donne à un seul fichier" in response.content.decode()


SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"


def test_a_plan_has_the_plan_icon_and_each_file_its_arrow(office, bureau):
    """T-A33 (f4 2, n° 2 de « trois petits restes ») : sur l'onglet « Plans », l'icône de plan
    au lieu de celle d'un fichier ; chaque fichier ouvert d'un lien a sa flèche. Une seule icône
    et une seule couleur par sorte (D-615) : le rond de la rubrique « Documents », tel quel."""
    site = make.worksite(bureau)
    _add(site, bureau, "plan-rez.pdf", kind=DocumentKind.PLAN)
    _add(site, bureau, "devis-fictif.pdf")
    detail = reverse("worksites:detail", args=[site.number])
    plans = office.get(detail, {"onglet": "plans"}).content.decode()
    documents = office.get(detail, {"onglet": "documents"}).content.decode()
    rubric = office.get(reverse("documents:list")).content.decode()
    plan = '<span class="doc-tile doc-tile--plan i-plan" aria-hidden="true"></span>'
    document = '<span class="doc-tile doc-tile--document i-file" aria-hidden="true"></span>'
    assert plan in plans and document not in plans
    assert document in documents and plan not in documents
    assert plan in rubric and document in rubric
    css = SITE_CSS.read_text(encoding="utf-8")
    assert ".ws-doc-link::after {" in css
    assert "var(--chevron)" in css.split(".ws-doc-link::after {", 1)[1].split("}", 1)[0]


def test_the_documents_filter_says_where_a_file_is_filed(office):
    """T-A16 (f4 2, n° 1) : le premier choix des filtres s'appelle « Classé dans »."""
    page = office.get(reverse("documents:list")).content.decode()
    assert '<label for="id_rattachement">Classé dans</label>' in page


def test_a_page_opened_before_the_update_still_adds_and_edits(office, bureau):
    """D-071 (revue GStack du lot f4) : une page « Ajouter » ou « Modifier » ouverte avant le
    déploiement envoie les anciens noms (`file`, `kind`, `team_visible`) ; rien n'est refusé, le
    fichier est rangé et un plan reste un plan."""
    site = make.worksite(bureau)
    add = reverse("worksites:document_add", args=[site.number])
    old_add = {"file": test_files.pdf("ancien-plan.pdf"), "kind": "plan", "team_visible": "on"}
    assert office.post(add, {**old_add, "label": ""}).status_code == 302
    document = Document.objects.get(worksite=site)
    assert document.kind == DocumentKind.PLAN and document.team_visible
    edit = reverse("worksites:document_edit", args=[site.number, document.pk])
    assert office.post(edit, {"kind": "plan", "label": "Plan du rez"}).status_code == 302
    document.refresh_from_db()
    assert (document.kind, document.title, document.team_visible) == (
        DocumentKind.PLAN,
        "Plan du rez",
        False,
    )


def test_a_refusal_under_the_lock_erases_every_written_file(bureau, media):
    """Revue GStack du lot f4 : annulé entre la lecture et le verrou (l'objet en main le croit
    encore ouvert), le chantier refuse deux PDF valides déjà écrits ; les deux fichiers sont
    effacés et aucun document n'est créé."""
    site = make.worksite(bureau)
    services.cancel(Worksite.objects.get(pk=site.pk), actor=bureau)
    pdfs = [test_files.pdf("a.pdf"), test_files.pdf("b.pdf")]
    with pytest.raises(ValidationError, match=files.CANCELLED):
        files.add_documents(
            site,
            pdfs,
            actor=bureau,
            kind=DocumentKind.DOCUMENT,
            label="",
            has_prices=False,
            team_visible=False,
        )
    assert not Document.objects.exists()
    assert test_files.stored_files(media) == []
