"""Seul module qui crée des notifications (D-216), et leur lecture : pastille, liste, lien.

``notify`` écarte l'auteur du geste (FR-009) et les comptes inactifs, compose le texte de la
cloche depuis ``KINDS``, crée les lignes dans sa propre transaction (aussi quand il est appelé
après une validation, comme pour les congés) et programme l'envoi aux appareils après la
validation (``push.start``, revue technique R12).

À l'affichage, l'objet et l'adresse d'une intervention ne se lisent que si la personne la voit
encore (FR-003, FR-013) ; sinon la notification garde son texte, sans lien.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import IntegerField, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.chat.access import member_group_names, menu_unread
from apps.interventions.access import interventions_visible_to
from apps.interventions.colors import LOCK_NAMESPACE, short_name
from apps.interventions.meetings import visible_to as meetings_visible_to
from apps.interventions.planning import monday_of
from apps.stock import notify as stock
from apps.worksites.access import worksites_visible_to

from . import push, webpush
from .models import (
    CREW_KINDS,
    DIRECTION_KINDS,
    KINDS,
    MAX_DEVICES,
    MAX_TEXT,
    OFFICE_KINDS,
    RETENTION_DAYS,
    SUPERSEDES,
    TO_CHAT,
    TO_HOURS_REVIEW,
    TO_INTERVENTION,
    TO_LEAVE_REVIEW,
    TO_MAINTENANCE,
    TO_MEETING,
    TO_MY_HOURS,
    TO_MY_LEAVE,
    TO_OFFICE,
    TO_ORDERS,
    TO_STOCK_ARTICLE,
    TO_STOCK_MOVEMENTS,
    TO_TO_PLAN,
    TO_URGENT,
    TO_VEHICLE,
    TO_WORKSITE,
    Device,
    Kind,
    Notification,
    State,
    UrgentDispatch,
    chat_text,
    kind_info,
)

PAGE_SIZE = 50

# Verrou consultatif des lignes du dépôt (spec 017, revue « Architecture » n°6) : même espace
# que les couleurs et les phrases, clé mnémonique « STOC ».
LOCK_STOCK = 0x53544F43


def office_accounts():
    """Comptes actifs du bureau (Direction et Bureau) : alertes des urgences (FR-021)."""
    return get_user_model().objects.reachable().filter(role__in=(Role.DIRECTION, Role.BUREAU))


def direction_accounts():
    return get_user_model().objects.reachable().filter(role=Role.DIRECTION)


def with_devices(people) -> set[int]:
    """Comptes de ``people`` qui ont au moins un appareil inscrit : leurs alertes sonnent
    (constats R16-2, P50-2) ; une lecture, quel que soit le nombre de personnes."""
    return set(Device.objects.filter(user__in=people).values_list("user_id", flat=True))


def device_digest(endpoint: str) -> str:
    """Empreinte d'une adresse d'envoi : les pages la donnent, jamais l'adresse (constat R58-1)."""
    return hashlib.sha256(endpoint.encode()).hexdigest()


def device_digests(user) -> str:
    """Empreintes des appareils de la personne, pour ``data-endpoints`` : devices.js reconnaît
    l'appareil qu'on tient (constats R58-1, R58-4, R48-5)."""
    mine = Device.objects.filter(user=user).values_list("endpoint", flat=True)
    return " ".join(device_digest(endpoint) for endpoint in mine)


def name_of(user) -> str:
    """Prénom et initiale (« Noé R. ») : la façon de nommer quelqu'un dans une notification."""
    return short_name(user)


# Les sortes des groupes de ses chantiers (lot F11, FR-022) : avec celles des équipes des étapes
# (``CREW_KINDS``, spec 024, FR-015, TM-104), les seules qu'un sous-traitant reçoit ; jamais un
# dépannage, un entretien, un congé, un bon reçu ni la facturation.
GROUP_KINDS = frozenset({Kind.CHAT_MESSAGE, Kind.CHAT_ADDED})


