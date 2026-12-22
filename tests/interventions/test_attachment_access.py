"""Fichiers servis seulement par la vue, après contrôle des droits (FR-027, SC-004, CA-4).

Le Bureau et la Direction ouvrent toutes les pièces jointes. Depuis L2, l'intervenant ouvre
celles marquées visibles, non retirées, des interventions planifiées qui lui sont affectées ;
pour tout le reste, la pièce n'existe pas pour lui (404).
"""

import re
from datetime import date

import pytest
from django.urls import get_resolver, reverse

from apps.interventions import attachments, services
from apps.interventions.planning import Appointment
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


def test_technician_cannot_manage_files_nor_open_others(login_client, technicien, stored):
    # Pas affecté à cette demande : la pièce n'existe pas pour lui.
    assert _serve(login_client(technicien), stored).status_code == 404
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


@pytest.fixture
def assigned_files(bureau, technicien):
    """Intervention planifiée pour le technicien : bon caché, plan montré par le bureau (D-643),
    photo retirée."""
    request_ = factories.planned(bureau, [technicien], date(2026, 12, 14))
    hidden = attachments.add_attachment(request_, files.pdf("bon.pdf"), kind="bon", actor=bureau)
    shown = attachments.add_attachment(
        request_, files.image("plan.png"), kind="document", actor=bureau, shown=True
    )
    removed = attachments.add_attachment(
        request_, files.image("ancien.png"), kind="document", actor=bureau
    )
    attachments.remove_attachment(removed, actor=bureau)
    return {"intervention": request_, "hidden": hidden, "shown": shown, "removed": removed}


def test_assigned_worker_opens_only_the_visible_files(login_client, technicien, assigned_files):
    client = login_client(technicien)
    response = _serve(client, assigned_files["shown"])
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == files.image_bytes()
    assert response["Cache-Control"] == "no-store"
    assert _serve(client, assigned_files["hidden"]).status_code == 404
    assert _serve(client, assigned_files["removed"]).status_code == 404
    assert list(attachments.attachments_visible_to(technicien)) == [assigned_files["shown"]]


def test_other_workers_and_removed_workers_get_nothing(
    login_client, bureau, technicien, technicien_b, assigned_files
):
    shown = assigned_files["shown"]
    assert _serve(login_client(technicien_b), shown).status_code == 404
    request_ = assigned_files["intervention"]
    services.plan_intervention(
        request_,
        appointment=Appointment.of(request_),
        workers=[technicien_b],
        version=request_.version,
        actor=bureau,
    )
    assert _serve(login_client(technicien), shown).status_code == 404
    assert _serve(login_client(technicien_b), shown).status_code == 200


def test_files_of_an_unplanned_intervention_stay_closed(login_client, bureau, technicien):
    request_ = factories.intervention(bureau)
    services.plan_intervention(
        request_, appointment=Appointment(), workers=[technicien], version=1, actor=bureau
    )
    shown = attachments.add_attachment(
        request_, files.image("plan.png"), kind="document", actor=bureau
    )
    assert _serve(login_client(technicien), shown).status_code == 404


def test_account_without_office_or_field_work_is_refused(login_client, make_user, stored):
    user = make_user("tech.bureau", role="technicien", is_field_worker=False)
    assert _serve(login_client(user), stored).status_code == 403


def test_office_sees_every_file_of_every_request(bureau, assigned_files):
    expected = {assigned_files[name] for name in ("hidden", "shown", "removed")}
    assert set(attachments.attachments_visible_to(bureau)) == expected
