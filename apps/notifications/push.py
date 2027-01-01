"""Envoi des notifications aux appareils (D-210, D-218 ; research.md R2, R3).

Le texte de l'appareil ne contient que le type et le numéro (FR-006), lus dans ``KINDS``.
Chaque envoi est chiffré pour l'appareil (``webpush``) et posté en parallèle, 8 à la fois au
plus, 5 s chacun et 8 s pour l'ensemble, par un transport remplaçable dans les tests ; les
redirections ne sont jamais suivies. 404 et 410 retirent l'appareil ; tout autre échec est
noté sur l'appareil, qui reste. Pas de nouvel essai : la cloche reste la référence (FR-002) et
l'alerte au bureau couvre une urgence sans réponse. Le journal ne contient que des nombres.

Après la validation, ``start`` lance un fil d'exécution court (non démon) : la page répond sans
attendre les services de notification, même lents ou en panne (revue technique, R12) ; un
processus qui s'arrête (gunicorn, tâche du serveur) attend ce fil. Les envois en parallèle sont de
simples fils : une réserve de fils (``ThreadPoolExecutor``) refuse tout nouvel envoi dès que le
processus se termine, et l'alerte serait perdue. La commande de la minute envoie elle-même
(``deferred`` puis ``deliver``). Sans clés, rien n'est envoyé, sans erreur.
"""

import http.client
import json
import logging
import queue
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from django.conf import settings
from django.db import connections
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import here_q

from . import webpush
from .models import GROUPED, KINDS, Device, Kind, Notification, kind_info

logger = logging.getLogger(__name__)

PARALLEL = 8
TIMEOUT = 5
DEADLINE = 8
# Durée de vie chez le service (Apple refuse un envoi sans TTL positif) : une heure pour une
# urgence, un jour pour le reste ; « Urgency » réveille le téléphone pour les urgences.
TTL_URGENT = 3600
TTL_NORMAL = 86400
TEST_TEXT = "Les notifications de Fildeau arrivent bien sur cet appareil."
NEW_TEXT = "Nouvelle notification"


@dataclass(frozen=True)
class Keys:
    private: object
    public: str
    subject: str


@lru_cache(maxsize=4)
def _load(public: str, private: str, subject: str) -> Keys | None:
    if not (public and private and subject) or not webpush.pair_is_valid(public, private):
        return None
    return Keys(webpush.load_private(webpush.b64decode(private)), public, subject)


def subject() -> str:
    """Sujet du jeton : l'adresse du site (première origine ``https`` de confiance)."""
    for origin in settings.CSRF_TRUSTED_ORIGINS:
        if origin.startswith("https://") and "*" not in origin:
            return origin.rstrip("/")
    return ""


def keys() -> Keys | None:
    """Clés du serveur (``fildeau push-setup``) ; ``None`` : les appareils ne reçoivent rien."""
    return _load(
        settings.FILDEAU_PUSH_PUBLIC_KEY.strip(),
        settings.FILDEAU_PUSH_PRIVATE_KEY.strip(),
        subject(),
    )


def push_text(kind: str, number: str) -> str:
    """Texte vers l'appareil : le type et le numéro, rien d'autre (FR-006) ; vide pour un type
    que cette version ne connaît pas (D-270)."""
    return kind_info(kind).device.format(number=number)


# Une décision de congé n'est pas toujours une réponse (constats R44-3 et R46-6, D-641) : le
# téléphone dit le geste d'après le début du texte de la cloche, jamais les dates ni le motif.
LEAVE_DEVICE = (
    ("Un congé vous a été ajouté", "Un congé vous a été ajouté"),
    ("Votre congé est retiré", "Votre congé a été retiré"),
    ("Votre absence est ajoutée", "Absence ajoutée"),
    ("Votre absence est retirée", "Absence retirée"),
    # Textes d'avant la recette R60-12, encore dans la cloche.
    ("Congé ajouté", "Un congé vous a été ajouté"),
    ("Congé retiré", "Votre congé a été retiré"),
    # Absence notée au planning (constat R28-11, D-642) : jamais le motif ni les jours.
    ("Absence ajoutée", "Absence ajoutée"),
    ("Absence retirée", "Absence retirée"),
)


