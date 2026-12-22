"""Photo de la fiche d'un employé (FR-006, D-181, research.md R5). Images fictives."""

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.core.models import AuditEntry
from apps.staff import photos
from apps.staff.models import Employee
from tests import files

pytestmark = pytest.mark.django_db


def _send(client, person, *, consent=True, upload=None, **card):
    """« Modifier la fiche » avec une photo : un seul formulaire (E-G10, D-427)."""
    data = {"photo": upload or files.image("portrait.png", "PNG", size=(1024, 800))}
    if consent:
        data["consent"] = "on"
    url = reverse("staff:edit", args=[person.pk])
    return client.post(url, data | {"activity_rate": "100"} | card)


def _photo(person) -> str:
    return Employee.objects.get(user=person).photo


def test_a_photo_needs_the_persons_consent(login_client, direction, technicien):
    response = _send(login_client(direction), technicien, consent=False, job_title="Monteur")
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'")
    assert "Cochez l'accord de la personne : sans lui, pas de photo." in page
    # Rien n'est écrit, rien n'est perdu : le texte reste ; la photo est à choisir de nouveau.
    assert 'value="Monteur"' in page
    assert "Choisissez à nouveau la photo" in page
    assert _photo(technicien) == "" and Employee.objects.get(user=technicien).job_title == ""
    assert not AuditEntry.objects.filter(action__startswith="employee.").exists()


def test_the_card_and_the_photo_are_saved_together(
    login_client, direction, technicien, django_capture_on_commit_callbacks
):
    """E-G10 : ajouter la photo n'efface plus ce qu'on vient d'écrire au-dessus."""
    client = login_client(direction)
    with django_capture_on_commit_callbacks(execute=True):
        response = _send(client, technicien, job_title="Monteur", work_phone="000 000 00 00")
    assert response.url == reverse("staff:detail", args=[technicien.pk])
    card = Employee.objects.get(user=technicien)
    assert (card.job_title, card.work_phone) == ("Monteur", "000 000 00 00")
    assert default_storage.exists(card.photo)
    page = client.get(response.url).content.decode()
    assert page.count("Fiche enregistrée.") == 1


def test_a_consent_without_its_photo_is_not_ignored(login_client, direction, technicien):
    """Après une erreur, l'accord reste coché et la photo n'est plus là : la fiche ne
    s'enregistre pas en silence sans elle."""
    response = login_client(direction).post(
        reverse("staff:edit", args=[technicien.pk]),
        {"job_title": "Monteur", "activity_rate": "100", "consent": "on"},
    )
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'")
    assert "Choisissez la photo, ou décochez l'accord de la personne." in page
    assert Employee.objects.get(user=technicien).job_title == ""


def _cut_jpeg() -> bytes:
    """En-tête juste, image coupée : seul le décodage le voit."""
    whole = files.image("portrait.jpg", "JPEG", size=(1024, 800)).read()
    return whole[: len(whole) // 2]


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        (
            "portrait.png",
            lambda: b"\x89PNG\r\n\x1a\n" + b"pas une image",
            "« portrait.png » n'est pas une image PNG, JPEG ou WebP.",
        ),
        ("portrait.jpg", _cut_jpeg, "La photo « portrait.jpg » est abîmée ou incomplète"),
    ],
)
def test_a_damaged_image_is_explained_under_its_field(
    login_client, direction, technicien, name, content, reason
):
    upload = SimpleUploadedFile(name, content(), content_type="image/png")
    response = _send(login_client(direction), technicien, upload=upload, job_title="Monteur")
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'").replace("&nbsp;", " ")
    assert "La fiche n'est pas enregistrée : corrigez les éléments signalés." in page
    assert reason in page
    # La photo est réduite avant toute écriture : la fiche n'est pas enregistrée à moitié.
    assert _photo(technicien) == "" and Employee.objects.get(user=technicien).job_title == ""


