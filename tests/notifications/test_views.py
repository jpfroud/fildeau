"""Pages de la cloche, des appareils et des urgences, et leurs droits (spec 004, T008 à T011,
T017 à T020 ; contracts/routes.md). Tests négatifs : chacun ne voit que ce qui le concerne.
"""

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta

import pytest
from django.contrib.messages import get_messages
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.directory.models import Building
from apps.interventions import billing, meetings
from apps.interventions.models import Absence, Intervention, Priority, Status
from apps.interventions.planning import find_conflicts
from apps.notifications import services, urgent, views, views_urgent
from apps.notifications.models import (
    Device,
    Kind,
    Mode,
    Notification,
    NotificationSettings,
    State,
    UrgentDispatch,
)
from tests import factories, pages

pytestmark = pytest.mark.django_db

ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-fictif"
POINT = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
SIXTEEN = "BTBZMqHH6r4Tts7J_aSIgg"


def _notes(user, count, **extra):
    return Notification.objects.bulk_create(
        Notification(recipient=user, kind=Kind.ASSIGNED, text=f"Affectation n° {n}", **extra)
        for n in range(count)
    )


def _device(user, number=1):
    return Device.objects.create(
        user=user,
        endpoint=f"{ENDPOINT}-{number}",
        p256dh=POINT,
        auth=SIXTEEN,
        name="Chrome sur Android",
    )


def _messages(response) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def _send(intervention, worker, actor):
    intervention.refresh_from_db()
    return urgent.send_designated(
        intervention,
        worker=worker,
        start=time(9, 7),
        duration=60,
        message="Fuite au 2e",
        version=intervention.version,
        actor=actor,
    ).dispatch


def _propose(intervention, actor):
    intervention.refresh_from_db()
    return urgent.propose_to_team(
        intervention, duration=60, message="", version=intervention.version, actor=actor
    )


# Cloche (FR-002) --------------------------------------------------------------------------------


def test_the_bell_shows_nine_plus_and_says_the_number(login_client, technicien):
    _notes(technicien, 12)
    page = login_client(technicien).get(reverse("home")).content.decode()
    assert '<span class="bell-dot" aria-hidden="true">9+</span>' in page
    assert "12 notifications non lues" in page
    assert f'href="{reverse("notifications:list")}"' in page


def test_the_bell_without_unread_hides_its_dot(login_client, bureau):
    page = login_client(bureau).get(reverse("home")).content.decode()
    assert '<span class="bell-dot" hidden aria-hidden="true">0</span>' in page
    assert "Aucune notification non lue" in page


def test_the_bell_count_is_json_never_cached(login_client, technicien):
    _notes(technicien, 1)
    response = login_client(technicien).get(reverse("notifications:bell"))
    assert response.json() == {"unread": 1, "badge": "1", "spoken": "1 notification non lue"}
    assert response["Cache-Control"] == "no-store"


def test_a_visitor_is_sent_to_the_login_page(client):
    for name in ("notifications:list", "notifications:bell", "notifications:devices"):
        response = client.get(reverse(name))
        assert response.status_code == 302
        assert response["Location"].startswith("/connexion/")


# Liste (FR-003) -------------------------------------------------------------------------------


def _list_queries(client) -> int:
    client.get(reverse("notifications:list"))
    with CaptureQueriesContext(connection) as captured:
        response = client.get(reverse("notifications:list"))
    assert response.status_code == 200
    return len(captured)


def test_the_list_reads_a_fixed_number_of_times(login_client, bureau, technicien, request_for):
    client = login_client(technicien)
    job = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=1))
    few = _list_queries(client)
    for _ in range(3):
        _notes(technicien, 20, intervention=job)
    assert _list_queries(client) == few
    page = client.get(reverse("notifications:list")).content.decode()
    assert page.count('class="ntf-link"') == 50
    assert "?page=2" in page


def _row(page: str, text: str) -> str:
    """La rangée de la liste qui porte ``text``."""
    return next(row for row in page.split('<li class="ntf-item')[1:] if text in row)


def test_a_row_names_the_job_then_the_news_then_the_street(login_client, bureau, technicien):
    """T-A27 : l'objet du travail en titre, puis ce qui arrive (avec le jour) et la rue ; le point
    des non lues dans sa propre colonne, sur chaque rangée. Sans accès à l'intervention, le texte
    de la notification fait le titre, rien d'autre."""
    job = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=1))
    news = "Affectation n° 1 : demain, le matin"
    Notification.objects.create(
        recipient=technicien, kind=Kind.ASSIGNED, text=news, intervention=job
    )
    other = factories.intervention(bureau)
    Notification.objects.create(
        recipient=technicien, kind=Kind.ASSIGNED, text="Affectation n° 2", intervention=other
    )
    page = login_client(technicien).get(reverse("notifications:list")).content.decode()
    seen = _row(page, news)
    order = [
        seen.index('class="ntf-title"'),
        seen.index(escape(job.title)),
        seen.index('class="ntf-text"'),
        seen.index(news),
        seen.index(escape(job.location.building.street_line)),
    ]
    assert order == sorted(order)
    hidden = _row(page, "Affectation n° 2")
    assert re.search(r'class="ntf-title">.*Affectation n° 2</span>', hidden)
    assert escape(other.title) not in hidden and 'class="ntf-text"' not in hidden
    dot = '<span class="ntf-dot" aria-hidden="true"></span>'
    assert page.count(dot) == page.count('<li class="ntf-item') >= 2


