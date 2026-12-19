"""Type de notification inconnu de cette version (D-270, lot F5 « lecteurs d'abord »).

Une version suivante ajoute un type ; après un retour arrière (D-071), cette version-ci lit les
lignes que l'autre a écrites. La contrainte du type est retirée dans la transaction du test,
comme la base la laisse alors, puis une ligne d'un type inconnu est écrite : la liste, la page
de la notification, le texte de l'appareil et l'envoi aux appareils la lisent sans erreur.
Texte enregistré, aucun lien, jamais urgente, rien vers les appareils ; l'écriture
(``services.notify``) reste stricte.
"""

import json
import os

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.notifications import push, services, webpush
from apps.notifications.models import KINDS, Device, Kind, Notification, kind_info
from tests.notifications import crypto

pytestmark = pytest.mark.django_db

LATER_KIND = "later_version_kind"  # aucun type réel ne prendra ce nom
LATER_TEXT = "Chantier n° C-2026-001 : étape 2 en retard"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-fictif"


@pytest.fixture
def later_note(technicien):
    """Ligne d'un type que cette version ne connaît pas, écrite comme par la version suivante."""
    assert LATER_KIND not in KINDS
    constraint = next(
        item
        for item in Notification._meta.constraints
        if item.name == "notifications_notification_kind_valid"
    )
    # Retirée dans la transaction du test : la fin du test la remet (PostgreSQL).
    with connection.schema_editor() as editor:
        editor.remove_constraint(Notification, constraint)
    return Notification.objects.create(recipient=technicien, kind=LATER_KIND, text=LATER_TEXT)


def test_the_kind_reads_as_unknown_without_link_nor_urgency(later_note):
    info = later_note.info
    assert info is kind_info(LATER_KIND)
    assert (info.bell, info.device, info.target, info.urgent) == ("", "", "", False)
    assert kind_info(Kind.URGENT) is KINDS[Kind.URGENT]


def test_the_list_shows_the_stored_text(login_client, technicien, later_note):
    response = login_client(technicien).get(reverse("notifications:list"))
    assert response.status_code == 200
    page = response.content.decode()
    assert LATER_TEXT in page
    assert "ntf-item--urgent" not in page
    assert f'href="{reverse("notifications:open", args=[later_note.pk])}"' in page


def test_opening_it_shows_the_text_alone_and_marks_it_read(login_client, technicien, later_note):
    response = login_client(technicien).get(reverse("notifications:open", args=[later_note.pk]))
    assert response.status_code == 200
    page = response.content.decode()
    assert LATER_TEXT in page
    assert "Cette page n'est plus accessible depuis votre compte." in page
    later_note.refresh_from_db()
    assert later_note.read_at is not None


def test_the_bell_counts_it(login_client, technicien, later_note):
    response = login_client(technicien).get(reverse("notifications:bell"))
    assert response.status_code == 200
    assert json.loads(response.content)["unread"] == 1


def test_nothing_goes_to_the_devices(push_service, technicien, later_note):
    assert push.push_text(LATER_KIND, "2026-0042") == ""
    receiver = ec.generate_private_key(ec.SECP256R1())
    Device.objects.create(
        user=technicien,
        endpoint=ENDPOINT,
        p256dh=webpush.b64encode(crypto.point(receiver)),
        auth=webpush.b64encode(os.urandom(16)),
        name="Chrome sur Android",
        activated_at=timezone.now(),
    )
    known = Notification.objects.create(
        recipient=technicien, kind=Kind.LEAVE_DECISION, text="Congé : accepté"
    )
    report = push.deliver([later_note.pk, known.pk])
    assert report.sent == 1
    assert len(push_service.calls) == 1
    assert push_service.calls[0]["url"] == ENDPOINT


def test_writing_an_unknown_kind_stays_refused(bureau, technicien):
    with pytest.raises(KeyError):
        services.notify([technicien], LATER_KIND, actor=bureau)
    assert not Notification.objects.exists()