def test_a_photo_is_reduced_and_shown_only_to_the_office_and_the_person(
    login_client, direction, bureau, technicien, technicien_b, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = _send(login_client(direction), technicien)
    assert response.url == reverse("staff:detail", args=[technicien.pk])
    name = _photo(technicien)
    assert name.startswith("staff-photos/") and default_storage.exists(name)
    with default_storage.open(name, "rb") as stored:
        image = Image.open(stored)
        assert image.format == "JPEG" and max(image.size) == 512
    entry = AuditEntry.objects.get(action="employee.photo_set")
    assert entry.new_value == "accord de la personne confirmé"
    url = photos.url(Employee.objects.get(user=technicien))
    for viewer in (direction, bureau, technicien):
        response = login_client(viewer).get(url)
        assert response.status_code == 200, viewer.username
        assert response["Content-Type"] == "image/jpeg"
        assert response["Cache-Control"] == "private, max-age=3600"
        assert response["X-Content-Type-Options"] == "nosniff"
        b"".join(response.streaming_content)
    assert login_client(technicien_b).get(url).status_code == 404
    page = login_client(bureau).get(reverse("staff:list")).content.decode()
    assert f'<img class="emp-photo" src="{url}"' in page


def test_replacing_then_removing_deletes_the_old_files(
    login_client, direction, technicien, django_capture_on_commit_callbacks
):
    client = login_client(direction)
    edit = reverse("staff:edit", args=[technicien.pk])
    assert "Retirer la photo actuelle" not in client.get(edit).content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        _send(client, technicien)
    first = _photo(technicien)
    with django_capture_on_commit_callbacks(execute=True):
        _send(client, technicien, upload=files.image("autre.webp", "WEBP", size=(300, 600)))
    second = _photo(technicien)
    assert second != first
    assert not default_storage.exists(first) and default_storage.exists(second)
    page = client.get(edit).content.decode()
    assert "Retirer la photo actuelle" in page and "Nouvelle photo" in page
    with django_capture_on_commit_callbacks(execute=True):
        client.post(edit, {"activity_rate": "100", "remove_photo": "on"})
    assert _photo(technicien) == "" and not default_storage.exists(second)
    assert AuditEntry.objects.filter(action="employee.photo_remove").count() == 1
    assert photos.remove_photo(technicien, actor=direction) is False


def test_a_deactivated_account_photo_is_hidden_then_erased_at_night(
    login_client, direction, bureau, technicien, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        _send(login_client(direction), technicien)
    name = _photo(technicien)
    url = photos.url(Employee.objects.get(user=technicien))
    technicien.is_active = False
    technicien.save()
    assert login_client(bureau).get(url).status_code == 404
    response = login_client(direction).get(url)
    assert response.status_code == 200
    b"".join(response.streaming_content)  # lu jusqu'au bout : le fichier est refermé
    with django_capture_on_commit_callbacks(execute=True):
        assert photos.purge_inactive() == 1
    assert _photo(technicien) == "" and not default_storage.exists(name)
    assert photos.purge_inactive() == 0


@pytest.mark.parametrize("name", ["photo_set", "photo_remove"])
def test_a_page_opened_before_the_update_loses_nothing(
    login_client, direction, bureau, technicien, name, django_capture_on_commit_callbacks
):
    """D-427, D-071 : l'ancienne page envoyait la photo à part ; rien ne change, et la page dit où
    la choisir maintenant."""
    with django_capture_on_commit_callbacks(execute=True):
        _send(login_client(direction), technicien)
    before = _photo(technicien)
    url = reverse(f"staff:{name}", args=[technicien.pk])
    assert login_client(bureau).post(url).status_code == 403
    client = login_client(direction)
    data = {"photo": files.image("autre.png", "PNG"), "consent": "on"}
    response = client.post(url, data, follow=True)
    assert response.redirect_chain == [(reverse("staff:edit", args=[technicien.pk]), 302)]
    page = response.content.decode().replace("&#x27;", "'")
    assert "la photo se choisit et se retire maintenant ici" in page
    assert _photo(technicien) == before and default_storage.exists(before)
