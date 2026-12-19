"""Photos, observations, plans et documents : pages pré-remplies, envois par HTMX, refus sur un
chantier annulé sans rien retirer (FR-014, FR-015, FR-040 à FR-042, D-224). Comptes et
données fictifs."""

import re
from html import escape

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.worksites import files, services
from apps.worksites.models import Document, DocumentKind, Observation, Photo, Step
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

HTMX = {"HTTP_HX_REQUEST": "true"}


def _detail(site, tab="") -> str:
    url = reverse("worksites:detail", args=[site.number])
    return f"{url}?onglet={tab}" if tab else url


def _said(response, text: str) -> bool:
    return escape(text) in response.content.decode()


def _checked(page: str, name: str, value: str = "") -> bool:
    """Case ou bouton radio coché, quel que soit l'ordre des attributs écrits par Django."""
    wanted = f'name="{name}"' + (f' value="{value}"' if value else "")
    return re.search(rf"<input[^>]*{re.escape(wanted)}[^>]*\bchecked\b", page) is not None


def _document(site, actor, *, kind=DocumentKind.PLAN, label="Plan du 2e", visible=True):
    return files.add_document(
        site,
        test_files.pdf("plan.pdf"),
        actor=actor,
        kind=kind,
        label=label,
        has_prices=False,
        team_visible=visible,
    )


def test_a_cancelled_worksite_takes_nothing_and_loses_nothing(office, bureau):
    """Annulé, le chantier reste lisible : ni ajout ni retrait, chaque refus dit pourquoi."""
    site = make.worksite(bureau)
    photo = make.photo(site, bureau)
    note = files.add_observation(site, actor=bureau, text="Fuite au sous-sol", step=None)
    document = _document(site, bureau)
    services.cancel(site, actor=bureau)
    number = site.number
    for name in ("observation_add", "document_add"):
        response = office.get(reverse(f"worksites:{name}", args=[number]), follow=True)
        assert response.redirect_chain[-1][0] == _detail(site), name
        assert _said(response, files.CANCELLED), name
    removals = [
        reverse("worksites:photo_remove", args=[number, photo.pk]),
        reverse("worksites:observation_remove", args=[number, note.pk]),
        reverse("worksites:document_remove", args=[number, document.pk]),
    ]
    for url in removals:
        assert _said(office.post(url, follow=True), files.CANCELLED), url
    edit = reverse("worksites:document_edit", args=[number, document.pk])
    response = office.post(edit, {"kind": "plan", "label": "Autre nom", "team_visible": "on"})
    assert response.status_code == 200 and _said(response, files.CANCELLED)
    assert Photo.objects.get(pk=photo.pk).removed_at is None
    assert Observation.objects.get(pk=note.pk).removed_at is None
    document.refresh_from_db()
    assert document.removed_at is None and document.label == "Plan du 2e"


def test_document_pages_are_prefilled(office, bureau):
    site = make.worksite(bureau)
    add = reverse("worksites:document_add", args=[site.number])
    assert _checked(office.get(add, {"nature": "plan"}).content.decode(), "kind", "plan")
    assert _checked(office.get(add).content.decode(), "kind", "document")
    document = _document(site, bureau, kind=DocumentKind.DOCUMENT, label="Notice")
    edit = reverse("worksites:document_edit", args=[site.number, document.pk])
    page = office.get(edit).content.decode()
    assert 'value="Notice"' in page and _checked(page, "kind", "document")
    assert _checked(page, "team_visible") and not _checked(page, "has_prices")
    data = {"kind": "document", "label": "Notice", "team_visible": "on"}
    response = office.post(edit, data, follow=True)
    assert response.redirect_chain[-1][0] == _detail(site, "documents")
    assert _said(response, "Aucun changement.")


def test_htmx_sends_keep_the_address_then_redirect_by_header(login_client, bureau, technicien):
    """Envoi refusé : la page revient sans changer d'adresse ; envoi réussi : retour à la
    fiche par l'en-tête HX-Redirect (D-040)."""
    site = make.worksite(bureau, team=[technicien])
    field = login_client(technicien)
    url = reverse("worksites:photo_add", args=[site.number])
    refused = field.post(url, {}, **HTMX)
    assert refused.status_code == 200 and refused["HX-Push-Url"] == "false"
    sent = field.post(url, {"gallery": [test_files.image("a.png")]}, **HTMX)
    assert sent.status_code == 200 and sent["HX-Redirect"] == _detail(site, "photos")
    note = reverse("worksites:observation_add", args=[site.number])
    refused = field.post(note, {"text": "   "}, **HTMX)
    assert refused["HX-Push-Url"] == "false" and _said(refused, "Écrivez l'observation.")
    sent = field.post(note, {"text": "Vanne à changer"}, **HTMX)
    assert sent["HX-Redirect"] == _detail(site)
    assert Photo.objects.filter(worksite=site).count() == 1
    assert Observation.objects.get(worksite=site).text == "Vanne à changer"


def test_no_photo_on_a_removed_step_or_a_step_of_another_worksite(bureau, media):
    """L'étape est relue sous le verrou du chantier : retirée par le bureau pendant que la
    photo se préparait (l'objet en main la croit encore active), elle refuse la photo ; le
    retrait d'une étape reste ainsi refusé dès qu'elle a une photo (STEP_USED)."""
    site = make.worksite(bureau)
    other = make.worksite(bureau, name="Autre villa")
    removed = make.step(site, bureau)
    services.remove_step(Step.objects.get(pk=removed.pk), actor=bureau)
    assert removed.removed_at is None  # lue avant le retrait, comme par le formulaire
    elsewhere = make.step(other, bureau)
    for step, reason in ((removed, files.STEP_GONE), (elsewhere, files.STEP_ELSEWHERE)):
        reduced = files.reduce_all([test_files.image("a.png", size=(32, 24))])
        with pytest.raises(ValidationError, match=reason):
            files.add_photos(site, reduced, actor=bureau, step=step)
    note = files.add_observation(site, actor=bureau, text="Sans étape", step=None)
    with pytest.raises(ValidationError, match=files.STEP_GONE):
        files.add_observation(site, actor=bureau, text="Sur l'étape retirée", step=removed)
    assert not Photo.objects.exists()
    assert list(Observation.objects.values_list("pk", flat=True)) == [note.pk]
    assert test_files.stored_files(media) == []


def test_removing_twice_changes_nothing_more(office, bureau):
    site = make.worksite(bureau)
    photo = make.photo(site, bureau)
    document = _document(site, bureau)
    remove_photo = reverse("worksites:photo_remove", args=[site.number, photo.pk])
    assert _said(office.post(remove_photo, follow=True), "Photo « chantier.jpg » retirée.")
    assert office.post(remove_photo).status_code == 404
    assert files.remove_photo(Photo.objects.get(pk=photo.pk), actor=bureau) is False
    assert files.remove_document(document, actor=bureau) is True
    assert files.remove_document(Document.objects.get(pk=document.pk), actor=bureau) is False
