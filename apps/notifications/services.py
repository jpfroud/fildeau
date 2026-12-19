"""Seul module qui crée des notifications (D-216), et leur lecture : pastille, liste, lien.

``notify`` écarte l'auteur du geste (FR-009) et les comptes inactifs, compose le texte de la
cloche depuis ``KINDS``, crée les lignes dans sa propre transaction (aussi quand il est appelé
après une validation, comme pour les congés) et programme l'envoi aux appareils après la
validation (``push.start``, revue technique R12).

À l'affichage, l'objet et l'adresse d'une intervention ne se lisent que si la personne la voit
encore (FR-003, FR-013) ; sinon la notification garde son texte, sans lien.
"""

import re
from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.interventions.access import interventions_visible_to
from apps.interventions.colors import short_name
from apps.worksites.access import worksites_visible_to

from . import push, webpush
from .models import (
    KINDS,
    MAX_DEVICES,
    MAX_TEXT,
    RETENTION_DAYS,
    TO_INTERVENTION,
    TO_LEAVE_REVIEW,
    TO_MY_LEAVE,
    TO_OFFICE,
    TO_URGENT,
    TO_WORKSITE,
    Device,
    Notification,
    State,
    UrgentDispatch,
    kind_info,
)

PAGE_SIZE = 50


def office_accounts():
    """Comptes actifs du bureau (Direction et Bureau) : alertes des urgences (FR-021)."""
    return get_user_model().objects.filter(is_active=True, role__in=(Role.DIRECTION, Role.BUREAU))


def direction_accounts():
    return get_user_model().objects.filter(is_active=True, role=Role.DIRECTION)


def name_of(user) -> str:
    """Prénom et initiale (« Noé R. ») : la façon de nommer quelqu'un dans une notification."""
    return short_name(user)


def notify(
    recipients,
    kind,
    *,
    actor,
    intervention=None,
    dispatch=None,
    leave=None,
    worksite=None,
    facts: str = "",
) -> list[Notification]:
    """Une notification par destinataire actif, jamais pour l'auteur du geste (FR-001, FR-009)."""
    ids = {getattr(person, "pk", person) for person in recipients}
    ids.discard(getattr(actor, "pk", None))
    if not ids:
        return []
    if intervention is not None:
        number = intervention.number
    else:
        number = worksite.number if worksite is not None else ""
    text = KINDS[kind].bell.format(number=number, facts=facts)[:MAX_TEXT]
    users = get_user_model().objects.filter(pk__in=ids, is_active=True).order_by("pk")
    with transaction.atomic():
        created = Notification.objects.bulk_create(
            Notification(
                recipient=user,
                kind=kind,
                intervention=intervention,
                dispatch=dispatch,
                leave=leave,
                worksite=worksite,
                text=text,
            )
            for user in users
        )
    if created:
        pks = [note.pk for note in created]
        transaction.on_commit(lambda: push.start(pks))
    return created


def unread_count(user) -> int:
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()


def mark_all_read(user) -> int:
    return Notification.objects.filter(recipient=user, read_at__isnull=True).update(
        read_at=timezone.now()
    )


@dataclass(frozen=True)
class Row:
    """Ligne de la liste (FR-003) : détails lus seulement si la personne voit l'intervention
    (ou le chantier, lot F5)."""

    notification: Notification
    url: str
    title: str = ""
    place: str = ""


def _visible(user, notes) -> tuple[set[int], set[int]]:
    """Interventions que la personne voit encore, et propositions ouvertes qu'elle a reçues."""
    interventions = {note.intervention_id for note in notes if note.intervention_id}
    visible = set(
        interventions_visible_to(user).filter(pk__in=interventions).values_list("pk", flat=True)
    )
    dispatches = {note.dispatch_id for note in notes if note.dispatch_id}
    offers = set(
        UrgentDispatch.objects.filter(
            pk__in=dispatches, state=State.PROPOSED, recipients=user
        ).values_list("pk", flat=True)
    )
    return visible, offers


def _worksites(user, notes) -> set[int]:
    """Chantiers que la personne voit encore (lot F5) ; aucune lecture sans eux."""
    ids = {note.worksite_id for note in notes if note.worksite_id}
    if not ids:
        return set()
    return set(worksites_visible_to(user).filter(pk__in=ids).values_list("pk", flat=True))


def _recipient_of(user, dispatch_ids) -> set[int]:
    return set(
        UrgentDispatch.objects.filter(pk__in=dispatch_ids, recipients=user).values_list(
            "pk", flat=True
        )
    )


def link(
    user, note: Notification, *, visible: set[int], received: set[int], sites=frozenset()
) -> str:
    """Page à ouvrir si la personne y a encore accès (FR-003, FR-013) ; vide sinon."""
    target = kind_info(note.kind).target
    if target == TO_WORKSITE and note.worksite_id in sites:
        return reverse("worksites:detail", args=[note.worksite.number])
    number = note.intervention.number if note.intervention_id else ""
    if target == TO_URGENT and note.dispatch_id in received:
        return reverse("notifications:card", args=[note.dispatch_id])
    if target in (TO_INTERVENTION, TO_URGENT, TO_OFFICE) and note.intervention_id in visible:
        if user.allows("office"):
            return reverse("interventions:detail", args=[number])
        if target != TO_OFFICE:
            return reverse("field:detail", args=[number])
    if target == TO_LEAVE_REVIEW and user.allows("direction"):
        return reverse("staff:leave")
    if target == TO_MY_LEAVE:
        return reverse("staff:my_leave")
    return ""