# Ce que la personne sait à l'envoi (D-625) : planning des interventions, rendez-vous simples et
# équipes de chantier ; les autres lignes se lisent comme avant.
KNOWN_KINDS = frozenset(
    {
        Kind.ASSIGNED,
        Kind.REMOVED,
        Kind.MOVED,
        Kind.CANCELLED,
        Kind.REOPENED,
        Kind.MEETING_ADDED,
        Kind.MEETING_MOVED,
        Kind.MEETING_REMOVED,
    }
    | CREW_KINDS
)


def _known(kind, *, intervention, meeting, worksite) -> tuple[str, str]:
    """Objet et lieu tels que la personne les lit à l'envoi, gardés pour le jour où elle n'y aura
    plus accès (retrait, annulation : constats R27-3, R26-6, R32-2) ; jamais vers l'appareil."""
    if kind not in KNOWN_KINDS:
        return "", ""
    if intervention is not None:
        return intervention.title, intervention.location.building.street_line
    if meeting is not None:
        return meeting.title, meeting.place
    if worksite is not None:
        return worksite.name, worksite.building.street_line
    return "", ""


def notify(
    recipients,
    kind,
    *,
    actor,
    intervention=None,
    dispatch=None,
    leave=None,
    chat_group=None,
    worksite=None,
    vehicle_id=None,
    meeting=None,
    hours_day=None,
    facts: str = "",
    known: tuple[str, str] | None = None,
) -> list[Notification]:
    """Une notification par destinataire actif, jamais pour l'auteur du geste (FR-001, FR-009),
    ni pour un sous-traitant dont l'accès a pris fin ; à un sous-traitant, seulement les
    sortes des groupes (lot F11, R10) et celles des équipes de chantier (spec 024, FR-015)."""
    ids = {getattr(person, "pk", person) for person in recipients}
    ids.discard(getattr(actor, "pk", None))
    if not ids:
        return []
    if intervention is not None:
        number = intervention.number
    else:
        number = worksite.number if worksite is not None else ""
    text = KINDS[kind].bell.format(number=number, facts=facts)[:MAX_TEXT]
    if known is None:
        known = _known(kind, intervention=intervention, meeting=meeting, worksite=worksite)
    title, place = known[0][:MAX_TEXT], known[1][:MAX_TEXT]
    users = get_user_model().objects.reachable(timezone.localdate()).filter(pk__in=ids)
    if kind in CREW_KINDS:
        # Une étape n'est lue que par ceux qui interviennent encore sur le terrain (spec 024,
        # FR-015) : un employé à qui la Direction a retiré le terrain ne voit plus aucun chantier.
        users = users.filter(Q(is_field_worker=True) | Q(role=Role.SOUS_TRAITANT))
    elif kind not in GROUP_KINDS:
        users = users.staff()
    users = users.order_by("pk")
    with transaction.atomic():
        created = Notification.objects.bulk_create(
            Notification(
                recipient=user,
                kind=kind,
                intervention=intervention,
                dispatch=dispatch,
                leave=leave,
                chat_group=chat_group,
                worksite=worksite,
                vehicle_id=vehicle_id,
                meeting=meeting,
                hours_day=hours_day,
                text=text,
                title=title,
                place=place,
            )
            for user in users
        )
        _supersede(created)
    if created:
        pks = [note.pk for note in created]
        transaction.on_commit(lambda: push.start(pks))
    return created


def _supersede(created: list[Notification]) -> None:
    """La plus récente sur un même travail fait foi (FR-003, constat R60-6) : les précédentes de la
    même personne, encore non lues, passent en « lue », dans la même transaction. Rien ne s'efface.
    Une ligne que la personne est en train de lire est laissée : le planning n'attend pas après."""
    if not created or created[0].kind not in SUPERSEDES:
        return
    subject, kinds = SUPERSEDES[created[0].kind]
    target = getattr(created[0], f"{subject}_id")
    if target is None:
        return
    older = (
        Notification.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(
            recipient_id__in=[note.recipient_id for note in created],
            kind__in=kinds,
            read_at__isnull=True,
            **{f"{subject}_id": target},
        )
        .exclude(pk__in=[note.pk for note in created])
    )
    pks = list(older.values_list("pk", flat=True))
    if pks:
        Notification.objects.filter(pk__in=pks).update(read_at=timezone.now())


# Groupes de discussion (spec 012) ---------------------------------------------------------------


