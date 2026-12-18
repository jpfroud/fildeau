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


def _send(client, person, *, consent=True, upload=None):
    data = {"photo": upload or files.image("portrait.png", "PNG", size=(1024, 800))}
    if consent:
        data["consent"] = "on"
    return client.post(reverse("staff:photo_set", args=[person.pk]), data)


def _photo(person) -> str:
    return Employee.objects.get(user=person).photo


def test_a_photo_needs_the_persons_consent(login_client, direction, technicien):
    response = _send(login_client(direction), technicien, consent=False)
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'")
    assert "Cochez l'accord de la personne : sans lui, pas de photo." in page
    assert _photo(technicien) == ""
    assert not AuditEntry.objects.filter(action="employee.photo_set").exists()


def test_a_damaged_image_is_explained_under_its_field(login_client, direction, technicien):
    upload = SimpleUploadedFile(
        "portrait.png", b"\x89PNG\r\n\x1a\n" + b"pas une image", content_type="image/png"
    )
    response = _send(login_client(direction), technicien, upload=upload)
    assert response.status_code == 200
    assert "La photo n'est pas enregistrée" in response.content.decode().replace("&#x27;", "'")
    assert _photo(technicien) == ""


def test_a_photo_is_reduced_and_shown_only_to_the_office_and_the_person(
    login_client, direction, bureau, technicien, technicien_b, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        response = _send(login_client(direction), technicien)
    assert response.url == reverse("staff:edit", args=[technicien.pk])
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
    with django_capture_on_commit_callbacks(execute=True):
        _send(client, technicien)
    first = _photo(technicien)
    with django_capture_on_commit_callbacks(execute=True):
        _send(client, technicien, upload=files.image("autre.webp", "WEBP", size=(300, 600)))
    second = _photo(technicien)
    assert second != first
    assert not default_storage.exists(first) and default_storage.exists(second)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(reverse("staff:photo_remove", args=[technicien.pk]))
    assert response.url == reverse("staff:edit", args=[technicien.pk])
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