def test_the_list_marks_unread_with_words_and_reads_all(login_client, technicien, technicien_b):
    _notes(technicien, 2)
    other = _notes(technicien_b, 1)[0]
    client = login_client(technicien)
    page = client.get(reverse("notifications:list")).content.decode()
    assert page.count("Non lue : </span>") == 2
    # Un petit lien au-dessus de la liste, plus un bouton (look-c n° 18).
    head = page[page.index('<h1 class="page-title i-bell">') : page.index('<ul class="ntf-list">')]
    assert '<button type="submit" class="link-button">Tout marquer comme lu</button>' in head
    assert client.get(reverse("notifications:read_all")).status_code == 405
    response = client.post(reverse("notifications:read_all"))
    assert response.status_code == 302
    assert not Notification.objects.filter(recipient=technicien, read_at__isnull=True).exists()
    other.refresh_from_db()
    assert other.read_at is None
    assert "Tout marquer comme lu" not in client.get(reverse("notifications:list")).content.decode()


def test_opening_goes_to_the_page_or_shows_the_text_alone(
    login_client, bureau, technicien, technicien_b
):
    day = timezone.localdate() + timedelta(days=2)
    job = factories.planned(bureau, [technicien], day)
    note = Notification.objects.get(recipient=technicien, kind=Kind.ASSIGNED)
    client = login_client(technicien)
    response = client.get(reverse("notifications:open", args=[note.pk]))
    assert response["Location"] == reverse("field:detail", args=[job.number])
    factories.planned(bureau, [technicien_b], day, intervention_=job)
    page = client.get(reverse("notifications:open", args=[note.pk])).content.decode()
    assert "Cette page n'est plus accessible depuis votre compte." in page
    assert job.title not in page
    assert (
        login_client(technicien_b).get(reverse("notifications:open", args=[note.pk])).status_code
        == 404
    )


# Appareils (FR-004, FR-005) ----------------------------------------------------------------------


def test_devices_page_without_server_keys_says_so(login_client, technicien):
    page = login_client(technicien).get(reverse("notifications:devices")).content.decode()
    assert "ne sont pas encore en service" in page
    assert "Recevez sur cet appareil" not in page  # T-A32 (D-394) : rien n'est promis
    assert 'data-key=""' in page
    assert "Aucun appareil" in page


def test_devices_page_lists_ones_own_devices(login_client, technicien, technicien_b, push_keys):
    _device(technicien)
    _device(technicien_b, 2)
    page = login_client(technicien).get(reverse("notifications:devices")).content.decode()
    assert f'data-key="{push_keys}"' in page
    assert "Recevez sur cet appareil" in page
    assert page.count('class="card ntf-device"') == 1
    assert "Activer sur cet appareil" in page


def test_devices_page_gives_only_digests_of_ones_own_devices(
    login_client, technicien, technicien_b, push_keys
):
    """Constat R58-1 : le script reconnaît l'appareil qu'on tient, déjà inscrit, et le dit à la
    place du bouton ; la page n'en donne que les empreintes, et seulement celles de la personne."""
    mine, other = _device(technicien), _device(technicien_b, 2)
    page = login_client(technicien).get(reverse("notifications:devices")).content.decode()
    digest = hashlib.sha256(mine.endpoint.encode()).hexdigest()
    assert f'data-endpoints="{digest}"' in page
    assert hashlib.sha256(other.endpoint.encode()).hexdigest() not in page
    assert mine.endpoint not in page and other.endpoint not in page
    assert 'data-state="active"' in page and "Cet appareil reçoit les notifications" in page


def test_the_lists_name_the_device_in_hand(login_client, technicien, technicien_b):
    """Constat R58-4 : chaque appareil de la liste porte l'empreinte de son adresse, et le lien de
    la cloche celles des appareils de la personne : le script nomme « Cet appareil » et cache le
    lien sur l'appareil qui reçoit déjà. Jamais les adresses, ni rien d'un autre compte."""
    mine, other = _device(technicien), _device(technicien_b, 2)
    client = login_client(technicien)
    digest = hashlib.sha256(mine.endpoint.encode()).hexdigest()
    devices = client.get(reverse("notifications:devices")).content.decode()
    assert f'data-endpoint="{digest}"' in devices and "Cet appareil</span>" in devices
    bell = client.get(reverse("notifications:list")).content.decode()
    assert f'class="hint ntf-devices-hint" data-endpoints="{digest}"' in bell
    for page in (devices, bell):
        assert hashlib.sha256(other.endpoint.encode()).hexdigest() not in page
        assert mine.endpoint not in page and other.endpoint not in page


def test_home_reminds_a_phone_that_gets_no_alerts(
    login_client, technicien, technicien_b, push_keys
):
    """Constat R48-5 (D-644) : en haut de l'accueil de qui intervient, une ligne cachée que
    devices.js montre quand l'appareil qu'on tient ne reçoit pas les alertes ; « Activer » ouvre
    « Notifications sur mes appareils ». Les empreintes de ses appareils seulement."""
    mine, other = _device(technicien), _device(technicien_b, 2)
    page = login_client(technicien).get(reverse("home")).content.decode()
    digest = hashlib.sha256(mine.endpoint.encode()).hexdigest()
    assert page.count(f'id="ntf-reminder" data-endpoints="{digest}" hidden') == 1
    assert "Les alertes n'arrivent pas sur" in page
    devices = reverse("notifications:devices")
    assert f'<a class="button" href="{devices}">Activer' in page
    assert hashlib.sha256(other.endpoint.encode()).hexdigest() not in page
    assert mine.endpoint not in page and other.endpoint not in page


