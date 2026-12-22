"""Document ajouté par l'équipe d'une étape (lot L5, rang 17, D-488, TM-102 ; spec 011, US10).

Depuis la tuile « Ajouter un document » de la fiche (s1-10), le terrain ajoute un document à
son chantier s'il est dans l'équipe d'une de ses étapes : contrôlé par le serveur, par la chaîne
des documents du bureau (taille, type reconnu sur le contenu, nom généré). Le document est rangé
dans « Documents », lié à l'étape, montré à l'équipe et jamais « Contient des prix » : le
serveur ignore toute valeur envoyée. Le bureau le cache, le reclasse ou le retire. Rien sur un
chantier annulé ou facturé. Données fictives.
"""

from datetime import UTC, datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import files, services
from apps.worksites.models import Document, DocumentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    moment = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: moment)


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def _send(site) -> str:
    return reverse("worksites:document_send", args=[site.number])


def _post(client, site, step, upload=None, **extra):
    data = {"step": step.pk, "label": "Relevé des compteurs", **extra}
    data["file"] = upload or test_files.pdf("releve.pdf")
    return client.post(_send(site), data)


def test_the_step_team_adds_a_document(field, bureau, technicien, site, step):
    page = field.get(_send(site)).content.decode()
    assert "Colonnes" in page and 'type="file"' in page
    assert "Contient des prix" not in page and "Visible par l" not in page
    response = _post(field, site, step)
    assert response.status_code == 302
    assert response["Location"].endswith("?onglet=documents")
    document = Document.objects.get()
    assert (document.kind, document.step, document.label) == (
        DocumentKind.DOCUMENT,
        step,
        "Relevé des compteurs",
    )
    assert (document.has_prices, document.team_visible) == (False, True)
    assert document.uploaded_by == technicien
    assert document.file.name.startswith("chantiers/documents/")
    entry = AuditEntry.objects.get(action="worksite.document_add")
    assert entry.actor == technicien and entry.object_id == str(site.pk)
    listed = field.get(reverse("worksites:detail", args=[site.number]) + "?onglet=documents")
    assert "Relevé des compteurs" in listed.content.decode()


def test_the_server_ignores_any_price_or_visibility_sent(field, site, step):
    response = _post(field, site, step, has_prices="on", team_visible="", kind="plan")
    assert response.status_code == 302
    document = Document.objects.get()
    assert (document.has_prices, document.team_visible, document.kind) == (
        False,
        True,
        DocumentKind.DOCUMENT,
    )


def test_the_sheet_offers_the_tile_to_the_step_team_only(
    login_client, field, bureau, technicien_b, site, step
):
    detail = reverse("worksites:detail", args=[site.number])
    assert _send(site) in field.get(detail).content.decode()
    # Dans l'équipe par défaut, sans étape : il voit le chantier, pas la tuile, et l'envoi est
    # refusé.
    services.update_worksite(site, actor=bureau, team=[technicien_b])
    other = login_client(technicien_b)
    page = other.get(detail).content.decode()
    assert "Villa des Essais" in page and _send(site) not in page
    assert other.get(_send(site)).status_code == 403
    assert _post(other, site, step).status_code == 403
    assert not Document.objects.exists()


def test_a_worker_outside_the_worksite_gets_404(login_client, technicien_b, site, step):
    other = login_client(technicien_b)
    assert other.get(_send(site)).status_code == 404
    assert _post(other, site, step).status_code == 404
    assert not Document.objects.exists()


def test_his_first_unfinished_step_is_offered_first(field, bureau, technicien, site, step):
    later = make.step(site, bureau, label="Appareillage", team=[technicien])
    make.finish(step, bureau)
    form = field.get(_send(site)).context["form"]
    assert [item.label for item in form.fields["step"].queryset] == ["Colonnes", "Appareillage"]
    assert form["step"].value() == later.pk


def test_a_step_of_someone_else_is_refused(field, bureau, technicien_b, site, step):
    theirs = make.step(site, bureau, label="Appareillage", team=[technicien_b])
    page = field.get(_send(site)).content.decode()
    assert "Appareillage" not in page
    response = _post(field, site, theirs)
    assert response.status_code == 200
    assert not Document.objects.exists()


def test_a_removed_step_is_refused(field, bureau, site, step):
    services.remove_step(step, actor=bureau)
    assert field.get(_send(site)).status_code in (403, 404)
    assert not Document.objects.exists()