def _regroup(ids, kind, text_for, **target) -> list[Notification]:
    """Une seule ligne non lue par personne (et par groupe ou par article : ``target``) : reprise
    (nombre + 1, texte ``text_for(nombre)``, heure remise à maintenant), sinon créée (nombre 1).
    À appeler dans une transaction, sous le verrou qui sérialise ces regroupements (le groupe
    pour les messages, « STOC » pour le dépôt).

        destinataires ──┬── ligne non lue trouvée ──► nombre + 1, texte, heure (bulk_update)
                        └── aucune ─────────────────► nouvelle ligne, nombre 1 (bulk_create)

    Les lignes reprises sont verrouillées d'abord : une lecture simultanée (``mark_chat_read``,
    « Tout marquer comme lu ») passe avant (la ligne lue n'est pas reprise, une autre est
    créée) ou après (elle marque lue la ligne reprise) ; rien n'est perdu."""
    now = timezone.now()
    found = list(
        Notification.objects.select_for_update()
        .filter(kind=kind, read_at__isnull=True, recipient_id__in=ids, **target)
        .order_by("pk")
    )
    for note in found:
        note.count += 1
        note.text = text_for(note.count)
        note.created_at = now
    if found:
        Notification.objects.bulk_update(found, ["count", "text", "created_at"])
    missing = sorted(set(ids) - {note.recipient_id for note in found})
    created = Notification.objects.bulk_create(
        Notification(
            recipient_id=pk, kind=kind, count=1, text=text_for(1), created_at=now, **target
        )
        for pk in missing
    )
    return found + created


def notify_chat_message(message, recipients, actor) -> list[Notification]:
    """Chaque destinataire garde une seule ligne non lue par groupe (D-235) : reprise (nombre + 1,
    « 3 nouveaux messages », heure remise à maintenant), sinon créée ; puis un envoi à l'appareil
    par message, après la validation (research.md R4).

    Appelé dans la transaction de l'envoi, sous le verrou du groupe : deux envois d'un groupe ne
    se croisent pas (``_regroup``). Jamais pour un sous-traitant dont l'accès a pris fin (lot
    F11, R10)."""
    today = timezone.localdate()
    ids = {person.pk for person in recipients if person.still_here(today)}
    ids.discard(getattr(actor, "pk", None))
    if not ids:
        return []
    with transaction.atomic():
        touched = _regroup(ids, Kind.CHAT_MESSAGE, chat_text, chat_group_id=message.group_id)
    pks = [note.pk for note in touched]
    transaction.on_commit(lambda: push.start(pks))
    return touched


def notify_chat_added(group, user, actor) -> list[Notification]:
    """« Ajout à un groupe » pour la personne ajoutée (FR-017) ; jamais pour qui s'ajoute."""
    return notify([user], Kind.CHAT_ADDED, actor=actor, chat_group=group)


# Dépôt (spec 017) ---------------------------------------------------------------------------
#
# Appelées après la validation d'un mouvement, hors de toute transaction : chacune ouvre la sienne
# et y prend le verrou consultatif « STOC », puis relit au dépôt ce que la ligne va dire. Deux
# mouvements simultanés passent donc l'un après l'autre, et le dernier écrit ce qui est vrai.


def _lock_stock() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, LOCK_STOCK])


def stock_taken_text(count: int, undone: int, what: str) -> str:
    """Ligne des prises dans la cloche : « Prise au dépôt : 2 pce Joint 40 mm (Lou F.) » pour la
    première, « 3 prises au dépôt » ensuite (data-model.md §Notification). Une prise annulée le
    dit et ne compte plus (D-686) : « Prise au dépôt annulée : … », « 3 prises au dépôt, et 2
    annulées » ; 200 caractères au plus."""
    kept = count - undone
    if count <= 1:
        return f"Prise au dépôt{' annulée' if undone else ''} : {what}"[:MAX_TEXT]
    if not kept:
        return f"{count} prises au dépôt annulées"
    text = f"{kept} prise{'s' if kept > 1 else ''} au dépôt"
    return f"{text}, et {undone} annulée{'s' if undone > 1 else ''}" if undone else text