def test_no_reminder_while_devices_cannot_receive(login_client, technicien):
    """Sans les clés du serveur, les appareils ne reçoivent rien : rien à activer."""
    page = login_client(technicien).get(reverse("home")).content.decode()
    assert 'id="ntf-reminder"' not in page


def test_the_reminder_is_only_on_the_home_of_whoever_intervenes(
    login_client, technicien, bureau, direction, push_keys
):
    """Ni sur « Mon planning », ni à l'accueil du bureau seul ; une seule fois à l'accueil d'une
    personne de la Direction qui intervient aussi (téléphone et ordinateur dans la même page)."""
    planning = login_client(technicien).get(reverse("field:planning")).content.decode()
    assert 'id="ntf-reminder"' not in planning
    assert 'id="ntf-reminder"' not in login_client(bureau).get(reverse("home")).content.decode()
    direction.is_field_worker = True
    direction.save(update_fields=["is_field_worker"])
    home = login_client(direction).get(reverse("home")).content.decode()
    assert home.count('id="ntf-reminder"') == 1


def test_subscribe_creates_the_device_and_sends_a_test(
    login_client, technicien, push_service, django_capture_on_commit_callbacks
):
    client = login_client(technicien)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(
            reverse("notifications:subscribe"),
            {"endpoint": ENDPOINT, "p256dh": POINT, "auth": SIXTEEN},
            HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 15) Chrome/131.0.0.0 Mobile Safari/537",
        )
    assert response.json() == {"ok": True}
    device = Device.objects.get(user=technicien)
    assert device.name == "Chrome sur Android"
    assert len(push_service.calls) == 1
    assert push_service.calls[0]["url"] == ENDPOINT


@pytest.mark.parametrize(
    "data",
    [
        {"endpoint": "https://192.0.2.10/push", "p256dh": POINT, "auth": SIXTEEN},
        {"endpoint": ENDPOINT, "p256dh": SIXTEEN, "auth": SIXTEEN},
        {"endpoint": ENDPOINT, "p256dh": POINT},
        {"endpoint": "x" * 1001, "p256dh": POINT, "auth": SIXTEEN},
    ],
)
def test_a_refused_subscription_is_a_plain_400(login_client, technicien, data):
    response = login_client(technicien).post(reverse("notifications:subscribe"), data)
    assert response.status_code == 400
    assert response.json() == {"ok": False, "message": views.REFUSED}
    assert not Device.objects.exists()


def test_test_and_remove_only_ones_own_device(login_client, technicien, technicien_b):
    mine, theirs = _device(technicien), _device(technicien_b, 2)
    client = login_client(technicien)
    for name in ("notifications:test", "notifications:remove"):
        assert client.post(reverse(name, args=[theirs.pk])).status_code == 404
        assert client.get(reverse(name, args=[mine.pk])).status_code == 405
    response = client.post(reverse("notifications:test", args=[mine.pk]))
    assert "Notification d'essai envoyée à « Chrome sur Android »." in _messages(response)[0]
    response = client.post(reverse("notifications:remove", args=[mine.pk]))
    assert response["Location"] == reverse("notifications:devices")
    assert list(Device.objects.all()) == [theirs]


def test_the_service_worker_is_served_at_the_root_without_cache(client):
    response = client.get(reverse("notifications:service_worker"))
    assert reverse("notifications:service_worker") == "/sw.js"
    assert response.status_code == 200
    assert response["Content-Type"] == "text/javascript; charset=utf-8"
    assert response["Cache-Control"] == "no-cache"
    assert b"showNotification" in response.content
    assert b'addEventListener("fetch"' not in response.content


def test_the_profile_links_to_the_devices(login_client, technicien):
    page = login_client(technicien).get(reverse("accounts:profile")).content.decode()
    assert f'href="{reverse("notifications:devices")}"' in page


# Envoi d'une urgence depuis la fiche du bureau (FR-014 à FR-017) ----------------------------------


def test_only_the_office_sends_an_urgency(login_client, technicien, open_request):
    client = login_client(technicien)
    url = reverse("notifications:dispatch", args=[open_request.number])
    assert client.get(url).status_code == 403
    assert client.post(url, {"mode": Mode.TEAM}).status_code == 403
    assert not UrgentDispatch.objects.exists()


def test_the_office_page_offers_to_send_then_shows_the_state(
    login_client, bureau, technicien, open_request
):
    client = login_client(bureau)
    detail = reverse("interventions:detail", args=[open_request.number])
    page = client.get(detail).content.decode()
    assert "Envoyer en urgence" in page
    url = reverse("notifications:dispatch", args=[open_request.number])
    form = client.get(url).content.decode()
    assert "Tom Terrain" in form
    open_request.refresh_from_db()
    response = client.post(
        url,
        {
            "mode": Mode.DESIGNATED,
            "worker": technicien.pk,
            "start": "09:07",
            "duration": 60,
            "message": "Fuite au 2e",
            "version": open_request.version,
        },
    )
    assert response["Location"] == detail
    assert _messages(response) == [
        f"Urgence {open_request.number} envoyée à Tom Terrain, aujourd'hui à 09:05. Le bureau "
        "est alerté s'il ne répond pas dans les 10 minutes.",
        # Aucun appareil inscrit : le bureau le lit aussitôt (constat R16-2).
        "Tom T. ne reçoit pas les notifications.",
    ]
    page = pages.as_read(client.get(detail).content.decode())
    assert "Envoyée à Tom T. · " in page
    assert "Renvoyer" in page
    assert "Nouvel envoi" in page


