"""Qui est prêt sur le terrain (constat P50-2) : « Jamais connecté », « Alertes pas
activées », rien quand tout va bien ; dans « Employés », sur la fiche et pour « À faire pour
démarrer ». Données fictives."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Device
from apps.staff import getting_started, readiness

pytestmark = pytest.mark.django_db

POINT = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"


def _device(user):
    return Device.objects.create(
        user=user,
        endpoint=f"https://fcm.googleapis.com/fcm/send/appareil-fictif-{user.pk}",
        p256dh=POINT,
        auth="A" * 22,
        name="Chrome sur Android",
    )


def _logged_in(user):
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    return user


def test_the_list_and_the_fiche_say_who_is_not_ready(login_client, bureau, make_user):
    never = make_user("jamais.test", role="technicien", first_name="Jean", last_name="Jamais")
    silent = _logged_in(
        make_user("muet.test", role="technicien", first_name="Mia", last_name="Muette")
    )
    ready = _logged_in(
        make_user("pret.test", role="technicien", first_name="Paul", last_name="Prêt")
    )
    _device(ready)
    client = login_client(bureau)
    page = client.get(reverse("staff:list")).content.decode()
    assert page.count(readiness.NEVER_LOGGED_IN) == 1
    assert page.count(readiness.NO_ALERTS) == 1
    shown = {
        person.pk: client.get(reverse("staff:detail", args=[person.pk])).content.decode()
        for person in (never, silent, ready, bureau)
    }
    assert readiness.NEVER_LOGGED_IN in shown[never.pk]
    assert readiness.NO_ALERTS in shown[silent.pk]
    assert readiness.NEVER_LOGGED_IN not in shown[silent.pk]
    for pk in (ready.pk, bureau.pk):
        assert readiness.NEVER_LOGGED_IN not in shown[pk]
        assert readiness.NO_ALERTS not in shown[pk]


def test_the_start_step_counts_who_is_not_ready(make_user):
    assert readiness.alerts_step() == ""
    make_user("jamais.test", role="technicien")
    silent = _logged_in(make_user("muet.test", role="technicien"))
    make_user("bureau.seul.test", role="bureau")
    assert readiness.alerts_step() == "2 personnes du terrain n'ont pas activé leurs alertes."
    _device(silent)
    assert readiness.alerts_step() == "1 personne du terrain n'a pas activé ses alertes."
    # La ligne est inscrite dans « À faire pour démarrer », et mène à « Employés ».
    step = getting_started.step_called("alertes")
    assert step is not None and step.view == "staff:list"