def _tell_cancelled(lines, what: str) -> None:
    """Ces lignes disent celles de leurs prises qui sont annulées en ce moment. Toutes le sont :
    la ligne ne demande plus rien et ne compte plus dans la pastille (D-686)."""
    told = []
    for line in lines:
        undone = stock.undone(line.stock_takes.values("pk"))
        if undone:
            line.text = stock_taken_text(line.count, undone, what)
            if undone == line.count and line.read_at is None:
                line.read_at = timezone.now()
            told.append(line)
    Notification.objects.bulk_update(told, ["text", "read_at"])


def notify_stock_taken(event) -> list[Notification]:
    """Une prise au dépôt (D-293) : pour chaque compte Direction actif sauf l'auteur, une seule
    ligne non lue (reprise : « 3 prises au dépôt », heure remise), puis un envoi à l'appareil
    par prise (``GROUPED``). La ligne garde les prises qu'elle annonce (``stock_takes``).

    Le verrou « STOC » sérialise les regroupements (deux prises simultanées : une ligne, nombre
    2) ; l'index unique partiel reste un filet de sûreté. Les envois partent à la validation."""
    ids = set(direction_accounts().exclude(pk=event.actor_id).values_list("pk", flat=True))
    if not ids:
        return []
    with transaction.atomic():
        _lock_stock()
        touched = _regroup(
            ids, Kind.STOCK_TAKEN, lambda count: stock_taken_text(count, 0, event.text)
        )
        announced = Notification.stock_takes.through
        announced.objects.bulk_create(
            announced(notification_id=note.pk, movement_id=event.take_id) for note in touched
        )
        _tell_cancelled(touched, event.text)
        pks = [note.pk for note in touched]
        transaction.on_commit(lambda: push.start(pks))
    return touched


def tell_stock_cancelled(event) -> None:
    """Une prise annulée : chaque ligne qui l'annonçait le dit, lue ou non, sans envoi à
    l'appareil ni nouvelle heure (D-686)."""
    with transaction.atomic():
        _lock_stock()
        lines = Notification.objects.select_for_update(of=("self",)).filter(
            stock_takes=event.take_id
        )
        _tell_cancelled(lines.order_by("pk"), event.text)


def notify_stock_low(article_id: int) -> list[Notification]:
    """Article passé à son seuil, ou sous zéro (FR-024) : chaque compte Direction actif, l'auteur
    du mouvement compris (D-291), a une seule ligne non lue pour cet article (D-687), et un envoi
    à l'appareil. Déjà remonté entre-temps : aucune alerte, comme ``tell_stock_changed``."""
    with transaction.atomic():
        _lock_stock()
        found = stock.alert(article_id)
        if found is None or not found.low:
            _follow_article(article_id, found)
            return []
        text = found.text[:MAX_TEXT]
        ids = set(direction_accounts().values_list("pk", flat=True))
        touched = _regroup(ids, Kind.STOCK_LOW, lambda _: text, stock_article_id=article_id)
        pks = [note.pk for note in touched]
        transaction.on_commit(lambda: push.start(pks))
    return touched


def tell_stock_changed(article_id: int) -> None:
    """Un article a changé (son stock, son seuil, son nom, son unité, son archivage) : sa ligne
    « À racheter » pas encore lue dit ce qu'il en est, sans envoi à l'appareil ni nouvelle heure ;
    lue, elle garde ce qu'elle disait ce jour-là (D-687)."""
    with transaction.atomic():
        _lock_stock()
        _follow_article(article_id, stock.alert(article_id))


def _follow_article(article_id: int, found: stock.Alert | None) -> None:
    if found is None:
        return
    values = {"text": found.text[:MAX_TEXT]}
    if not found.low:
        # Plus rien à racheter : la ligne le dit, et ne compte plus dans la pastille.
        values["read_at"] = timezone.now()
    Notification.objects.filter(
        kind=Kind.STOCK_LOW, stock_article_id=article_id, read_at__isnull=True
    ).update(**values)


# Heures (lot L6, D-543) -------------------------------------------------------------------------


def hours_changed_text(count: int, last: str) -> str:
    """Le dernier changement, et combien d'autres le même jour."""
    if count <= 1:
        return last[:MAX_TEXT]
    others = "1 autre changement" if count == 2 else f"{count - 1} autres changements"
    return f"{last} (et {others})"[:MAX_TEXT]