def test_a_stale_form_sends_nothing_and_says_so(login_client, bureau, technicien, open_request):
    client = login_client(bureau)
    response = client.post(
        reverse("notifications:dispatch", args=[open_request.number]),
        {"mode": Mode.TEAM, "duration": 60, "version": open_request.version + 1},
    )
    assert response.status_code == 200
    # La phrase finit par le lien « Ouvrir la dernière version » (liste C2, R26-7).
    assert views_urgent.STALE_DISPATCH in response.content.decode()
    assert not UrgentDispatch.objects.exists()


def test_the_answered_urgency_offers_to_start(login_client, bureau, technicien, open_request):
    """Constat R16-5 : l'urgence prise propose en grand « Démarrer l'intervention », qui démarre
    vraiment ; une fois démarrée, le bouton disparaît."""
    sent = urgent.send_designated(
        open_request,
        worker=technicien,
        start=time(9, 7),
        duration=60,
        message="",
        version=open_request.version,
        actor=bureau,
    )
    urgent.answer(sent.dispatch.pk, actor=technicien, accept=True)
    client = login_client(technicien)
    card = reverse("notifications:card", args=[sent.dispatch.pk])
    start = reverse("field:start", args=[open_request.number])
    page = client.get(card).content.decode()
    assert f'action="{start}"' in page
    assert "Démarrer l'intervention</button>" in page
    token = re.search(r'name="token" value="([^"]+)"', page).group(1)
    client.post(start, {"token": token})
    open_request.refresh_from_db()
    assert open_request.status == Status.EN_COURS
    assert f'action="{start}"' not in client.get(card).content.decode()


def test_the_office_reads_who_will_not_be_alerted(login_client, bureau, technicien_b, open_request):
    """Constat R16-2 : avant la proposition à l'équipe, après, et sur la fiche, le bureau lit
    qui ne sera pas averti ; plus rien quand chacun reçoit les notifications."""
    team = urgent.available_workers(timezone.now(), exclude=bureau)
    assert technicien_b in team
    for number, person in enumerate(team, start=1):
        if person != technicien_b:
            _device(person, number)
    silent = f"{services.name_of(technicien_b)} ne reçoit pas les notifications."
    client = login_client(bureau)
    url = reverse("notifications:dispatch", args=[open_request.number])
    assert silent in client.get(url).content.decode()
    data = {"mode": Mode.TEAM, "duration": 60, "message": "", "version": open_request.version}
    response = client.post(url, data)
    assert silent in _messages(response)
    detail = reverse("interventions:detail", args=[open_request.number])
    assert silent in client.get(detail).content.decode()
    _device(technicien_b, 99)
    assert silent not in client.get(detail).content.decode()


def test_the_names_of_who_is_not_alerted_end_with_one_dot(technicien, technicien_b):
    """R16-T1 : « Tom T. » finit déjà par un point."""
    said = urgent.unreached_text([technicien, technicien_b])
    assert said.endswith(f"{services.name_of(technicien_b).rstrip('.')}.")
    assert not said.endswith("..")


def test_an_urgent_request_to_plan_leads_with_the_urgency(login_client, bureau, open_request):
    """Constat R16-3 : une intervention urgente pas encore planifiée met la carte « Urgence » en
    tête, « Envoyer en urgence » en bouton bleu ; « Planifier » vient en second."""
    detail = reverse("interventions:detail", args=[open_request.number])
    send = reverse("notifications:dispatch", args=[open_request.number])
    client = login_client(bureau)
    page = client.get(detail).content.decode()
    assert 'class="button sheet-plan"' in page
    assert page.index('class="sheet-facts"') < page.index(f'href="{send}"')
    Intervention.objects.filter(pk=open_request.pk).update(priority=Priority.URGENT)
    page = client.get(detail).content.decode()
    assert 'class="button secondary sheet-plan"' in page
    assert f'<a class="button" href="{send}">Envoyer en urgence</a>' in page
    assert page.index(f'href="{send}"') < page.index('class="sheet-facts"')
    assert page.count(f'href="{send}"') == 1


def test_a_busy_worker_is_said_in_a_sentence(login_client, bureau, technicien, open_request):
    """Constat R16-1 : l'urgence envoyée à quelqu'un qui a déjà une intervention à cette heure le
    dit en une phrase, comme le planning ; jamais le texte du programme."""
    other = factories.planned(bureau, [technicien], timezone.localdate())
    url = reverse("notifications:dispatch", args=[open_request.number])
    data = {
        "mode": Mode.DESIGNATED,
        "worker": technicien.pk,
        "start": "09:07",
        "duration": 60,
        "message": "Fuite au 2e",
        "version": open_request.version,
    }
    response = login_client(bureau).post(url, data)
    assert response.status_code == 302
    shown = list(get_messages(response.wsgi_request))
    # La confirmation d'abord : une alerte avant elle se lit comme un envoi raté (R15-1, D-812).
    assert [message.level_tag for message in shown][:2] == ["success", "warning"]
    said = [message.message for message in shown]
    busy = f"Attention : {technicien.display_name} a déjà l'intervention {other.number} le "
    assert any(text.startswith(busy) for text in said), said
    for text in said:
        assert not any(code in text for code in ("<", "=", "datetime", "Conflict")), text
    open_request.refresh_from_db()
    conflicts = find_conflicts(open_request)
    assert conflicts and [str(c) for c in conflicts] == [c.message() for c in conflicts]


def test_the_form_asks_for_the_worker(login_client, bureau, technicien, open_request):
    url = reverse("notifications:dispatch", args=[open_request.number])
    data = {"mode": Mode.DESIGNATED, "duration": 60, "version": open_request.version}
    page = login_client(bureau).post(url, data).content.decode()
    assert "Choisissez l&#x27;intervenant qui reçoit l&#x27;urgence." in page
    assert "Indiquez l&#x27;heure de début." in page
    assert not UrgentDispatch.objects.exists()


