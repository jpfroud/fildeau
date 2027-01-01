"""Règles des groupes de discussion (spec 012) : seul module qui écrit dans leurs tables.

Toute écriture dans un groupe (message, ligne d'information, retrait, membres, nom, archivage)
prend d'abord le verrou de la ligne du groupe : les identifiants d'un groupe sont validés dans
leur ordre, si bien que « les messages après n » n'en oublie aucun (research.md R2). Le travail
lent d'un envoi (contrôle et réduction des photos, écriture des fichiers) se fait avant ce
verrou. Le journal note chaque geste sur un groupe par son identifiant et la personne concernée,
jamais le nom du groupe, le texte d'un message ni le nom d'un fichier (FR-022, revue R5).
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Value
from django.db.models.functions import Greatest, Lower
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.audit import record

from . import files, notify
from .access import can_manage
from .models import (
    MAX_NAME,
    MAX_TEXT,
    PAGE_SIZE,
    Event,
    Group,
    Kind,
    Membership,
    Message,
    MessageFile,
    ThumbsUp,
)

NAME_EMPTY = "Donnez un nom au groupe."
NAME_TOO_LONG = f"Le nom du groupe fait {MAX_NAME} caractères au plus."
NAME_TAKEN = "Ce nom est déjà pris par un groupe actif."
EMPTY = "Écrivez un message ou joignez un fichier."
TOO_LONG = f"Le message fait {MAX_TEXT} caractères au plus."
STALE_FORM = "Cet envoi a déjà servi : renvoyez votre message depuis la dernière version."
NOT_ACTIVE_ACCOUNT = "Seuls les comptes actifs peuvent être ajoutés."
NOT_A_MEMBER = "Cette personne n'est plus membre du groupe."
ARCHIVED = "Ce groupe est archivé : on ne peut plus y écrire."
# Sous-traitants (lot F11, FR-028) : les étapes d'un chantier décident de leur place dans son
# groupe ; aucun geste à la main ne les ajoute ni ne les retire.
SUBCONTRACTOR_BY_STEPS = (
    "Un sous-traitant rejoint le groupe de ses chantiers par les étapes : "
    "ajoutez-le à l'équipe d'une étape du chantier."
)
SUBCONTRACTOR_LEAVES_BY_STEPS = (
    "Un sous-traitant quitte le groupe de ses chantiers par les étapes : "
    "retirez-le de l'équipe de ses étapes."
)
# Conversation ouverte et utilisée : pas de notification pendant 30 s (research.md R3).
PRESENCE = timedelta(seconds=30)
# Nouveaux messages rendus par un rafraîchissement ; au-delà, le suivant part aussitôt.
POLL_LIMIT = 100
OBJECT_TYPE = "chat.group"


class Archived(Exception):
    """Le groupe est archivé : lecture seule (FR-004 ; 409 à l'envoi)."""


class Retracted(Exception):
    """Message retiré entre-temps (pouce, lot L7, revue R4) : la page le retire de l'écran, sans
    erreur."""


class WrongState(Exception):
    """Archiver un groupe déjà archivé, réactiver un groupe actif (400)."""


# Lecture -------------------------------------------------------------------------------------


@dataclass
class Reading:
    """Messages rendus (du plus ancien au plus récent) et ce que la page doit savoir."""

    messages: list
    older: bool = False  # des messages plus anciens existent
    newer: bool = False  # d'autres nouveaux messages attendent (rafraîchissement borné)
    last: int = 0  # plus grand identifiant montré (0 : rien)


def _rows(queryset):
    return queryset.select_related("author", "subject").prefetch_related("files")


def _with_days(messages, previous) -> None:
    """Chaque message sait s'il ouvre un jour (séparateur porté par ce message, revue R9) ;
    ``previous`` : l'heure du message qui précède le premier, ou None."""
    before = timezone.localdate(previous) if previous else None
    for message in messages:
        day = timezone.localdate(message.created_at)
        message.opens_day = day != before
        before = day


def history_start(membership):
    """Début de ce que voit ce membre (lot F11, revue R5, FR-018) : l'arrivée d'un sous-traitant
    dans le groupe (un retrait puis un nouvel ajout repartent du nouvel ajout) ; toute la
    conversation (``None``) pour le personnel. Sans lecture : l'appartenance est déjà lue."""
    return membership.added_at if membership.user.is_subcontractor else None


def _from(queryset, start):
    return queryset if start is None else queryset.filter(created_at__gte=start)


def latest(group, *, before=None, start=None) -> Reading:
    """Les 50 derniers messages, ou les 50 d'avant ``before`` (« Messages précédents ») ; à
    partir de ``start`` seulement s'il est donné (``history_start``)."""
    queryset = _from(Message.objects.filter(group=group), start)
    if before is not None:
        queryset = queryset.filter(id__lt=before)
    # Un de plus : il dit s'il en reste d'autres et porte l'heure du message d'avant.
    rows = list(_rows(queryset).order_by("-id")[: PAGE_SIZE + 1])
    older = len(rows) > PAGE_SIZE
    previous = rows[PAGE_SIZE].created_at if older else None
    messages = rows[:PAGE_SIZE][::-1]
    _with_days(messages, previous)
    return Reading(messages, older=older, last=messages[-1].id if messages else 0)


def is_older(message, *, start=None) -> bool:
    """Le message n'est plus parmi ceux que la conversation montre en s'ouvrant (``latest``)."""
    later = _from(Message.objects.filter(group=message.group_id, id__gt=message.id), start)
    return later[:PAGE_SIZE].count() == PAGE_SIZE


def after(group, after_id: int, *, start=None) -> Reading:
    """Les messages arrivés après ``after_id`` (rafraîchissement), avec leur séparateur de jour
    par rapport au message qui les précède vraiment (revue R9).

    Rien de nouveau : le dernier montré est le dernier message du groupe jusqu'à ``after_id``,
    jamais ``after_id`` lui-même (une page peut envoyer un nombre faux, revue R4)."""
    visible = _from(Message.objects.filter(group=group), start)
    rows = list(_rows(visible.filter(id__gt=after_id)).order_by("id")[: POLL_LIMIT + 1])
    newer = len(rows) > POLL_LIMIT
    messages = rows[:POLL_LIMIT]
    if not messages:
        last = visible.filter(id__lte=after_id).order_by("-id").values_list("id", flat=True).first()
        return Reading([], last=last or 0)
    previous = (
        visible.filter(id__lt=messages[0].id)
        .order_by("-id")
        .values_list("created_at", flat=True)
        .first()
    )
    _with_days(messages, previous)
    return Reading(messages, newer=newer, last=messages[-1].id)


def retracted_since(group, oldest_id: int, *, start=None) -> list[int]:
    """Messages retirés parmi ceux qu'une page affiche (à partir du plus ancien) : sans horloge,
    sans oubli (research.md R2)."""
    visible = _from(Message.objects.filter(group=group), start)
    return list(
        visible.filter(id__gte=oldest_id, retracted_at__isnull=False)
        .order_by("id")
        .values_list("id", flat=True)
    )


@transaction.atomic
def seen(membership, *, after_id=None) -> Reading:
    """Lecture d'une conversation par un membre qui l'a sous les yeux (revue R1) : à l'ouverture
    (les 50 derniers) ou à un rafraîchissement d'une page utilisée (les messages d'après).

    Dans cet ordre : (1) ligne de la cloche du groupe lue, (2) messages lus, (3) dernier message
    lu avancé jusqu'au dernier montré, jamais en arrière, et présence prolongée de 30 s. Une
    ligne de la cloche n'est ainsi jamais lue pour un message que la page n'a pas montré."""
    group, user = membership.group, membership.user
    # Son adhésion d'abord, comme ``post`` : lire sur un appareil et écrire sur l'autre au même
    # instant ne se bloquent pas l'un l'autre (D-903).
    Membership.objects.select_for_update().filter(pk=membership.pk).first()
    notify.group_read(group, user)
    start = history_start(membership)
    reading = (
        latest(group, start=start) if after_id is None else after(group, after_id, start=start)
    )
    Membership.objects.filter(pk=membership.pk).update(
        last_read_id=Greatest("last_read_id", Value(reading.last)),
        present_until=timezone.now() + PRESENCE,
    )
    return reading


def away(membership) -> None:
    """La page est cachée : les notifications de ce groupe reprennent tout de suite."""
    Membership.objects.filter(pk=membership.pk).update(present_until=None)


def set_muted(membership, muted: bool) -> None:
    """Notifications du groupe coupées ou rétablies, pour cette personne seule (FR-016)."""
    Membership.objects.filter(pk=membership.pk).update(muted=muted)


# Écriture : verrou, lignes d'information, journal ---------------------------------------------


def _lock(group) -> Group:
    return Group.objects.select_for_update().get(pk=group.pk)


def _require_active(group) -> None:
    if not group.is_active:
        raise Archived


def _require_manager(actor, group) -> None:
    membership = Membership.objects.filter(group=group, user=actor).first()
    if not can_manage(actor, membership):
        raise PermissionDenied


def _event(group, actor, event, *, subject=None, text="") -> Message:
    """Ligne d'information (« Camille R. a ajouté Lou F. ») ; elle compte pour l'ordre de la liste,
    jamais dans les non-lus."""
    line = Message.objects.create(
        group=group, author=actor, kind=Kind.EVENT, event=event, subject=subject, text=text
    )
    Group.objects.filter(pk=group.pk).update(last_message_at=line.created_at)
    return line


def _journal(action, *, actor, group, field="", value="") -> None:
    record(
        action,
        actor=actor,
        object_type=OBJECT_TYPE,
        object_id=group.pk,
        field=field,
        new_value=value,
    )


def clean_name(name) -> str:
    name = (name or "").strip()
    if not name:
        raise ValidationError(NAME_EMPTY)
    if len(name) > MAX_NAME:
        raise ValidationError(NAME_TOO_LONG)
    return name


def _name_taken(name: str, *, other_than=None) -> bool:
    """Un groupe actif porte déjà ce nom, sans tenir compte des majuscules (comme la contrainte)."""
    taken = Group.objects.alias(lowered=Lower("name")).filter(
        archived_at__isnull=True, lowered=Lower(Value(name))
    )
    if other_than is not None:
        taken = taken.exclude(pk=other_than.pk)
    return taken.exists()


def _named(write):
    """Écrit un nom dans un point de sauvegarde : deux personnes qui prennent le même nom au même
    instant reçoivent l'erreur du formulaire, jamais une erreur 500 (revue R8)."""
    try:
        with transaction.atomic():
            return write()
    except IntegrityError as error:
        if "chat_group_active_name_unique" in str(error):
            raise ValidationError(NAME_TAKEN) from error
        raise


def _add(group, user, actor, *, silent=False) -> Membership:
    """Membre ajouté (ou qui s'ajoute) : ligne d'information, lu jusqu'à elle (FR-002b).
    ``silent`` (la nuit, lot L7, D-514) : ``actor`` est la personne au nom de qui le groupe est
    tenu ; personne n'est prévenu et le journal n'a pas d'auteur."""
    if not user.is_active or user.has_left:
        raise ValidationError(NOT_ACTIVE_ACCOUNT)
    line = _event(group, actor, Event.ADDED, subject=user)
    # L'arrivée est l'heure de sa ligne : un sous-traitant voit la conversation à partir d'elle.
    membership = Membership.objects.create(
        group=group, user=user, added_by=actor, added_at=line.created_at, last_read_id=line.id
    )
    by = None if silent else actor
    _journal("chat.member_add", actor=by, group=group, field="member", value=user.pk)
    if user.pk != actor.pk and not silent:
        notify.member_added(group, user, actor)
    return membership


def _refuse_subcontractors(users) -> None:
    if any(user.is_subcontractor for user in users):
        raise ValidationError(SUBCONTRACTOR_BY_STEPS)


# Groupes et membres (US1, US5) ----------------------------------------------------------------


@transaction.atomic
def create_group(*, actor, name, members=()) -> Group:
    """Nouveau groupe du bureau (FR-001) : son auteur en est membre ; chaque autre membre est
    prévenu (« Ajout à un groupe », FR-017)."""
    if not actor.allows("office"):
        raise PermissionDenied
    _refuse_subcontractors(members)
    name = clean_name(name)
    if _name_taken(name):
        raise ValidationError(NAME_TAKEN)
    group = _named(lambda: Group.objects.create(name=name, created_by=actor))
    line = _event(group, actor, Event.CREATED)
    Membership.objects.create(group=group, user=actor, last_read_id=line.id)
    _journal("chat.create", actor=actor, group=group)
    for user in {user.pk: user for user in members if user.pk != actor.pk}.values():
        _add(group, user, actor)
    Membership.objects.filter(group=group, user=actor).update(
        last_read_id=group.messages.order_by("-id").values_list("id", flat=True).first()
    )
    return group


@transaction.atomic
def rename(group, *, actor, name) -> bool:
    """Nouveau nom (FR-002) ; journalisé sans l'ancien ni le nouveau nom (revue R5)."""
    group = _lock(group)
    _require_active(group)
    _require_manager(actor, group)
    name = clean_name(name)
    if name == group.name:
        return False
    if _name_taken(name, other_than=group):
        raise ValidationError(NAME_TAKEN)
    group.name = name
    _named(lambda: group.save(update_fields=["name"]))
    _event(group, actor, Event.RENAMED, text=name)
    _journal("chat.rename", actor=actor, group=group)
    return True


@transaction.atomic
def add_members(group, *, actor, users) -> list[Membership]:
    """Membres ajoutés par le bureau du groupe ou la Direction (FR-002) ; déjà membre : rien."""
    group = _lock(group)
    _require_active(group)
    _require_manager(actor, group)
    _refuse_subcontractors(users)
    present = set(Membership.objects.filter(group=group).values_list("user_id", flat=True))
    added = []
    for user in {user.pk: user for user in users}.values():
        if user.pk not in present:
            added.append(_add(group, user, actor))
    return added


@transaction.atomic
def remove_member(group, *, actor, user, even_archived=False) -> None:
    """Membre retiré (FR-002) : sa ligne d'appartenance est effacée ; la ligne d'information et
    le journal gardent la trace. Le dernier membre du bureau peut partir : la Direction peut
    toujours gérer les membres de tout groupe. ``even_archived`` : depuis le compte de la personne
    (FR-031), où ce qu'elle peut encore relire compte aussi."""
    group = _lock(group)
    if not even_archived:
        _require_active(group)
    _require_manager(actor, group)
    if user.is_subcontractor:
        raise ValidationError(SUBCONTRACTOR_LEAVES_BY_STEPS)
    deleted, _ = Membership.objects.filter(group=group, user=user).delete()
    if not deleted:
        raise ValidationError(NOT_A_MEMBER)
    _event(group, actor, Event.REMOVED, subject=user)
    _journal("chat.member_remove", actor=actor, group=group, field="member", value=user.pk)


@transaction.atomic
def join(group, *, actor) -> bool:
    """La Direction s'ajoute à un groupe actif (FR-002a, « a rejoint le groupe »)."""
    if not actor.allows("direction"):
        raise PermissionDenied
    group = _lock(group)
    _require_active(group)
    if Membership.objects.filter(group=group, user=actor).exists():
        return False
    _add(group, actor, actor)
    return True


@transaction.atomic
def archive(group, *, actor) -> None:
    """Archivage par la Direction (FR-004) : lecture seule, non-lus hors du menu."""
    if not actor.allows("direction"):
        raise PermissionDenied
    group = _lock(group)
    if not group.is_active:
        raise WrongState
    group.archived_at = timezone.now()
    group.archived_by = actor
    group.save(update_fields=["archived_at", "archived_by"])
    _event(group, actor, Event.ARCHIVED)
    _journal("chat.archive", actor=actor, group=group)


@transaction.atomic
def reactivate(group, *, actor) -> None:
    """Réactivation par la Direction (FR-004) ; refusée si un groupe actif a repris le nom."""
    if not actor.allows("direction"):
        raise PermissionDenied
    group = _lock(group)
    if group.is_active:
        raise WrongState
    if _name_taken(group.name):
        raise ValidationError(NAME_TAKEN)
    group.archived_at = None
    group.archived_by = None
    _named(lambda: group.save(update_fields=["archived_at", "archived_by"]))
    _event(group, actor, Event.REACTIVATED)
    _journal("chat.reactivate", actor=actor, group=group)


# Groupes liés à un chantier (lot F11, R6, D-308) ----------------------------------------------
#
# Appelés seulement par la réconciliation des sous-traitants (tests/test_boundaries.py), avec
# les lignes d'information, le journal et les notifications habituels, mais sans les contrôles
# « gère le groupe » ni « groupe actif » : un retrait d'équipe retire le sous-traitant tout de
# suite, même d'un groupe archivé (cloisonnement, TM-074).


@transaction.atomic
def linked_create(*, actor, name, members=(), on_behalf=None) -> Group:
    """Groupe lié (chantier, entreprise) : la personne qui a agi en est membre, comme pour toute
    création ; les autres membres (comptes actifs) sont ajoutés et prévenus. Sans personne (la
    nuit : groupe d'une entreprise enregistrée avant le lot L7, D-514) : lignes, « créé par »
    et « ajouté par » au nom de ``on_behalf`` (le schéma veut une personne), qui n'est membre
    que si son compte est actif ; personne n'est prévenu ; journal sans auteur. Un nom déjà pris
    lève l'erreur de la base dans ce point de sauvegarde : l'appelant essaie le suivant."""
    author = actor or on_behalf
    silent = actor is None
    group = Group.objects.create(name=clean_name(name), created_by=author)
    line = _event(group, author, Event.CREATED)
    if not silent or author.is_active:
        Membership.objects.create(group=group, user=author, last_read_id=line.id)
    _journal("chat.create", actor=actor, group=group)
    for user in {user.pk: user for user in members if user.pk != author.pk}.values():
        if user.is_active and not user.has_left:
            _add(group, user, author, silent=silent)
    Membership.objects.filter(group=group, user=author).update(
        last_read_id=group.messages.order_by("-id").values_list("id", flat=True).first()
    )
    return group


@transaction.atomic
def linked_add(group, *, actor, users) -> list[Membership]:
    """Membres ajoutés à un groupe lié, archivé ou non ; déjà membre ou désactivé : rien."""
    group = _lock(group)
    present = set(Membership.objects.filter(group=group).values_list("user_id", flat=True))
    return [
        _add(group, user, actor)
        for user in {user.pk: user for user in users}.values()
        if user.pk not in present and user.is_active and not user.has_left
    ]


@transaction.atomic
def linked_remove(group, *, actor, user) -> bool:
    """Membre retiré d'un groupe lié, archivé ou non ; rend False s'il n'en était pas membre."""
    group = _lock(group)
    deleted, _ = Membership.objects.filter(group=group, user=user).delete()
    if not deleted:
        return False
    _event(group, actor, Event.REMOVED, subject=user)
    _journal("chat.member_remove", actor=actor, group=group, field="member", value=user.pk)
    return True


@transaction.atomic
def linked_archive(group, *, actor=None) -> bool:
    """Archivage d'un groupe lié (groupe d'une entreprise dont plus aucun accès ne court, lot L7,
    D-513) : par un geste sur un compte, avec la ligne d'information et le journal au nom de la
    personne ; la nuit, sans personne (ni ligne, ni « archivé par », journal sans auteur).
    Déjà archivé : rien (False)."""
    group = _lock(group)
    if not group.is_active:
        return False
    group.archived_at = timezone.now()
    group.archived_by = actor
    group.save(update_fields=["archived_at", "archived_by"])
    if actor is not None:
        _event(group, actor, Event.ARCHIVED)
    _journal("chat.archive", actor=actor, group=group)
    return True


@transaction.atomic
def linked_reactivate(group, *, actor=None, name=None) -> bool:
    """Réactivation d'un groupe lié (D-513) ; ``name`` le renomme en même temps (son nom a été
    repris par un groupe actif). Nom pris : l'erreur de la base, dans le point de sauvegarde de
    l'appelant, qui essaie le suivant. Déjà actif : rien (False)."""
    group = _lock(group)
    if group.is_active:
        return False
    fields = ["archived_at", "archived_by"]
    if name is not None:
        group.name = clean_name(name)
        fields.append("name")
    group.archived_at = None
    group.archived_by = None
    group.save(update_fields=fields)
    if actor is not None:
        _event(group, actor, Event.REACTIVATED)
    _journal("chat.reactivate", actor=actor, group=group)
    return True


# Messages (US2, US4) -------------------------------------------------------------------------


@dataclass(frozen=True)
class Posted:
    message: Message
    created: bool
    names: tuple[str, ...] = ()  # fichiers écrits, à effacer si la requête échoue ensuite


def clean_text(text) -> str:
    """Retours à la ligne gardés (ceux du navigateur ramenés à un seul caractère) ; espaces
    de bord retirés : un message d'espaces seuls est vide."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def clean_token(token) -> uuid.UUID:
    try:
        return uuid.UUID(str(token))
    except ValueError:
        raise ValidationError(STALE_FORM) from None


def _replayed(group, author, token) -> Message | None:
    """Message déjà envoyé avec ce jeton ; d'un autre groupe : refus."""
    existing = Message.objects.filter(author=author, token=token).first()
    if existing is not None and existing.group_id != group.pk:
        raise ValidationError(STALE_FORM)
    return existing


def _recipients(group, author) -> list:
    """Membres à prévenir (FR-013) : comptes actifs, ni l'auteur, ni les notifications coupées,
    ni les personnes qui ont la conversation ouverte et utilisée (research.md R3)."""
    now = timezone.now()
    memberships = (
        Membership.objects.filter(here_q("user__"), group=group, muted=False)
        .exclude(user=author)
        .filter(Q(present_until__isnull=True) | Q(present_until__lte=now))
        .select_related("user")
        .order_by("user_id")
    )
    return [membership.user for membership in memberships]


def post(group, *, author, text="", uploads=(), token) -> Posted:
    """Envoi d'un message (D-234) : contrôles avant toute écriture, photos réduites avant le
    verrou du groupe, puis, sous le verrou, le message, ses fichiers et les notifications.

    Le jeton d'envoi rend un nouvel essai sans effet (research.md R7) : contrôlé d'abord (simple
    raccourci), puis relu sous le verrou ; deux essais simultanés ne créent qu'un message, et
    les fichiers du second sont effacés (revue R3)."""
    text = clean_text(text)
    uploads = list(uploads)
    token = clean_token(token)
    if len(text) > MAX_TEXT:
        raise ValidationError(TOO_LONG)
    if not text and not uploads:
        raise ValidationError(EMPTY)
    if len(uploads) > files.MAX_FILES:
        raise ValidationError(files.TOO_MANY)
    if not group.is_active:
        raise Archived
    existing = _replayed(group, author, token)
    if existing is not None:
        return Posted(existing, created=False)
    checked = files.check_all(uploads)
    written = files.write(files.prepare(uploads, checked))
    names = [name for name, _ in written]
    try:
        with transaction.atomic():
            return _store(group, author=author, text=text, token=token, written=written)
    except IntegrityError as error:
        files.delete(names)
        if "chat_message_author_token_unique" in str(error):
            raise ValidationError(STALE_FORM) from error
        raise
    except BaseException:
        files.delete(names)
        raise


def _store(group, *, author, text, token, written) -> Posted:
    group = _lock(group)
    _require_active(group)
    if not Membership.objects.filter(group=group, user=author).exists():
        raise PermissionDenied  # retiré pendant l'envoi
    existing = _replayed(group, author, token)
    if existing is not None:
        files.delete(name for name, _ in written)
        return Posted(existing, created=False)
    message = Message.objects.create(group=group, author=author, text=text, token=token)
    MessageFile.objects.bulk_create(
        MessageFile(
            message=message,
            file=name,
            original_name=checked.original_name,
            content_type=checked.content_type,
            size=checked.size,
            sha256=checked.sha256,
            position=position,
        )
        for position, (name, checked) in enumerate(written)
    )
    Group.objects.filter(pk=group.pk).update(last_message_at=message.created_at)
    Membership.objects.filter(group=group, user=author).update(
        last_read_id=Greatest("last_read_id", Value(message.id))
    )
    notify.message_posted(message, _recipients(group, author), author)
    return Posted(message, created=True, names=tuple(name for name, _ in written))


@transaction.atomic
def retract(group, message_id, *, actor) -> bool:
    """Retrait d'un message par son auteur (FR-012) : texte vidé, fichiers effacés de la base,
    puis du stockage une fois la transaction validée ; journalisé sans le contenu."""
    group = _lock(group)
    _require_active(group)
    message = (
        Message.objects.select_for_update()
        .filter(group=group, pk=message_id, kind=Kind.MESSAGE)
        .first()
    )
    if message is None:
        raise Message.DoesNotExist
    if message.author_id != actor.pk:
        raise PermissionDenied
    if message.is_retracted:
        return False
    names = list(message.files.values_list("file", flat=True))
    message.files.all().delete()
    ThumbsUp.objects.filter(message=message).delete()  # ses pouces partent avec lui (FR-030)
    message.text = ""
    message.retracted_at = timezone.now()
    message.save(update_fields=["text", "retracted_at"])
    _journal("chat.retract", actor=actor, group=group, field="message", value=message.pk)
    files.delete_after_commit(names)
    return True


# Pouce (lot L7, US7 ; FR-028 à FR-030, D-511, D-517) ------------------------------------------


def _thumbable(group, membership):
    """Messages du groupe que ce membre peut marquer : son historique, sans les lignes
    d'information."""
    return _from(Message.objects.filter(group=group), history_start(membership)).filter(
        kind=Kind.MESSAGE
    )


def can_thumb(membership, message_id) -> bool:
    """Le message existe pour ce membre (lecture seule, avant tout autre contrôle) : un message
    d'un autre groupe ou d'avant son arrivée répond 404, comme dans l'historique (D-565)."""
    return _thumbable(membership.group, membership).filter(pk=message_id).exists()


@transaction.atomic
def set_thumbs_up(membership, message_id, *, on: bool) -> bool:
    """Pouce d'un membre sur le message d'un autre : la demande porte l'état voulu (un renvoi ne
    l'inverse pas). Sous le verrou du groupe, comme le retrait : deux appuis simultanés font un
    seul pouce, et un pouce ne survit pas au retrait du message. Ni notification, ni non-lu, ni
    journal, ni changement de l'ordre des groupes (FR-030). Rend True si l'état a changé.

    Message d'un autre groupe, ligne d'information ou d'avant l'arrivée d'un sous-traitant :
    ``Message.DoesNotExist`` ; retiré : ``Retracted`` ; le sien, ou membre retiré entre-temps :
    ``PermissionDenied`` ; groupe archivé : ``Archived``."""
    group = _lock(membership.group)
    _require_active(group)
    if not Membership.objects.filter(group=group, user_id=membership.user_id).exists():
        raise PermissionDenied  # retiré du groupe entre-temps
    message = _thumbable(group, membership).filter(pk=message_id).first()
    if message is None:
        raise Message.DoesNotExist
    if message.is_retracted:
        raise Retracted
    if message.author_id == membership.user_id:
        raise PermissionDenied
    if on:
        _, created = ThumbsUp.objects.get_or_create(message=message, user_id=membership.user_id)
        return created
    deleted, _ = ThumbsUp.objects.filter(message=message, user_id=membership.user_id).delete()
    return bool(deleted)