def rows(user, notes) -> list[Row]:
    """Lignes de la liste, en un nombre fixe de lectures (la page en garde 50)."""
    notes = list(notes)
    visible, offers = _visible(user, notes)
    received = _recipient_of(user, {note.dispatch_id for note in notes if note.dispatch_id})
    sites = _worksites(user, notes)
    found = []
    for note in notes:
        url = link(user, note, visible=visible, received=received, sites=sites)
        shown = note.intervention_id in visible or note.dispatch_id in offers
        intervention = note.intervention if shown else None
        if intervention is not None:
            title, place = intervention.title, intervention.location.building.street_line
        elif note.worksite_id in sites:
            title, place = note.worksite.name, note.worksite.building.street_line
        else:
            title, place = "", ""
        found.append(Row(note, url, title=title, place=place))
    return found


def page_of(user, number):
    notes = Notification.objects.filter(recipient=user).select_related(
        "intervention__location__building", "worksite__building"
    )
    return Paginator(notes, PAGE_SIZE).get_page(number)


def open_notification(user, pk: int) -> tuple[Notification, str]:
    """Marque lue et rend l'adresse de la page liée, vide si l'accès n'existe plus."""
    note = Notification.objects.select_related("intervention", "worksite").get(
        pk=pk, recipient=user
    )
    if note.read_at is None:
        note.read_at = timezone.now()
        note.save(update_fields=["read_at"])
    visible, _ = _visible(user, [note])
    received = _recipient_of(user, [note.dispatch_id] if note.dispatch_id else [])
    sites = _worksites(user, [note])
    return note, link(user, note, visible=visible, received=received, sites=sites)


def purge(now=None) -> str:
    """Crochet de la purge de nuit (D-177) : notifications de plus de 90 jours (FR-008) et
    appareils des comptes désactivés (FR-007). Rend la ligne du compte rendu (vide : rien)."""
    now = now or timezone.now()
    notes, _ = Notification.objects.filter(
        created_at__lt=now - timedelta(days=RETENTION_DAYS)
    ).delete()
    devices, _ = Device.objects.filter(user__is_active=False).delete()
    if not notes and not devices:
        return ""
    return f"Notifications effacées : {notes} ; appareils retirés : {devices}."


# Appareils ------------------------------------------------------------------------------------

BROWSERS = (
    (re.compile(r"EdgA?/|EdgiOS/"), "Edge"),
    (re.compile(r"SamsungBrowser/"), "Samsung Internet"),
    (re.compile(r"OPR/|Opera"), "Opera"),
    (re.compile(r"Firefox/|FxiOS/"), "Firefox"),
    (re.compile(r"Chrome/|CriOS/"), "Chrome"),
    (re.compile(r"Safari/"), "Safari"),
)
SYSTEMS = (
    (re.compile(r"iPhone"), "iPhone"),
    (re.compile(r"iPad"), "iPad"),
    (re.compile(r"Android"), "Android"),
    (re.compile(r"Windows"), "Windows"),
    (re.compile(r"Macintosh|Mac OS X"), "Mac"),
    (re.compile(r"Linux"), "Linux"),
)


def device_name(user_agent: str) -> str:
    """Nom lisible tiré du navigateur (« Safari sur iPhone ») ; jamais l'en-tête entier."""
    user_agent = user_agent or ""
    browser = next((name for pattern, name in BROWSERS if pattern.search(user_agent)), "")
    system = next((name for pattern, name in SYSTEMS if pattern.search(user_agent)), "")
    if browser and system:
        return f"{browser} sur {system}"
    return browser or system or "Navigateur"


class RefusedSubscription(ValueError):
    """Adresse ou valeurs d'abonnement refusées (400, sans détail technique)."""


@transaction.atomic
def subscribe(user, *, endpoint: str, p256dh: str, auth: str, user_agent: str) -> Device:
    """Crée ou reprend l'appareil de cet abonnement (un abonnement = un compte, D-218) ; au plus
    10 appareils par compte, le plus ancien est retiré."""
    if not webpush.check_endpoint(endpoint) or not webpush.check_subscription(p256dh, auth):
        raise RefusedSubscription
    device = Device.objects.select_for_update().filter(endpoint=endpoint).first()
    now = timezone.now()
    if device is None:
        device = Device(endpoint=endpoint)
    device.user = user
    device.p256dh, device.auth = p256dh, auth
    device.name = device_name(user_agent)[:60]
    device.activated_at = now
    device.last_success_at = device.last_failure_at = None
    device.save()
    extra = Device.objects.filter(user=user).order_by("-activated_at", "-pk")[MAX_DEVICES:]
    Device.objects.filter(pk__in=list(extra.values_list("pk", flat=True))).delete()
    return device