def test_the_start_help_gives_an_example(login_client, bureau, technicien, open_request):
    # R-34 (relecture sur iPhone) : « inférieures » ne se comprenait pas ; le champ se cache
    # déjà quand l'urgence est proposée à l'équipe. Les noms des deux modes restent (D-204).
    url = reverse("notifications:dispatch", args=[open_request.number])
    page = login_client(bureau).get(url).content.decode()
    assert "Arrondie aux 5 minutes\u00a0: 10:07 devient 10:05." in page
    assert "inférieures" not in page
    assert "Un intervenant choisi" in page and "Proposer à l&#x27;équipe" in page


def test_without_field_accounts_the_form_explains_it(login_client, bureau, open_request):
    client = login_client(bureau)
    url = reverse("notifications:dispatch", args=[open_request.number])
    assert "Aucun compte n'intervient sur le terrain." in client.get(url).content.decode()
    data = {"mode": Mode.TEAM, "duration": 60, "version": open_request.version}
    page = client.post(url, data).content.decode()
    assert "Aucun intervenant n&#x27;est disponible" in page
    assert not UrgentDispatch.objects.exists()


def _dispatch_queries(client, url) -> int:
    client.get(url)
    with CaptureQueriesContext(connection) as captured:
        response = client.get(url)
    assert response.status_code == 200
    return len(captured)


def test_the_form_picks_the_worker_in_rows_like_the_staff_list(
    login_client, bureau, technicien, make_user, open_request
):
    """« Envoyer en urgence » (D-204) : le mode en contrôle segmenté ; chaque intervenant dans
    une rangée de la liste « Employés » (initiales, fonction, état du jour), nommée par son nom
    seul ; la rangée choisie le reste après une erreur ; des lectures en nombre fixe."""
    url = reverse("notifications:dispatch", args=[open_request.number])
    client = login_client(bureau)
    page = client.get(url).content.decode()
    assert 'class="switch urg-switch"' in page
    team = '>Proposer à l&#x27;équipe<span class="visually-hidden"> : le premier qui répond'
    assert team in page
    row = re.search(rf'value="{technicien.pk}" id="(id_worker_\d+)"', page)
    assert row
    worker_id = row.group(1)
    assert f'aria-labelledby="{worker_id}_nom"' in page
    # N-G1 (D-484) : la journée et l'absence d'appareil qui reçoit les notifications décrivent
    # aussi la rangée, entre la fonction et l'état du jour.
    described = f"{worker_id}_fonction {worker_id}_journee {worker_id}_notif {worker_id}_etat"
    assert f'aria-describedby="{described}"' in page
    assert f'<span class="person-title" id="{worker_id}_nom">Tom Terrain</span>' in page
    assert f'<span id="{worker_id}_fonction">Technicien</span>' in page
    assert 'class="status status--' in page
    assert '<span class="person-avatar person-ring" aria-hidden="true">TT</span>' in page
    data = {"mode": Mode.DESIGNATED, "worker": technicien.pk, "duration": 60}
    page = client.post(url, data | {"version": open_request.version}).content.decode()
    assert "Indiquez l&#x27;heure de début." in page
    assert f'value="{technicien.pk}" id="{worker_id}" checked' in page
    few = _dispatch_queries(client, url)
    for number in range(3):
        make_user(f"technicien.{number}", role="technicien", last_name=f"Renfort {number}")
    assert _dispatch_queries(client, url) == few


def test_the_form_says_who_is_away_now(login_client, bureau, technicien, open_request):
    """Un intervenant absent à cette minute reste dans la liste (le bureau peut l'appeler quand
    même), son nom suivi de « absent maintenant », lu avec le nom."""
    today = timezone.localdate()
    Absence.objects.create(
        worker=technicien,
        start_date=today,
        end_date=today,
        period="journee",
        reason="formation",
        created_by=bureau,
    )
    page = (
        login_client(bureau)
        .get(reverse("notifications:dispatch", args=[open_request.number]))
        .content.decode()
    )
    worker_id = re.search(rf'value="{technicien.pk}" id="(id_worker_\d+)"', page).group(1)
    assert f'aria-labelledby="{worker_id}_nom {worker_id}_absent"' in page
    assert f'<span class="urg-away" id="{worker_id}_absent">(absent maintenant)</span>' in page
    assert ">Absent aujourd&#x27;hui</span>" in page  # la pastille dit jusqu'à quand (D-421)


def test_a_person_in_a_meeting_is_not_said_away(
    login_client, bureau, technicien, open_request, monkeypatch
):
    """FR-009 de la spécification 025 (relecture de f4) : en séance, l'intervenant n'est pas
    « absent maintenant » ; sa pastille dit le rendez-vous. Horloge figée, pas la date du jour."""
    day = date(2027, 1, 13)
    moment = timezone.make_aware(datetime.combine(day, time(10)))
    monkeypatch.setattr(timezone, "now", lambda: moment)
    meetings.create_meeting(
        actor=bureau,
        people=[technicien],
        title="Séance fictive",
        kind="seance",
        start_date=day,
        end_date=None,
        slot="heure",
        start_time=time(9),
        end_time=time(11),
        place="",
        note="",
    )
    page = (
        login_client(bureau)
        .get(reverse("notifications:dispatch", args=[open_request.number]))
        .content.decode()
    )
    worker_id = re.search(rf'value="{technicien.pk}" id="(id_worker_\d+)"', page).group(1)
    assert f"{worker_id}_absent" not in page
    assert "(absent maintenant)" not in page
    assert "En rendez-vous" in page