def notify_hours_changed(change, actor) -> Notification | None:
    """Heures d'une personne changées par le bureau : une seule notification pour les changements
    d'un même jour (D-543). Le premier crée la ligne et alerte l'appareil ; les suivants la
    reprennent (nombre + 1, dernier changement, heure remise, de nouveau non lue) sans alerter.

    Le verrou du compte de la personne sérialise deux changements simultanés. Jamais pour
    l'auteur du geste, ni pour un compte désactivé."""
    if change.worker_id == getattr(actor, "pk", None):
        return None
    now = timezone.now()
    today = timezone.localdate(now)
    with transaction.atomic():
        reachable = get_user_model().objects.reachable(today).staff()
        person = reachable.select_for_update(of=("self",)).filter(pk=change.worker_id).first()
        if person is None:
            return None
        midnight = timezone.make_aware(datetime.combine(today, time.min))
        note = (
            Notification.objects.select_for_update(of=("self",))
            .filter(recipient=person, kind=Kind.HOURS_CHANGED, created_at__gte=midnight)
            .order_by("-created_at", "-pk")
            .first()
        )
        if note is None:
            facts = hours_changed_text(1, change.text)
            created = notify(
                [person], Kind.HOURS_CHANGED, actor=actor, hours_day=change.day, facts=facts
            )
            return created[0] if created else None
        note.count += 1
        note.text = hours_changed_text(note.count, change.text)
        note.hours_day, note.created_at, note.read_at = change.day, now, None
        note.save(update_fields=["count", "text", "hours_day", "created_at", "read_at"])
    return note


def mark_chat_read(group, user) -> int:
    """Conversation lue : ses lignes non lues de la cloche aussi, par une mise à jour
    conditionnelle (research.md R4)."""
    return Notification.objects.filter(
        recipient=user,
        chat_group=group,
        kind__in=(Kind.CHAT_MESSAGE, Kind.CHAT_ADDED),
        read_at__isnull=True,
    ).update(read_at=timezone.now())


def forget_reserved(user) -> int:
    """Efface de la cloche les lignes que le rôle de ce compte ne reçoit plus (D-549) : il vient de
    quitter la Direction ou le Bureau (``apps/accounts/roles.py``). Combien l'ont été."""
    kinds = set()
    if user.role != Role.DIRECTION:
        kinds |= DIRECTION_KINDS
        if user.role != Role.BUREAU:
            kinds |= OFFICE_KINDS
    return _erase(Notification.objects.filter(recipient=user, kind__in=kinds))


def _erase(notes) -> int:
    """Efface ces lignes ; combien, sans compter les prises qu'elles annonçaient."""
    _, by_model = notes.delete()
    return by_model.get(Notification._meta.label, 0)


def unread_count(user) -> int:
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()


class _Counted(Subquery):
    """Nombre de lignes d'une requête, lu à l'intérieur d'une autre."""

    template = "(SELECT COUNT(*) FROM (%(subquery)s) AS counted)"
    output_field = IntegerField()


class _Summed(Subquery):
    """Somme de la colonne ``waiting`` d'une requête, lue à l'intérieur d'une autre."""

    template = "(SELECT COALESCE(SUM(waiting), 0)::bigint FROM (%(subquery)s) AS summed)"
    output_field = IntegerField()


def shell_counts(user) -> tuple[int, int]:
    """Notifications non lues (cloche) et messages non lus des groupes (pastille du menu), en une
    seule lecture de la base : chaque écran garde son budget de requêtes (D-042, SC-008)."""
    bell = Notification.objects.filter(recipient=user, read_at__isnull=True)
    chat = menu_unread(user)
    counts = (
        get_user_model()
        .objects.filter(pk=user.pk)
        .annotate(
            bell=_Counted(bell.order_by().values("pk")),
            chat=_Summed(chat),
        )
        .values_list("bell", "chat")
        .first()
    )
    return counts or (0, 0)


def mark_all_read(user) -> int:
    return Notification.objects.filter(recipient=user, read_at__isnull=True).update(
        read_at=timezone.now()
    )


