"""L'ouvrier retire le document qu'il a envoyé (recette R34-2, D-804 ; spec 011, FR-103).

Le sien seulement, le jour même (jour suisse) : l'équipe ne le voit plus ; le bureau garde le
fichier, lit qui l'a retiré et quand, peut le montrer de nouveau ou l'effacer. Personne d'autre
au terrain ; un sous-traitant jamais. Ensuite, « Demandez au bureau ». Données fictives.
"""

from datetime import UTC, date, datetime

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import files, services
from apps.worksites.models import DocumentKind
from tests import factories
from tests import files as test_files
from tests.pages import as_read
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

ASK = "Demandez au bureau pour le retirer"


@pytest.fixture
def clock(monkeypatch):
    """Mardi 15.12.2026, 10 h à Genève ; ``clock(…)`` le déplace."""

    def move(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)

    move(datetime(2026, 12, 15, 9, 0, tzinfo=UTC))
    return move


@pytest.fixture
def site(clock, bureau, technicien):
    return make.worksite(bureau, team=[technicien])


@pytest.fixture
def step(site, bureau, technicien, technicien_b):
    return make.step(site, bureau, label="Colonnes", team=[technicien, technicien_b])


def _sent(site, step, person, name="releve.pdf"):
    return files.add_team_document(site, test_files.pdf(name), actor=person, step=step, label="")


def _shown_by_the_office(site, bureau, *, team_visible=True):
    return files.add_document(
        site,
        test_files.pdf("consignes.pdf"),
        actor=bureau,
        kind=DocumentKind.DOCUMENT,
        label="",
        has_prices=False,
        team_visible=team_visible,
    )


def _remove(site, document) -> str:
    return reverse("worksites:document_remove", args=[site.number, document.pk])


def _file(site, document) -> str:
    return reverse("worksites:document_file", args=[site.number, document.pk])


def _tab(client, site) -> str:
    url = reverse("worksites:detail", args=[site.number]) + "?onglet=documents"
    return as_read(client.get(url).content.decode())


def _untouched(document) -> bool:
    document.refresh_from_db()
    assert not AuditEntry.objects.filter(action="worksite.document_withdraw").exists()
    return (
        document.removed_at is None
        and document.team_visible
        and document.file.storage.exists(document.file.name)
    )


def _refused(client, site, document, status: int) -> None:
    for method in ("get", "post"):
        response = getattr(client, method)(_remove(site, document))
        assert response.status_code == status, method
    assert _untouched(document)


def test_he_takes_back_his_own_document_the_same_day(
    field, office, login_client, site, step, technicien, technicien_b
):
    document = _sent(site, step, technicien)
    assert _remove(site, document) in _tab(field, site)
    question = as_read(field.get(_remove(site, document)).content.decode())
    assert "L'équipe ne le verra plus" in question and "Le bureau le garde" in question
    assert "effacé" not in question

    response = field.post(_remove(site, document))
    assert response.status_code == 302
    assert response["Location"].endswith("?onglet=documents")
    assert "« releve.pdf » retiré." in _tab(field, site)
    for person in (field, login_client(technicien_b)):
        assert "releve.pdf" not in _tab(person, site)
        assert person.get(_file(site, document)).status_code == 404
        assert person.post(_remove(site, document)).status_code == 404

    # Rien n'est effacé : le bureau le retrouve à sa place, avec qui et quand.
    document.refresh_from_db()
    assert document.removed_at is None and not document.team_visible
    assert document.file.storage.exists(document.file.name)
    assert office.get(_file(site, document)).status_code == 200
    page = _tab(office, site)
    assert "releve.pdf" in page and "Bureau seulement" in page
    assert "Retiré le 15.12.2026 à 10:00 par Tom Terrain" in page
    entry = AuditEntry.objects.get(action="worksite.document_withdraw")
    assert (entry.actor, entry.object_id, entry.old_value) == (
        technicien,
        str(site.pk),
        "releve.pdf",
    )
    history = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert "Document retiré par son auteur : releve.pdf" in as_read(history)


def test_the_office_shows_it_again_or_erases_it(
    field, office, site, step, bureau, technicien, django_capture_on_commit_callbacks
):
    document = _sent(site, step, technicien)
    assert files.withdraw_document(document, actor=technicien)
    document.refresh_from_db()
    files.update_document(document, actor=bureau, team_visible=True)
    assert field.get(_file(site, document)).status_code == 200
    assert "Retiré le" not in _tab(office, site)

    document.refresh_from_db()
    assert files.withdraw_document(document, actor=technicien)
    question = as_read(office.get(_remove(site, document)).content.decode())
    assert "son fichier sera effacé" in question
    with django_capture_on_commit_callbacks(execute=True):
        assert office.post(_remove(site, document)).status_code == 302
    document.refresh_from_db()
    assert document.removed_at is not None and document.removed_by == bureau
    assert not document.file.storage.exists(document.file.name)


def test_a_document_hidden_by_the_office_says_nothing_more(office, site, step, bureau, technicien):
    files.update_document(_sent(site, step, technicien), actor=bureau, team_visible=False)
    page = _tab(office, site)
    assert "Bureau seulement" in page and "Retiré le" not in page