def test_the_page_says_the_real_delay_and_puts_the_time_beside_the_people(
    login_client, bureau, technicien, open_request
):
    """N-F12 et N-G8 (look-c n° 6) : le délai réglé par la Direction en minutes ; l'heure, la
    durée et le message dans leur carte, à droite des personnes dès 1280 px."""
    urgent.set_alert_delay(15, actor=bureau)
    page = (
        login_client(bureau)
        .get(reverse("notifications:dispatch", args=[open_request.number]))
        .content.decode()
    )
    assert "Sans réponse après 15 minutes, tout le bureau est alerté." in page
    assert "délai réglé par la Direction, tout" not in page
    people, details = page.index('class="section urg-designated"'), page.index("urg-details")
    assert page.index('class="urg-columns"') < people < details
    assert 'class="field narrow urg-for-designated' in page[details : page.index("Durée estimée")]


def test_a_finished_request_is_no_longer_sent(login_client, bureau, open_request):
    factories.force_status(open_request, "terminee")
    response = login_client(bureau).get(
        reverse("notifications:dispatch", args=[open_request.number])
    )
    assert response["Location"] == reverse("interventions:detail", args=[open_request.number])
    assert "ne s'envoie plus en urgence" in _messages(response)[0]


def test_resend_and_withdraw_are_for_the_office(login_client, bureau, technicien, open_request):
    dispatch = _propose(open_request, bureau)
    for name in ("notifications:resend", "notifications:withdraw"):
        assert login_client(technicien).post(reverse(name, args=[dispatch.pk])).status_code == 403
    client = login_client(bureau)
    response = client.post(reverse("notifications:withdraw", args=[dispatch.pk]))
    assert "plus personne ne peut la prendre" in _messages(response)[0]
    response = client.post(reverse("notifications:resend", args=[dispatch.pk]))
    assert _messages(response)[-1] == urgent.NOT_WAITING


# Fiche réduite, réponse et prise (FR-018, FR-019, FR-026) -----------------------------------------


def test_the_card_is_only_for_who_received_it(
    login_client, bureau, technicien, technicien_b, open_request
):
    dispatch = _send(open_request, technicien, bureau)
    url = reverse("notifications:card", args=[dispatch.pk])
    for other in (technicien_b, bureau):  # le bureau suit l'urgence sur la fiche du bureau
        assert login_client(other).get(url).status_code == 404
    page = login_client(technicien).get(url).content.decode()
    assert "Fuite au 2e" in page
    assert "J'ai pris connaissance" in page
    assert "Je ne peux pas" in page
    pages.assert_absent(page, ("CHF", "Factur", "Régie Fictive", "Journal"))


def test_the_card_shows_the_contact_only_to_who_sees_the_sheet(
    login_client, bureau, technicien, technicien_b, request_for
):
    """Fiche de l'urgence bâtie comme celle du technicien (s1-08, D-203) : le créneau en
    pastille ; le contact sur place et « Appeler » pour la personne à qui elle est envoyée, qui
    voit déjà la fiche ; rien de lui dans une proposition encore ouverte (FR-026), puis tout pour
    celle qui la prend."""
    contact = factories.person(name="Camille Contact", phone="000 222 22 22")
    extra = {"onsite_contact": contact, "onsite_contact_role": "occupant"}
    sent = _send(request_for(subject="Robinet qui fuit", **extra), technicien, bureau)
    page = (
        login_client(technicien).get(reverse("notifications:card", args=[sent.pk])).content.decode()
    )
    assert "Contact occupant" in page
    assert 'href="tel:0002222222"' in page
    assert ">09:05–10:05<" in page
    assert "Rendez-vous : aujourd&#x27;hui, de 09:05 à 10:05" in page
    proposal = _propose(request_for(subject="Inondation", **extra), bureau)
    url = reverse("notifications:card", args=[proposal.pk])
    client = login_client(technicien_b)
    page = client.get(url).content.decode()
    assert "Dès que vous la prenez" in page
    for hidden in ("Camille Contact", "000 222 22 22", 'href="tel:', "Contact occupant"):
        assert hidden not in page
    client.post(reverse("notifications:take", args=[proposal.pk]))
    page = client.get(url).content.decode()
    assert "Elle est à vous" in page
    assert "Camille Contact" in page
    page = login_client(technicien).get(url).content.decode()
    assert "Déjà prise par Lou L." in page
    assert "Camille Contact" not in page


def test_the_card_shows_every_contact_only_to_who_sees_the_sheet(
    login_client, bureau, technicien, technicien_b, request_for
):
    """Chaque contact a son « Appeler » (D-872) ; aucun dans une proposition encore ouverte."""

    def job(subject):
        made = request_for(
            subject=subject, onsite_contact=factories.person(), onsite_contact_role="occupant"
        )
        second = factories.person(name="Paul Second", phone="000 444 44 44")
        made.more_contacts.create(person=second, role="autre", position=2)
        return made

    sent = _send(job("Robinet qui fuit"), technicien, bureau)
    page = login_client(technicien).get(reverse("notifications:card", args=[sent.pk]))
    assert b'href="tel:0000000000"' in page.content
    assert b'href="tel:0004444444"' in page.content
    proposal = _propose(job("Inondation"), bureau)
    page = login_client(technicien_b).get(reverse("notifications:card", args=[proposal.pk]))
    assert b"Paul Second" not in page.content
    assert b"tel:" not in page.content