@dataclass(frozen=True)
class Row:
    """Ligne de la liste (FR-003) : objet et lieu gardés à l'envoi (D-625) ; pour une ligne
    plus ancienne, lus seulement si la personne voit l'intervention (ou le chantier, lot F5)."""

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


def _meetings(user, notes) -> set[int]:
    """Rendez-vous que la personne voit encore (spécification 025, R7) ; aucune lecture sans
    eux."""
    ids = {note.meeting_id for note in notes if note.meeting_id}
    if not ids:
        return set()
    return set(meetings_visible_to(user).filter(pk__in=ids).values_list("pk", flat=True))


def _recipient_of(user, dispatch_ids) -> set[int]:
    return set(
        UrgentDispatch.objects.filter(pk__in=dispatch_ids, recipients=user).values_list(
            "pk", flat=True
        )
    )


def link(
    user,
    note: Notification,
    *,
    visible: set[int],
    received: set[int],
    groups=None,
    sites=frozenset(),
    meetings=frozenset(),
) -> str:
    """Page à ouvrir si la personne y a encore accès (FR-003, FR-013) ; vide sinon. ``groups`` :
    groupes de discussion dont elle est encore membre (``chat.access.member_group_names``) ;
    ``sites`` : chantiers qu'elle voit encore (lot F5) ; ``meetings`` : rendez-vous qu'elle voit
    encore (spécification 025)."""
    target = kind_info(note.kind).target
    if target == TO_MEETING:
        if note.meeting_id and note.meeting_id in meetings:
            return reverse("planning:meeting", args=[note.meeting_id])
        return ""
    if target == TO_CHAT:
        if note.chat_group_id and note.chat_group_id in (groups or {}):
            return reverse("chat:conversation", args=[note.chat_group_id])
        return ""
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
        # Une absence notée au planning : la semaine de ce jour, pour qui intervient encore
        # (constat R28-11, D-642).
        if note.hours_day and not note.leave_id:
            if not user.allows("field"):
                return ""
            return f"{reverse('field:week')}?semaine={monday_of(note.hours_day):%Y-%m-%d}"
        # L'année du congé : un congé de janvier saisi en décembre (constat R44-2).
        year = f"?annee={note.leave.start_date.year}" if note.leave_id else ""
        return f"{reverse('staff:my_leave')}{year}"
    if target == TO_ORDERS and user.allows("office"):
        return reverse("intake:inbox")
    # Entretiens périodiques (spec 014, revue technique R3) : bureau seulement.
    if target == TO_TO_PLAN and user.allows("office"):
        if note.intervention_id in visible:
            return reverse("interventions:detail", args=[number])
        return reverse("interventions:list")
    if target == TO_MAINTENANCE and user.allows("office"):
        return reverse("maintenance:list")
    # Heures (lot F6, FR-029) : les demandes pour la Direction, « Mes heures » pour qui
    # intervient encore ; sinon la notification se lit sans lien.
    if target == TO_HOURS_REVIEW and user.allows("direction"):
        return reverse("timesheets:requests")
    if target == TO_MY_HOURS and user.allows("field"):
        week = f"?semaine={monday_of(note.hours_day):%Y-%m-%d}" if note.hours_day else ""
        return f"{reverse('timesheets:mine')}{week}"
    # Dépôt (spec 017) : bureau seulement ; la fiche de l'article tant qu'il existe.
    if target == TO_STOCK_MOVEMENTS and user.allows("office"):
        return reverse("stock:movements")
    if target == TO_STOCK_ARTICLE and user.allows("office") and note.stock_article_id:
        return reverse("stock:article", args=[note.stock_article_id])
    # Géolocalisation (lot F12, FR-022) : la fiche du véhicule, pour le bureau et la Direction.
    if target == TO_VEHICLE and user.allows("office") and note.vehicle_id:
        return reverse("fleet:vehicle", args=[note.vehicle_id])
    return ""


def _groups(user, notes) -> dict[int, str]:
    """Noms des groupes de discussion de ces lignes dont la personne est encore membre : une
    lecture, par la porte de ``chat`` (revue technique de la spec 012, R7)."""
    ids = {note.chat_group_id for note in notes if note.chat_group_id}
    return member_group_names(user, ids) if ids else {}