def test_the_service_checks_the_team_again(bureau, technicien_b, site, step):
    """Sous le verrou du chantier : une étape dont la personne n'est pas (ou plus) dans
    l'équipe est refusée, même si le formulaire l'avait proposée."""
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        files.add_team_document(
            site, test_files.pdf("releve.pdf"), actor=technicien_b, step=step, label=""
        )
    assert not Document.objects.exists()


def test_a_subcontractor_of_the_step_adds_one(login_client, bureau, site):
    person = factories.subcontractor(factories.company(bureau))
    mine = make.step(site, bureau, label="Carrelage", team=[person])
    client = login_client(person)
    assert client.get(_send(site)).status_code == 200
    assert _post(client, site, mine).status_code == 302
    document = Document.objects.get()
    assert (document.uploaded_by, document.step, document.has_prices) == (person, mine, False)


def test_a_subcontractor_of_another_step_is_refused(login_client, bureau, site, step):
    person = factories.subcontractor(factories.company(bureau))
    make.step(site, bureau, label="Carrelage", team=[person])
    client = login_client(person)
    response = _post(client, site, step)
    assert response.status_code == 200
    assert not Document.objects.exists()
    # Un autre chantier, où il n'a aucune étape : la même page 403 que toute autre adresse.
    elsewhere = make.worksite(bureau, name="Villa Ailleurs")
    other_step = make.step(elsewhere, bureau, team=[])
    assert client.get(_send(elsewhere)).status_code == 403
    assert _post(client, elsewhere, other_step).status_code == 403
    assert not Document.objects.exists()


def test_a_subcontractor_of_a_finished_worksite_is_refused(login_client, bureau, site):
    person = factories.subcontractor(factories.company(bureau))
    mine = make.step(site, bureau, label="Carrelage", team=[person])
    make.finish(mine, bureau)
    for other in site.steps.active().exclude(pk=mine.pk):
        make.finish(other, bureau)
    client = login_client(person)
    response = _post(client, site, mine)
    assert response.status_code == 302
    assert not Document.objects.exists()


def test_an_invoiced_worksite_refuses(field, bureau, site, step):
    make.finish(step, bureau)
    services.set_invoice(site, "FA-ESSAI-1", actor=bureau)
    response = _post(field, site, step)
    assert response.status_code == 302
    assert not Document.objects.exists()
    page = field.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert _send(site) not in page
    assert "factur" not in page.lower()


def test_a_cancelled_worksite_refuses(field, bureau, site, step):
    services.cancel(site, actor=bureau)
    assert field.get(_send(site)).status_code == 404
    assert _post(field, site, step).status_code == 404
    assert not Document.objects.exists()


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (test_files.pdf("notes.txt", b"du texte"), "ni un PDF ni une image"),
        (test_files.pdf("faux.pdf", b"pas un PDF"), "ni un PDF ni une image"),
        (test_files.big_pdf(), "20 Mo"),
    ],
    ids=["texte", "contenu", "taille"],
)
def test_refused_files_are_refused(field, site, step, upload, message):
    response = _post(field, site, step, upload=upload)
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Document.objects.exists()


def test_the_office_hides_it_and_the_team_no_longer_sees_it(office, field, site, step):
    _post(field, site, step)
    document = Document.objects.get()
    edit = reverse("worksites:document_edit", args=[site.number, document.pk])
    data = {"kind": "document", "label": document.label, "has_prices": "on"}
    assert office.post(edit, data).status_code == 302
    document.refresh_from_db()
    assert (document.has_prices, document.team_visible) == (True, False)
    url = reverse("worksites:document_file", args=[site.number, document.pk])
    assert field.get(url).status_code == 404
    listed = field.get(reverse("worksites:detail", args=[site.number]) + "?onglet=documents")
    assert "Relevé des compteurs" not in listed.content.decode()


def test_the_field_never_uses_the_office_route(field, site, step):
    url = reverse("worksites:document_add", args=[site.number])
    data = {"file": test_files.pdf("releve.pdf"), "kind": "document", "has_prices": "on"}
    assert field.post(url, data).status_code == 403
    assert not Document.objects.exists()


def test_the_office_is_sent_to_its_own_form(office, site):
    response = office.get(_send(site))
    assert response.status_code == 302
    assert response["Location"] == reverse("worksites:document_add", args=[site.number])