def test_the_card_shows_the_concierge_only_without_a_contact(
    login_client, bureau, technicien, technicien_b, request_for
):
    """Sans contact sur place, le concierge de l'immeuble, aux mêmes conditions que le contact :
    rien dans une proposition encore ouverte (spéc. 023, FR-026)."""
    concierge = factories.person(name="Paul Concierge", phone="000 333 33 33")

    def at_building_with_concierge(**extra):
        job = request_for(**extra)
        Building.objects.filter(pk=job.location.building_id).update(concierge=concierge)
        return job

    sent = _send(at_building_with_concierge(subject="Robinet qui fuit"), technicien, bureau)
    page = login_client(technicien).get(reverse("notifications:card", args=[sent.pk]))
    page = page.content.decode()
    assert "Paul Concierge" in page
    assert 'href="tel:0003333333"' in page
    contact = factories.person(name="Camille Contact")
    extra = {"onsite_contact": contact, "onsite_contact_role": "occupant"}
    sent = _send(at_building_with_concierge(subject="Inondation", **extra), technicien_b, bureau)
    page = login_client(technicien_b).get(reverse("notifications:card", args=[sent.pk]))
    page = page.content.decode()
    assert "Camille Contact" in page
    assert "Paul Concierge" not in page
    proposal = _propose(at_building_with_concierge(subject="Fuite"), bureau)
    page = login_client(technicien).get(reverse("notifications:card", args=[proposal.pk]))
    assert b"Paul Concierge" not in page.content


def test_the_card_slot_is_the_planned_one(login_client, bureau, technicien, request_for):
    """Le créneau de la fiche de l'urgence est celui du planning : il finit au plus tard à 23:55
    (D-217), même quand la durée estimée irait plus loin."""
    late = request_for(subject="Fuite de nuit")
    late.refresh_from_db()
    sent = urgent.send_designated(
        late,
        worker=technicien,
        start=time(23, 20),
        duration=60,
        message="",
        version=late.version,
        actor=bureau,
    ).dispatch
    page = (
        login_client(technicien).get(reverse("notifications:card", args=[sent.pk])).content.decode()
    )
    assert ">23:20–23:55<" in page
    assert "Rendez-vous : aujourd&#x27;hui, de 23:20 à 23:55" in page
    # Le gabarit commun des champs (décision 4, look-c n° 19) : sans deux-points.
    assert (
        '<label for="id_reason">Pourquoi <span class="optional">(facultatif)</span></label>' in page
    )
    assert "pourquoi (facultatif)" not in page


def test_the_field_sheet_says_urgent_once(login_client, bureau, technicien):
    """Encadré « Urgence » de la fiche du technicien (D-206) : « Urgent » n'est dit qu'une fois,
    au titre ; ses boutons sont ceux de la fiche de l'urgence."""
    job = factories.intervention(bureau, subject="Fuite au plafond", priority="urgent")
    _send(job, technicien, bureau)
    page = login_client(technicien).get(reverse("field:detail", args=[job.number])).content.decode()
    assert page.count('class="badge urgent') == 1
    assert 'class="cta i-check-circle urg-ok"' in page
    assert "Je ne peux pas…" in page


def test_an_office_account_on_the_field_takes_a_proposal_too(
    login_client, bureau, make_user, open_request
):
    boss = make_user("bureau.terrain", first_name="Noé", last_name="Robinet", is_field_worker=True)
    dispatch = _propose(open_request, bureau)
    note = Notification.objects.get(recipient=boss, kind=Kind.URGENT_OFFER)
    client = login_client(boss)
    response = client.get(reverse("notifications:open", args=[note.pk]))
    assert response["Location"] == reverse("notifications:card", args=[dispatch.pk])
    assert "Je la prends" in client.get(response["Location"]).content.decode()
    response = client.post(reverse("notifications:take", args=[dispatch.pk]))
    assert response["Location"] == reverse("field:detail", args=[open_request.number])
    assert client.get(response["Location"]).status_code == 200


def test_answering_from_the_card(login_client, bureau, technicien, technicien_b, open_request):
    dispatch = _send(open_request, technicien, bureau)
    url = reverse("notifications:answer", args=[dispatch.pk])
    assert login_client(technicien_b).post(url, {"answer": "ok"}).status_code == 404
    client = login_client(technicien)
    response = client.post(url, {"answer": "peut-être"})
    assert _messages(response) == ["Choisissez votre réponse."]
    response = client.post(url, {"answer": "non", "reason": "Déjà sur un chantier"})
    assert response["Location"] == reverse("notifications:card", args=[dispatch.pk])
    dispatch.refresh_from_db()
    assert dispatch.state == State.DECLINED
    page = client.get(response["Location"]).content.decode()
    assert "Cette urgence n&#x27;est plus en cours." not in page
    assert "Vous avez répondu que vous ne pouvez pas" in page


def test_taking_from_the_card_then_too_late(
    login_client, bureau, technicien, technicien_b, open_request
):
    dispatch = _propose(open_request, bureau)
    url = reverse("notifications:take", args=[dispatch.pk])
    response = login_client(technicien).post(url)
    assert response["Location"] == reverse("field:detail", args=[open_request.number])
    assert _messages(response)[0].startswith(
        f"C'est noté : l'intervention {open_request.number} est à vous"
    )
    late = login_client(technicien_b)
    response = late.post(url)
    assert _messages(response) == ["Déjà prise par Tom T."]
    page = late.get(reverse("notifications:card", args=[dispatch.pk])).content.decode()
    assert "Déjà prise par Tom T.<" in page
    assert "Je la prends" not in page


