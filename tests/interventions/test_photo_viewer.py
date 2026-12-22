"""Les photos d'une intervention s'ouvrent en grand dans l'application, l'une après l'autre
(recette du 22.12.2026, R33-2, D-679) : mêmes droits que leur fichier. Données fictives."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import attachments
from apps.interventions.models import Attachment
from tests import factories, files

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def item(bureau, technicien):
    return factories.planned(bureau, [technicien], timezone.localdate())


def _photo(item, actor, name, *, label="", minutes=0):
    photo = attachments.add_attachment(
        item, files.image(name, "JPEG", (32, 24)), kind="photo", actor=actor, label=label
    )
    Attachment.objects.filter(pk=photo.pk).update(
        visible_to_field=True, uploaded_at=timezone.now() - timedelta(minutes=minutes)
    )
    return photo


def _open(photo) -> str:
    return reverse("attachments:photo_open", args=[photo.pk])


def test_the_photos_of_an_intervention_follow_one_another(login_client, item, bureau, technicien):
    """Dans l'ordre de la fiche ; « Fermer » revient à la fiche de la personne."""
    first = _photo(item, technicien, "avant.jpg", label="avant", minutes=9)
    second = _photo(item, technicien, "suite.jpg")
    attachments.add_attachment(item, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    for person, sheet in (
        (bureau, reverse("interventions:detail", args=[item.number]) + "#pieces-jointes"),
        (technicien, reverse("field:detail", args=[item.number]) + "#documents"),
    ):
        client = login_client(person)
        page = client.get(_open(first)).content.decode()
        assert "<h1>Avant</h1>" in page and "1 sur 2" in page and technicien.display_name in page
        assert f'src="{reverse("attachments:serve", args=[first.pk])}"' in page
        assert f'href="{_open(second)}" rel="next"' in page and 'rel="prev"' not in page
        assert f'href="{sheet}"' in page
        last = client.get(_open(second)).content.decode()
        assert "<h1>Photo</h1>" in last and 'rel="next"' not in last
        page = client.get(sheet.split("#")[0]).content.decode()
        assert f'href="{_open(first)}"' in page and f'href="{_open(second)}"' in page


def test_who_may_open_them(login_client, item, bureau, technicien, technicien_b):
    """Un autre ouvrier : 404. Une photo gardée par le bureau n'existe pas pour l'ouvrier, ni dans
    la suite des autres ; un document ou une photo retirée ne s'ouvre pas ainsi."""
    shown = _photo(item, technicien, "montree.jpg")
    hidden = _photo(item, bureau, "bureau.jpg", minutes=5)
    Attachment.objects.filter(pk=hidden.pk).update(visible_to_field=False)
    order = attachments.add_attachment(item, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    mine, office = login_client(technicien), login_client(bureau)
    assert login_client(technicien_b).get(_open(shown)).status_code == 404
    assert mine.get(_open(hidden)).status_code == 404
    page = mine.get(_open(shown)).content.decode()
    assert " sur " not in page and _open(hidden) not in page
    assert "2 sur 2" in office.get(_open(shown)).content.decode()
    assert office.get(_open(order)).status_code == 404
    attachments.remove_attachment(shown, actor=bureau)
    assert office.get(_open(shown)).status_code == 404