def rows(user, notes) -> list[Row]:
    """Lignes de la liste, en un nombre fixe de lectures (la page en garde 50)."""
    notes = list(notes)
    visible, offers = _visible(user, notes)
    received = _recipient_of(user, {note.dispatch_id for note in notes if note.dispatch_id})
    groups = _groups(user, notes)
    sites = _worksites(user, notes)
    meetings = _meetings(user, notes)
    found = []
    for note in notes:
        url = link(
            user,
            note,
            visible=visible,
            received=received,
            groups=groups,
            sites=sites,
            meetings=meetings,
        )
        if note.chat_group_id:
            found.append(Row(note, url, title=groups.get(note.chat_group_id, "")))
            continue
        shown = note.intervention_id in visible or note.dispatch_id in offers
        intervention = note.intervention if shown else None
        if note.title or note.place:
            # Ce que la personne savait à l'envoi (D-625), qu'elle y ait encore accès ou non.
            title, place = note.title, note.place
        elif intervention is not None:
            title, place = intervention.title, intervention.location.building.street_line
        elif note.worksite_id in sites:
            title, place = note.worksite.name, note.worksite.building.street_line
        elif note.meeting_id in meetings:
            title, place = note.meeting.title, note.meeting.place
        else:
            title, place = "", ""
        found.append(Row(note, url, title=title, place=place))
    return found


def page_of(user, number):
    notes = Notification.objects.filter(recipient=user).select_related(
        "intervention__location__building", "worksite__building", "meeting", "leave"
    )
    return Paginator(notes, PAGE_SIZE).get_page(number)


def open_notification(user, pk: int) -> tuple[Notification, str]:
    """Marque lue et rend l'adresse de la page liée, vide si l'accès n'existe plus."""
    note = Notification.objects.select_related("intervention", "worksite", "meeting", "leave").get(
        pk=pk, recipient=user
    )
    if note.read_at is None:
        note.read_at = timezone.now()
        note.save(update_fields=["read_at"])
    visible, _ = _visible(user, [note])
    received = _recipient_of(user, [note.dispatch_id] if note.dispatch_id else [])
    groups = _groups(user, [note])
    sites = _worksites(user, [note])
    meetings = _meetings(user, [note])
    return note, link(
        user,
        note,
        visible=visible,
        received=received,
        groups=groups,
        sites=sites,
        meetings=meetings,
    )


def purge(now=None) -> str:
    """Crochet de la purge de nuit (D-177) : notifications de plus de 90 jours (FR-008) et
    appareils des comptes désactivés (FR-007). Rend la ligne du compte rendu (vide : rien)."""
    now = now or timezone.now()
    notes = _erase(Notification.objects.filter(created_at__lt=now - timedelta(days=RETENTION_DAYS)))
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


def forget_devices(user) -> int:
    """Retire tous les appareils d'un compte : ses sessions viennent d'être fermées (téléphone
    perdu, D-541) ou il vient d'être désactivé (FR-007). Combien l'ont été."""
    removed, _ = Device.objects.filter(user=user).delete()
    return removed


@transaction.atomic
def subscribe(user, *, endpoint: str, p256dh: str, auth: str, user_agent: str) -> Device:
    """Crée ou reprend l'appareil de cet abonnement (un abonnement = un compte, D-218) ; au plus
    10 appareils par compte, le plus ancien est retiré."""
    if not webpush.check_endpoint(endpoint) or not webpush.check_subscription(p256dh, auth):
        raise RefusedSubscription
    values = {
        "user": user,
        "p256dh": p256dh,
        "auth": auth,
        "name": device_name(user_agent)[:60],
        "activated_at": timezone.now(),
        "last_success_at": None,
        "last_failure_at": None,
    }
    # Deux envois du même appareil au même instant : le second reprend la ligne du premier.
    device, _ = Device.objects.update_or_create(endpoint=endpoint, defaults=values)
    extra = Device.objects.filter(user=user).order_by("-activated_at", "-pk")[MAX_DEVICES:]
    Device.objects.filter(pk__in=list(extra.values_list("pk", flat=True))).delete()
    return device