@pytest.mark.parametrize("change", ["planifiee-avec-un-autre", "annulee", "envoyee-a-un-autre"])
def test_after_taking_closed_urgencies_show_nothing_more(
    login_client, bureau, technicien, technicien_b, open_request, change
):
    """Prise, puis le bureau la confie à un autre, l'annule ou l'envoie de nouveau : la fiche
    de la proposition ne montre plus rien de l'intervention à celui qui l'avait prise (FR-026,
    TM-023), ni « Elle est à vous »."""
    dispatch = _propose(open_request, bureau)
    client = login_client(technicien)
    client.post(reverse("notifications:take", args=[dispatch.pk]))
    url = reverse("notifications:card", args=[dispatch.pk])
    page = client.get(url).content.decode()
    assert "Elle est à vous" in page
    place = escape(open_request.location.building.street_line)
    assert place in page
    open_request.refresh_from_db()
    if change == "planifiee-avec-un-autre":
        tomorrow = timezone.localdate() + timedelta(days=1)
        factories.planned(bureau, [technicien_b], tomorrow, intervention_=open_request)
    elif change == "annulee":
        billing.apply(
            open_request,
            billing.CANCEL,
            actor=bureau,
            version=open_request.version,
            reason="Plus nécessaire",
        )
    else:
        _send(open_request, technicien_b, bureau)
    dispatch.refresh_from_db()
    assert dispatch.state in (State.CLOSED, State.REPLACED)
    page = client.get(url).content.decode()
    assert "Cette urgence n&#x27;est plus en cours." in page
    for hidden in ("Fuite sous", place, "Elle est à vous", "Ouvrir la fiche", "Je la prends"):
        assert hidden not in page


def test_only_recipients_take(login_client, bureau, technicien, make_user, open_request):
    dispatch = _propose(open_request, bureau)
    newcomer = make_user("technicien.nouveau", role="technicien")
    url = reverse("notifications:take", args=[dispatch.pk])
    assert login_client(newcomer).post(url).status_code == 404
    assert login_client(technicien).get(url).status_code == 405


# Encadrés des pages du planning (D-214) -----------------------------------------------------------


def test_the_field_pages_show_what_waits_for_an_answer(
    login_client, bureau, technicien, technicien_b, request_for
):
    designated = request_for(subject="Robinet qui fuit")
    _send(designated, technicien, bureau)
    _propose(request_for(subject="Inondation"), bureau)
    client = login_client(technicien)
    for name in ("home", "field:planning"):
        page = client.get(reverse(name)).content.decode()
        assert "Urgences à traiter" in page
        assert page.count('class="urg-waiting-link"') == 2
    detail = client.get(reverse("field:detail", args=[designated.number])).content.decode()
    assert "J'ai pris connaissance" in detail
    other = login_client(technicien_b).get(reverse("field:planning")).content.decode()
    assert other.count('class="urg-waiting-link"') == 1


def test_a_waiting_card_says_the_work_then_the_street_then_the_number(
    login_client, bureau, technicien, request_for
):
    """Décision 7 (look-c n° 9) : le travail en titre, la rue, le numéro en petit."""
    designated = request_for(subject="Robinet qui fuit")
    _send(designated, technicien, bureau)
    page = pages.as_read(login_client(technicien).get(reverse("home")).content.decode())
    card = page[page.index('class="urg-waiting-link"') :]
    card = card[: card.index("</a>")]
    work = card.index('<span class="urg-waiting-work">Robinet qui fuit</span>')
    street = card.index(
        f'<span class="urg-waiting-street">{designated.location.building.street_line}</span>'
    )
    number = card.index(
        f'<span class="urg-waiting-number">À confirmer · n° {designated.number}</span>'
    )
    assert work < street < number


def test_a_technician_never_gets_the_office_box(login_client, bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau)
    page = (
        login_client(technicien)
        .get(reverse("field:detail", args=[open_request.number]))
        .content.decode()
    )
    assert reverse("notifications:resend", args=[dispatch.pk]) not in page
    assert "Envoyer en urgence" not in page


# Délai d'alerte (FR-021, D-219) ------------------------------------------------------------------


def test_only_the_direction_sets_the_alert_delay(login_client, bureau, technicien):
    for user in (bureau, technicien):
        assert login_client(user).get(reverse("notifications:settings")).status_code == 403


@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("4", "Choisissez au moins 5 minutes."),
        ("61", "Choisissez au plus 60 minutes."),
        ("", "Indiquez un délai en minutes."),
        ("dix", "Indiquez un délai en minutes."),
    ],
)
def test_the_alert_delay_stays_between_5_and_60(login_client, direction, value, error):
    response = login_client(direction).post(
        reverse("notifications:settings"), {"alert_delay": value}
    )
    assert error in response.content.decode()
    assert NotificationSettings.load().alert_delay == 10


def test_the_direction_saves_the_alert_delay(login_client, direction):
    client = login_client(direction)
    page = client.get(reverse("notifications:settings")).content.decode()
    assert 'value="10"' in page
    assert ">Notifications<" in page  # onglet des paramètres
    response = client.post(reverse("notifications:settings"), {"alert_delay": "25"})
    assert response["Location"] == reverse("notifications:settings")
    assert NotificationSettings.load().alert_delay == 25


def test_the_bell_json_has_no_detail(login_client, bureau, technicien, open_request):
    _send(open_request, technicien, bureau)
    body = login_client(technicien).get(reverse("notifications:bell")).content.decode()
    assert json.loads(body)["unread"] == 1
    assert open_request.number not in body
