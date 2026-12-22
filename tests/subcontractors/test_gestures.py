"""Gestes du sous-traitant sur ses chantiers (spec 018, T033 ; FR-023, FR-024).

Photos et observations au chantier ou à une de ses étapes (seules ses étapes proposées), le nom
et l'entreprise de l'auteur montrés (la nouvelle après un changement) ; retrait des siennes,
403 pour celles d'un autre ; chantier terminé ou facturé : rien ne s'ajoute, avec le message du
technicien, sans un mot de la facturation ; jamais « Terminer », « Rouvrir », un plan, le
formulaire des documents du bureau ni une modification. Depuis le lot L5 (rang 17, D-488), il
ajoute un document par la page de l'équipe de son étape (tests/worksites/test_team_documents.py).
Données fictives.
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.worksites import files
from apps.worksites import services as worksite_services
from apps.worksites.models import Observation, Photo
from tests import factories, pages
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

CLOSED = "Ce chantier est terminé : ses étapes ne changent plus."


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa Une", team=[technicien])


@pytest.fixture
def his_step(site, bureau, subcontractor):
    return make.step(site, bureau, label="Carrelage", team=[subcontractor])


@pytest.fixture
def other_step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def url(site, name: str, *args) -> str:
    return reverse(f"worksites:{name}", args=[site.number, *args])


def image(name="carrelage.png"):
    return test_files.image(name=name, size=(32, 24))


def text(response) -> str:
    return response.content.decode().replace("&#x27;", "'")


def finished(site, *steps, bureau, invoiced):
    for step in steps:
        make.finish(step, bureau)
    if invoiced:
        worksite_services.set_invoice(site, "FA-31", actor=bureau)


def test_only_his_steps_are_offered(subcontractor_client, site, his_step, other_step):
    for name in ("photo_add", "observation_add"):
        page = subcontractor_client.get(url(site, name)).content.decode()
        assert f'value="{his_step.pk}"' in page, name
        assert f'value="{other_step.pk}"' not in page, name


def test_he_adds_photos_and_observations_shown_with_his_company(
    subcontractor_client, bureau, site, his_step, subcontractor, firm
):
    sent = subcontractor_client.post(
        url(site, "photo_add"), {"step": his_step.pk, "gallery": [image()]}
    )
    assert sent.status_code == 302
    photo = Photo.objects.get(worksite=site)
    assert (photo.step, photo.uploaded_by) == (his_step, subcontractor)
    sent = subcontractor_client.post(
        url(site, "observation_add"), {"step": "", "text": "Joint à reprendre."}
    )
    assert sent.status_code == 302
    note = Observation.objects.get(worksite=site)
    assert (note.step, note.author) == (None, subcontractor)
    page = subcontractor_client.get(url(site, "detail") + "?onglet=photos").content.decode()
    assert f"Sam Exemple ({firm.name})" in page
    moved = factories.company(bureau, name="Carrelage Essai", trade="Carrelage")
    subcontractor.company = moved
    subcontractor.save(update_fields=["company"])
    page = subcontractor_client.get(url(site, "detail") + "?onglet=photos").content.decode()
    assert "Sam Exemple (Carrelage Essai)" in page and firm.name not in page


def test_a_forged_step_of_another_team_is_refused(subcontractor_client, site, his_step, other_step):
    forged = subcontractor_client.post(
        url(site, "photo_add"), {"step": other_step.pk, "gallery": [image()]}
    )
    assert forged.status_code == 200
    forged = subcontractor_client.post(
        url(site, "observation_add"), {"step": other_step.pk, "text": "Pas la mienne."}
    )
    assert forged.status_code == 200
    assert not Photo.objects.filter(worksite=site).exists()
    assert not Observation.objects.filter(worksite=site).exists()


def test_he_removes_his_own_only(subcontractor_client, bureau, site, his_step, subcontractor):
    mine, theirs = make.photo(site, subcontractor, step_=his_step), make.photo(site, bureau)
    my_note = files.add_observation(site, actor=subcontractor, text="La mienne.", step=his_step)
    their_note = files.add_observation(site, actor=bureau, text="Celle du bureau.")
    assert subcontractor_client.post(url(site, "photo_remove", theirs.pk)).status_code == 403
    assert (
        subcontractor_client.post(url(site, "observation_remove", their_note.pk)).status_code == 403
    )
    assert subcontractor_client.post(url(site, "photo_remove", mine.pk)).status_code == 302
    assert subcontractor_client.post(url(site, "observation_remove", my_note.pk)).status_code == 302
    assert Photo.objects.get(pk=mine.pk).removed_at is not None
    assert Photo.objects.get(pk=theirs.pk).removed_at is None
    assert Observation.objects.get(pk=my_note.pk).removed_at is not None
    assert Observation.objects.get(pk=their_note.pk).removed_at is None


@pytest.mark.parametrize("invoiced", [False, True])
def test_a_finished_or_invoiced_worksite_takes_nothing(
    subcontractor_client, bureau, site, his_step, other_step, invoiced
):
    finished(site, his_step, other_step, bureau=bureau, invoiced=invoiced)
    for name, data in (
        ("photo_add", {"step": his_step.pk, "gallery": [image()]}),
        ("observation_add", {"step": his_step.pk, "text": "Trop tard."}),
    ):
        refused = subcontractor_client.post(url(site, name), data, follow=True)
        page = text(refused)
        assert CLOSED in page, name
        pages.assert_absent(page, "factur", ignore_case=True)
    assert not Photo.objects.filter(worksite=site).exists()
    assert not Observation.objects.filter(worksite=site).exists()


@pytest.mark.parametrize("invoiced", [False, True])
def test_a_finished_or_invoiced_worksite_keeps_what_he_added(
    subcontractor_client, bureau, site, his_step, subcontractor, invoiced
):
    """FR-023, D-561 : « Retirer » est proposé tant que le chantier est ouvert ; ensuite, sa
    photo et son observation restent, avec le même message que pour un ajout."""
    photo = make.photo(site, subcontractor, step_=his_step)
    note = files.add_observation(site, actor=subcontractor, text="La mienne.", step=his_step)
    gestures = [("photo_remove", photo), ("observation_remove", note)]
    sheets = [url(site, "detail"), url(site, "detail") + "?onglet=photos"]

    def offered() -> str:
        return "".join(text(subcontractor_client.get(address)) for address in sheets)

    before = offered()
    assert all(url(site, name, item.pk) in before for name, item in gestures)
    finished(site, his_step, bureau=bureau, invoiced=invoiced)
    after = offered()
    for name, item in gestures:
        assert url(site, name, item.pk) not in after, name
        page = text(subcontractor_client.post(url(site, name, item.pk), follow=True))
        assert CLOSED in page, name
        pages.assert_absent(page, "factur", ignore_case=True)
    # La règle tient aussi sans la page, sous le verrou du chantier.
    for remove, item in ((files.remove_photo, photo), (files.remove_observation, note)):
        with pytest.raises(ValidationError, match=CLOSED):
            remove(item, actor=subcontractor)
        item.refresh_from_db()
        assert item.removed_at is None


def test_the_team_and_the_office_still_remove_from_an_invoiced_worksite(
    login_client, bureau, technicien, site, his_step, other_step
):
    """La règle ne vise que le sous-traitant : l'auteur employé et le bureau gardent leur geste
    (D-224)."""
    his = make.photo(site, technicien, step_=other_step)
    note = files.add_observation(site, actor=technicien, text="À revoir.", step=other_step)
    finished(site, his_step, other_step, bureau=bureau, invoiced=True)
    field, office = login_client(technicien), login_client(bureau)
    assert url(site, "photo_remove", his.pk) in text(
        field.get(url(site, "detail") + "?onglet=photos")
    )
    assert field.post(url(site, "photo_remove", his.pk)).status_code == 302
    assert office.post(url(site, "observation_remove", note.pk)).status_code == 302
    for item in (his, note):
        item.refresh_from_db()
        assert item.removed_at is not None


def test_no_office_or_team_gesture_is_offered(subcontractor_client, site, his_step):
    page = text(subcontractor_client.get(url(site, "detail")))
    for absent in ("Terminer", "Rouvrir", "Modifier", "Ajouter un plan", url(site, "document_add")):
        assert absent not in page, absent
    # « Ajouter un document » : la page de l'équipe de son étape, jamais celle du bureau.
    assert url(site, "document_send") in page
    for name, args in (
        ("step_done", [his_step.pk]),
        ("step_reopen", [his_step.pk]),
        ("step_edit", [his_step.pk]),
        ("document_add", []),
        ("edit", []),
    ):
        assert subcontractor_client.post(url(site, name, *args)).status_code == 403, name
    his_step.refresh_from_db()
    assert not his_step.is_done


def test_he_never_sets_the_moment_of_his_step(subcontractor_client, site, his_step, subcontractor):
    """Spec 024, FR-003 : même sur son étape, le moment n'est réglé que par le bureau."""
    data = {
        "label": "Carrelage",
        "start_date": his_step.start_date.isoformat(),
        "end_date": his_step.end_date.isoformat(),
        "slot": "matin",
        "team": [subcontractor.pk],
    }
    assert subcontractor_client.post(url(site, "step_edit", his_step.pk), data).status_code == 403
    assert subcontractor_client.post(url(site, "step_add"), data).status_code == 403
    his_step.refresh_from_db()
    assert his_step.slot == "journee"