def _device(notification: Notification, number: str) -> str:
    if notification.kind == Kind.LEAVE_DECISION:
        for start, said in LEAVE_DEVICE:
            if notification.text.startswith(start):
                return said
    # Fin annoncée trop tard par un sous-traitant : l'étape n'est pas encore en retard (R39-11).
    if notification.kind == Kind.WORKSITE_LATE and ", fin annoncée le " in notification.text:
        return f"Fin de chantier repoussée n° {number}"
    return push_text(notification.kind, number)


def _payload(body: str, url: str, tag: str) -> bytes:
    return json.dumps({"body": body, "url": url, "tag": tag}, ensure_ascii=False).encode()


def payload_for(notification: Notification) -> bytes:
    """Étiquette ``fildeau-<id>`` ; pour une ligne regroupée (messages d'un groupe, prises au
    dépôt : ``GROUPED``), ``fildeau-<id>-<nombre>`` : chaque élément alerte, même quand la ligne
    de la cloche est reprise (spec 012, research.md R4 ; spec 017, revue R5)."""
    if notification.intervention_id:
        number = notification.intervention.number
    else:
        number = notification.worksite.number if notification.worksite_id else ""
    tag = f"fildeau-{notification.pk}"
    if notification.kind in GROUPED:
        tag = f"{tag}-{notification.count}"
    return _payload(
        _device(notification, number),
        reverse("notifications:open", args=[notification.pk]),
        tag,
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Une redirection n'est jamais suivie : elle compte comme un échec (TM-021)."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http_post(url: str, headers: dict, body: bytes, timeout: float) -> int:
    """Transport réel : ``url`` vient de ``webpush.check_endpoint`` (https, hôte connu)."""
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


Transport = Callable[[str, dict, bytes, float], int]
_transport: list[Transport] = [http_post]


@contextmanager
def use_transport(transport: Transport) -> Iterator[None]:
    """Remplace le transport le temps d'un bloc (tests : faux service, aucun réseau)."""
    _transport.append(transport)
    try:
        yield
    finally:
        _transport.remove(transport)


@dataclass
class Report:
    sent: int = 0
    failed: int = 0
    removed: int = 0


def _post(device: Device, body: bytes, urgent: bool, found: Keys, now) -> int | None:
    if not webpush.check_endpoint(device.endpoint):
        return None
    try:
        encrypted = webpush.encrypt(body, device.p256dh, device.auth)
        headers = {
            "Authorization": webpush.vapid_header(
                device.endpoint, found.private, found.public, found.subject, now
            ),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL_URGENT if urgent else TTL_NORMAL),
            "Urgency": "high" if urgent else "normal",
        }
        return _transport[-1](device.endpoint, headers, encrypted, TIMEOUT)
    except OSError, ValueError, http.client.HTTPException:
        return None


def _post_all(jobs: list[tuple[Device, bytes, bool]], found: Keys, now) -> list[int | None]:
    """Le statut de chaque envoi, dans l'ordre ; ``None`` pour un échec ou un envoi pas fini à
    l'échéance. Des fils simples, qui marchent aussi pendant l'arrêt du processus."""
    statuses: list[int | None] = [None] * len(jobs)
    waiting: queue.SimpleQueue[int] = queue.SimpleQueue()
    for rank in range(len(jobs)):
        waiting.put(rank)
    over = threading.Event()

    def work() -> None:
        while not over.is_set():
            try:
                rank = waiting.get_nowait()
            except queue.Empty:
                return
            device, body, urgent = jobs[rank]
            try:
                statuses[rank] = _post(device, body, urgent, found, now)
            except Exception as error:  # un envoi raté n'arrête pas les autres
                logger.error("notifications web : un envoi raté (%s)", type(error).__name__)

    limit = time.monotonic() + DEADLINE
    # Démons : passé l'échéance, un service qui ne répond pas ne retient pas le processus.
    helpers = [
        threading.Thread(target=work, name="push-envoi", daemon=True)
        for _ in range(min(PARALLEL, len(jobs)))
    ]
    for helper in helpers:
        helper.start()
    for helper in helpers:
        helper.join(max(0.0, limit - time.monotonic()))
    over.set()
    return list(statuses)


