"""Ce que les pages des groupes affichent d'un message (FR-006, FR-007) : auteur, initiales,
séparateur de jour, ligne d'information, aperçu de la liste. Tout reste du texte : les gabarits
l'échappent ; seul le texte d'un message passe par ``text.linkify`` (FR-010)."""

from datetime import timedelta

from django.db.models import F, Max
from django.utils import timezone
from django.utils.text import Truncator, capfirst

from apps.core.templatetags.texts import long_date
from apps.interventions.colors import initials, short_name

from .models import Event, Message, ThumbsUp

PREVIEW_LENGTH = 70
# Pouce (lot L7, FR-029, D-517) : noms écrits sous la bulle, deux au plus, puis « et n autres » ;
# la liste entière au survol et pour les lecteurs d'écran.
SHOWN_NAMES = 2
NO_THUMBS = {"count": 0, "mine": False, "names": "", "shown": ""}
# Notifications du groupe (FR-016, R53-2) : le bouton et la phrase sous l'en-tête, les mêmes pour
# une page rechargée et pour le script.
MUTE_BUTTONS = {True: "Rétablir les notifications", False: "Couper les notifications"}
MUTE_LINES = {
    True: "Notifications coupées pour ce groupe : les nouveaux messages comptent quand même dans "
    "les non-lus.",
    False: "Notifications de ce groupe rétablies.",
}


def access_ended(user) -> bool:
    """Cette personne n'entre plus dans l'application : compte fermé, ou lendemain de la fin
    d'accès d'un sous-traitant. La règle de la connexion (``User.allows``), jamais une copie."""
    return not user.allows("authenticated")


def no_longer_reading(people) -> str:
    """« Carlo C. ne lit plus ce groupe : son accès est terminé. » (R40-3, D-704) : la ligne
    au-dessus du champ ; deux noms au plus, puis « et n autres »."""
    names = sorted(
        (short_name(person) for person in people if access_ended(person)), key=str.casefold
    )
    if not names:
        return ""
    if len(names) == 1:
        return f"{names[0]} ne lit plus ce groupe : son accès est terminé."
    rest = len(names) - SHOWN_NAMES
    if rest > 0:
        who = f"{', '.join(names[:SHOWN_NAMES])} et {rest} autre{'s' if rest > 1 else ''}"
    else:
        who = " et ".join(names)
    return f"{who} ne lisent plus ce groupe : leur accès est terminé."


def day_label(day, today) -> str:
    """« Aujourd'hui », « Hier », sinon la forme longue « Lundi 14.12.2026 » (D-393)."""
    if day == today:
        return "Aujourd'hui"
    if day == today - timedelta(days=1):
        return "Hier"
    return capfirst(long_date(day))


def event_text(message) -> str:
    """Texte d'une ligne d'information : « Camille R. a ajouté Lou F. »."""
    who = short_name(message.author)
    themselves = message.subject_id == message.author_id
    match message.event:
        case Event.CREATED:
            return f"{who} a créé le groupe"
        case Event.ADDED:
            if themselves:
                return f"{who} a rejoint le groupe"
            return f"{who} a ajouté {short_name(message.subject)}"
        case Event.REMOVED:
            if themselves:
                return f"{who} a quitté le groupe"
            return f"{who} a retiré {short_name(message.subject)}"
        case Event.RENAMED:
            return f"{who} a renommé le groupe : {message.text}"
        case Event.ARCHIVED:
            return f"{who} a archivé le groupe"
        case Event.REACTIVATED:
            return f"{who} a réactivé le groupe"
    return who


def decorate(messages, *, viewer, people=(), read=None) -> list:
    """Prépare chaque message pour ``chat/_message.html`` : le sien ou non, nom court, initiales
    (distinctes parmi les personnes du groupe), jour, heure, ligne d'information. ``read`` : le
    dernier message lu avant cette ouverture ; la ligne « Nouveaux messages » précède le premier
    non lu d'après lui (R40-2, D-706), avec la règle des non-lus de ``unread``."""
    authors = {message.author_id: message.author for message in messages}
    authors.update({person.pk: person for person in people})
    badges = initials(authors.values())
    today = timezone.localdate()
    for message in messages:
        local = timezone.localtime(message.created_at)
        message.mine = message.author_id == viewer.pk
        message.who = short_name(message.author)
        message.badge = badges.get(message.author_id, "")
        message.time = local.strftime("%H:%M")
        message.day = day_label(local.date(), today) if getattr(message, "opens_day", False) else ""
        message.line = event_text(message) if message.is_event else ""
        message.opens_new = False
    shown = [m for m in messages if not m.is_event and not m.is_retracted]
    states = thumbs([m.pk for m in shown], viewer=viewer)
    for message in shown:
        message.thumbs = states.get(message.pk, NO_THUMBS)
    if read is not None:
        new = next((m for m in shown if m.pk > read and not m.mine), None)
        if new is not None:
            new.opens_new = True
    return list(messages)


