"""Groupes : création envoyée deux fois, envoi annulé après l'écriture de ses fichiers, lecture et
envoi d'une même personne au même instant (D-903). Données fictives."""

import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.chat import services, views_conversation
from apps.chat.models import Group, Message
from tests.files import pdf
from tests.locks import race

pytestmark = pytest.mark.django_db


def test_a_group_sent_twice_is_created_once(login_client, bureau):
    client = login_client(bureau)
    url = reverse("chat:create")
    token = str(client.get(url).context["form"]["token"].value())
    data = {"name": "Chantier Rive", "token": token}
    first, second = (client.post(url, data) for _ in range(2))
    group = Group.objects.get(name="Chantier Rive")
    there = reverse("chat:conversation", args=[group.pk])
    assert [first.url, second.url] == [there, there]
    # Une autre page, le même nom : toujours refusé.
    assert "name" in client.post(url, {"name": "Chantier Rive"}).context["form"].errors


@pytest.mark.django_db(transaction=True)
def test_a_cancelled_send_leaves_no_file(login_client, technicien, group, media, monkeypatch):
    def broken(*args):
        raise RuntimeError("panne fictive")

    monkeypatch.setattr(views_conversation, "_html", broken)
    client = login_client(technicien)
    client.raise_request_exception = False
    response = client.post(
        reverse("chat:send", args=[group.pk]),
        {"text": "", "files": [pdf("plan.pdf")], "token": str(uuid.uuid4())},
        headers={"accept": "application/json"},
    )
    assert response.status_code == 500 and not Message.objects.exists()
    assert not [path for path in media.rglob("*") if path.is_file()]


@pytest.mark.django_db(transaction=True)
def test_reading_and_writing_at_once_never_block_each_other(bureau, technicien, group):
    """Le téléphone lit pendant que l'ordinateur de la même personne envoie puis relit."""
    services.post(group, author=bureau, text="Avant", uploads=(), token=uuid.uuid4())
    membership = group.memberships.select_related("group", "user").get(user=technicien)

    def write():
        services.post(group, author=technicien, text="Réponse", uploads=(), token=uuid.uuid4())

    def write_then_read():
        write()
        return services.seen(membership)

    outcomes = race(write_then_read, lambda: services.seen(membership))
    assert outcomes["second"].messages[-1].text == "Réponse"


def test_reading_locks_the_membership_before_the_notifications(technicien, group):
    """Le même ordre que l'envoi : c'est lui qui empêche les deux de s'attendre l'un l'autre."""
    membership = group.memberships.select_related("group", "user").get(user=technicien)
    with CaptureQueriesContext(connection) as queries:
        services.seen(membership)
    written = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"] or q["sql"][:6] == "UPDATE"]
    assert "chat_membership" in written[0] and "FOR UPDATE" in written[0]