def _send(jobs: list[tuple[Device, bytes, bool]], found: Keys) -> Report:
    report = Report()
    if not jobs:
        return report
    now = timezone.now()
    ok, failed, gone = set(), set(), set()
    for (device, _, _), status in zip(jobs, _post_all(jobs, found, now), strict=True):
        if status is not None and 200 <= status < 300:
            ok.add(device.pk)
        elif status in (404, 410):
            gone.add(device.pk)
        else:
            failed.add(device.pk)
    report.sent, report.removed = len(ok), len(gone)
    report.failed = len(failed)
    Device.objects.filter(pk__in=ok - gone).update(last_success_at=now)
    Device.objects.filter(pk__in=failed - ok - gone).update(last_failure_at=now)
    Device.objects.filter(pk__in=gone).delete()
    logger.info(
        "notifications web : %d envoyées, %d en échec, %d appareils retirés",
        report.sent,
        report.failed,
        report.removed,
    )
    return report


def deliver(notification_ids) -> Report:
    """Envoie ces notifications à chaque appareil de leur destinataire (comptes actifs)."""
    found = keys()
    ids = list(notification_ids)
    if found is None or not ids:
        return Report()
    notes = [
        note
        for note in Notification.objects.filter(here_q("recipient__"), pk__in=ids).select_related(
            "intervention", "worksite"
        )
        # Type écrit par une version suivante, lu après un retour arrière : rien vers les
        # appareils (D-270).
        if note.kind in KINDS
    ]
    devices: dict[int, list[Device]] = {}
    users = {note.recipient_id for note in notes}
    for device in Device.objects.filter(here_q("user__"), user_id__in=users):
        devices.setdefault(device.user_id, []).append(device)
    jobs = [
        (device, payload_for(note), kind_info(note.kind).urgent)
        for note in notes
        for device in devices.get(note.recipient_id, [])
    ]
    return _send(jobs, found)


def deliver_test(device_id: int) -> Report:
    """Notification d'essai vers un appareil (activation, bouton « Essayer ») : hors cloche."""
    found = keys()
    device = Device.objects.filter(here_q("user__"), pk=device_id).first()
    if found is None or device is None:
        return Report()
    body = _payload(TEST_TEXT, reverse("notifications:devices"), "fildeau-essai")
    return _send([(device, body, False)], found)


# Envoi après la validation --------------------------------------------------------------------

_state = threading.local()
MAX_TESTS = 2
_test_slots = threading.BoundedSemaphore(MAX_TESTS)


@contextmanager
def deferred() -> Iterator[list]:
    """Garde les notifications à envoyer au lieu de lancer un fil (commande de la minute)."""
    previous = getattr(_state, "deferred", None)
    _state.deferred = found = []
    try:
        yield found
    finally:
        _state.deferred = previous


@contextmanager
def inline() -> Iterator[None]:
    """Envoie dans le fil courant, sans fermer la connexion (tests sans vraie transaction)."""
    previous = getattr(_state, "inline", False)
    _state.inline = True
    try:
        yield
    finally:
        _state.inline = previous


def _run(function: Callable, argument, *, close: bool) -> None:
    try:
        function(argument)
    except Exception as error:  # le fil ne doit jamais tomber sans le dire
        logger.error("notifications web : envoi interrompu (%s)", type(error).__name__)
    finally:
        if close:
            connections.close_all()


def _spawn(function: Callable, argument) -> threading.Thread | None:
    if getattr(_state, "inline", False):
        _run(function, argument, close=False)
        return None
    thread = threading.Thread(
        target=_run, args=(function, argument), kwargs={"close": True}, name="push", daemon=False
    )
    thread.start()
    return thread


def start(notification_ids) -> threading.Thread | None:
    """Appelé après la validation (``services.notify``) : envoi hors de la requête (R12)."""
    ids = list(notification_ids)
    held = getattr(_state, "deferred", None)
    if held is not None:
        held.extend(ids)
        return None
    if not ids or keys() is None:
        return None
    return _spawn(deliver, ids)


def tests_busy() -> bool:
    """Deux essais partent déjà de ce processus : un de plus serait ignoré."""
    if _test_slots.acquire(blocking=False):
        _test_slots.release()
        return False
    return True


def _one_test(device_id: int) -> None:
    try:
        deliver_test(device_id)
    finally:
        _test_slots.release()


def start_test(device_id: int) -> threading.Thread | None:
    """Essai hors de la requête, deux à la fois au plus par processus (D-883) : au-delà, ignoré."""
    if keys() is None or not _test_slots.acquire(blocking=False):
        return None
    try:
        return _spawn(_one_test, device_id)
    except RuntimeError:  # fil refusé par le système : la place est rendue
        _test_slots.release()
        raise
