"""Fichiers servis seulement par la vue, après contrôle des droits (FR-027, SC-004, CA-4).

En L1, seuls le Bureau et la Direction ouvrent les pièces jointes ; le technicien les
verra à partir de L2, seulement visibles et sur ses interventions.
"""

import re

import pytest
from django.urls import get_resolver, reverse

from apps.interventions import attachments
from apps.interventions.models import Intervention
from tests import factories, files

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def stored(bureau):
    request_ = factories.intervention(bureau)
    return attachments.add_attachment(request_, files.pdf("bon.pdf"), kind="bon", actor=bureau)


def _serve(client, attachment):
    return client.get(reverse("attachments:serve", args=[attachment.pk]))


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_office_gets_the_file_with_safe_headers(login_client, request, stored, role):
    response = _serve(login_client(request.getfixturevalue(role)), stored)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == files.PDF
    assert response["Content-Type"] == "application/pdf"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cache-Control"] == "no-store"
    assert response["Content-Disposition"].startswith("inline")
    assert "bon.pdf" in response["Content-Disposition"]


def test_technician_is_refused(login_client, technicien, stored):
    assert _serve(login_client(technicien), stored).status_code == 403
    for name in ("attachments:visibility", "attachments:remove"):
        response = login_client(technicien).post(reverse(name, args=[stored.pk]))
        assert response.status_code == 403, name
    number = stored.intervention.number
    url = reverse("interventions:attachments_add", args=[number])
    assert login_client(technicien).post(url).status_code == 403


def test_removed_or_unknown_attachment_is_not_found(login_client, bureau, stored):
    attachments.remove_attachment(stored, actor=bureau)
    client = login_client(bureau)
    assert _serve(client, stored).status_code == 404
    assert client.get(reverse("attachments:serve", args=[stored.pk + 1000])).status_code == 404


def test_missing_file_on_disk_is_not_found(login_client, bureau, stored):
    stored.file.storage.delete(stored.file.name)
    assert _serve(login_client(bureau), stored).status_code == 404


def test_nothing_is_served_under_media(login_client, bureau, stored):
    patterns = [str(p.pattern) for p in get_resolver().url_patterns]
    assert not any(p.startswith(("media", "^media")) for p in patterns)
    response = login_client(bureau).get(f"/media/{stored.file.name}")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "sent",
    ['../../etc/pa"ss\r\nwd.pdf', "C:\\Documents\\bon.pdf", "\u202ebon.pdf", "  .pdf"],
)
def test_file_name_is_sanitised(login_client, bureau, sent):
    request_ = factories.intervention(bureau)
    attachment = attachments.add_attachment(
        request_, files.pdf(sent), kind="document", actor=bureau
    )
    header = _serve(login_client(bureau), attachment)["Content-Disposition"]
    assert not re.search(r'[\r\n\\/"\u202e]', header.split("filename", 1)[1].strip('="'))
    assert header.endswith('.pdf"') or header.endswith(".pdf")


def test_without_office_rights_only_visible_attachments_are_open(technicien, bureau, monkeypatch):
    """Filet pour L2 : le technicien qui verra ses interventions ne verra pas le bon caché."""
    request_ = factories.intervention(bureau)
    hidden = attachments.add_attachment(request_, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    shown = attachments.add_attachment(
        request_, files.image("plan.png"), kind="document", actor=bureau
    )
    removed = attachments.add_attachment(
        request_, files.image("ancien.png"), kind="document", actor=bureau
    )
    attachments.remove_attachment(removed, actor=bureau)
    monkeypatch.setattr(
        attachments, "interventions_visible_to", lambda user: Intervention.objects.all()
    )
    assert list(attachments.attachments_visible_to(technicien)) == [shown]
    assert set(attachments.attachments_visible_to(bureau)) == {hidden, shown, removed}