def test_two_documents_of_the_same_name_are_not_mixed_up(office, site, step, bureau, technicien):
    """Envoyé deux fois : un retiré par son auteur, l'autre caché par le bureau."""
    first, second = _sent(site, step, technicien), _sent(site, step, technicien)
    files.withdraw_document(first, actor=technicien)
    files.update_document(second, actor=bureau, team_visible=False)
    assert _tab(office, site).count("Retiré le") == 1
    # Renommé par le bureau, il garde qui l'a retiré.
    first.refresh_from_db()
    files.update_document(first, actor=bureau, label="Relevé du compteur")
    page = _tab(office, site)
    assert "Relevé du compteur" in page
    assert page.count("Retiré le 15.12.2026 à 10:00 par Tom Terrain") == 1


def test_a_colleague_of_the_same_step_cannot(login_client, site, step, technicien, technicien_b):
    document = _sent(site, step, technicien)
    colleague = login_client(technicien_b)
    page = _tab(colleague, site)
    assert "releve.pdf" in page
    assert _remove(site, document) not in page and ASK not in page
    _refused(colleague, site, document, 403)


def test_a_worker_of_another_worksite_finds_nothing(
    login_client, make_user, site, step, technicien
):
    document = _sent(site, step, technicien)
    stranger = make_user("ailleurs.test", role="technicien", first_name="Ali", last_name="Ailleurs")
    _refused(login_client(stranger), site, document, 404)


def test_nobody_signed_in_is_sent_to_the_login_page(site, step, technicien):
    document = _sent(site, step, technicien)
    _refused(Client(), site, document, 302)


def test_a_subcontractor_never_can_even_for_his_own(login_client, bureau, site, step, technicien):
    person = factories.subcontractor(factories.company(bureau), ends_on=date(2027, 6, 30))
    activate_two_factor(person)
    his_step = make.step(site, bureau, label="Carrelage", team=[person])
    theirs, his = _sent(site, step, technicien), _sent(site, his_step, person, "faience.pdf")
    client = login_client(person)
    page = _tab(client, site)
    assert "faience.pdf" in page and page.count(ASK) == 1
    for document in (theirs, his):
        assert _remove(site, document) not in page
        _refused(client, site, document, 403)


@pytest.mark.parametrize("role", ["direction", "bureau"])
def test_the_office_erases_as_before(login_client, make_user, site, step, technicien, role):
    """Le bureau n'est pas un ouvrier : « Retirer » efface toujours, après sa question."""
    document = _sent(site, step, technicien)
    client = login_client(make_user(f"{role}.b.test", role=role))
    assert client.post(_remove(site, document)).status_code == 302
    document.refresh_from_db()
    assert document.removed_at is not None
    assert not AuditEntry.objects.filter(action="worksite.document_withdraw").exists()


def test_the_document_of_someone_else_stays(field, site, step, bureau, technicien_b):
    for document in (_sent(site, step, technicien_b), _shown_by_the_office(site, bureau)):
        page = _tab(field, site)
        assert document.title in page
        assert _remove(site, document) not in page and ASK not in page
        _refused(field, site, document, 403)


def test_a_document_he_does_not_see_is_not_found(field, site, bureau):
    hidden = _shown_by_the_office(site, bureau, team_visible=False)
    for method in ("get", "post"):
        assert getattr(field, method)(_remove(site, hidden)).status_code == 404
    hidden.refresh_from_db()
    assert hidden.removed_at is None


def test_from_the_next_day_he_asks_the_office(field, clock, site, step, technicien):
    """Le jour suisse : envoyé le 15 à 23 h 30, il n'est plus à lui le 16 à 0 h 05 (le même jour
    encore à l'heure universelle)."""
    clock(datetime(2026, 12, 15, 22, 30, tzinfo=UTC))
    document = _sent(site, step, technicien)
    assert _remove(site, document) in _tab(field, site)
    clock(datetime(2026, 12, 15, 23, 5, tzinfo=UTC))
    page = _tab(field, site)
    assert _remove(site, document) not in page and ASK in page
    _refused(field, site, document, 403)
    with pytest.raises(ValidationError, match=ASK):
        files.withdraw_document(document, actor=technicien)


def test_an_invoiced_worksite_is_closed_to_him(field, site, step, bureau, technicien):
    """Comme l'envoi (D-488) : fermé au terrain, sans que le mot « facturé » s'y lise."""
    document = _sent(site, step, technicien)
    make.finish(step, technicien)
    services.set_invoice(site, "FA-1", actor=bureau)
    page = _tab(field, site)
    assert _remove(site, document) not in page and ASK in page
    assert "factur" not in page.lower()
    _refused(field, site, document, 403)


def test_the_rule_is_read_again_under_the_lock(site, step, bureau, technicien, technicien_b):
    """Le service ne se fie pas à la page : déjà caché entre-temps, rien n'est noté ; demandé par
    quelqu'un d'autre, refusé."""
    document = _sent(site, step, technicien)
    with pytest.raises(ValidationError, match=ASK):
        files.withdraw_document(document, actor=technicien_b)
    assert _untouched(document)
    files.update_document(document, actor=bureau, team_visible=False)
    assert not files.withdraw_document(document, actor=technicien)
    assert not AuditEntry.objects.filter(action="worksite.document_withdraw").exists()