def _thumb_state(names: list[str], *, mine: bool) -> dict:
    """Nombre, le sien ou non, noms (tous) et noms écrits (deux, puis « et n autres »)."""
    shown = ", ".join(names[:SHOWN_NAMES])
    rest = len(names) - SHOWN_NAMES
    if rest == 1:
        shown += " et 1 autre"
    elif rest > 1:
        shown += f" et {rest} autres"
    return {"count": len(names), "mine": mine, "names": ", ".join(names), "shown": shown}


def _states(rows, viewer) -> dict[int, dict]:
    """États des pouces par message, dans l'ordre où ils ont été mis ; « Vous » pour le sien."""
    names: dict[int, list[str]] = {}
    mine: set[int] = set()
    for row in rows:
        own = row.user_id == viewer.pk
        if own:
            mine.add(row.message_id)
        names.setdefault(row.message_id, []).append("Vous" if own else short_name(row.user))
    return {pk: _thumb_state(found, mine=pk in mine) for pk, found in names.items()}


def _thumb_rows(queryset):
    return queryset.select_related("user").order_by("created_at", "pk")


def thumbs(message_ids, *, viewer) -> dict[int, dict]:
    """Pouces de ces messages (une lecture) ; un message retiré n'en a jamais, même laissés en
    base par une version antérieure (FR-030, revue A6)."""
    ids = list(message_ids)
    if not ids:
        return {}
    rows = ThumbsUp.objects.filter(message_id__in=ids, message__retracted_at__isnull=True)
    return _states(_thumb_rows(rows), viewer)


def thumbs_since(group, oldest_id: int, *, viewer, start=None) -> dict[str, dict]:
    """Pouces des messages qu'une page affiche (à partir du plus ancien), pour le
    rafraîchissement : sans horloge ni oubli, comme les retraits (FR-029) ; une lecture."""
    rows = ThumbsUp.objects.filter(
        message__group=group,
        message__id__gte=oldest_id,
        message__retracted_at__isnull=True,
    )
    if start is not None:
        rows = rows.filter(message__created_at__gte=start)
    return {str(pk): state for pk, state in _states(_thumb_rows(rows), viewer).items()}


def preview(message, *, viewer) -> str:
    """Début du dernier message ou de la dernière ligne d'information (FR-006)."""
    if message is None:
        return ""
    if message.is_event:
        return event_text(message)
    if message.is_retracted:
        return "Message retiré"
    if message.text:
        body = Truncator(" ".join(message.text.split())).chars(PREVIEW_LENGTH)
    else:
        found = list(message.files.all())
        first = found[0] if found else None
        if first is not None and first.is_photo:
            body = "Photo"
        elif first is not None and first.is_video:
            body = "Vidéo"
        else:
            body = "Document"
    who = "Vous" if message.author_id == viewer.pk else short_name(message.author)
    return f"{who} : {body}"


def last_messages(group_ids, *, viewer=None) -> dict[int, Message]:
    """Dernier message (ou ligne d'information) de chacun de ces groupes : deux lectures. Pour
    un sous-traitant, depuis son arrivée dans chaque groupe (lot F11, revue R5)."""
    ids = list(group_ids)
    if not ids:
        return {}
    shown = Message.objects.filter(group_id__in=ids)
    if viewer is not None and viewer.is_subcontractor:
        shown = shown.filter(
            group__memberships__user=viewer,
            created_at__gte=F("group__memberships__added_at"),
        )
    last = shown.values("group_id").annotate(last=Max("id")).values("last")
    rows = (
        Message.objects.filter(id__in=last)
        .select_related("author", "subject")
        .prefetch_related("files")
    )
    return {message.group_id: message for message in rows}
