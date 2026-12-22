"""Ce que les pages des groupes affichent d'un message (FR-006, FR-007) : auteur, initiales,
séparateur de jour, ligne d'information, aperçu de la liste. Tout reste du texte : les gabarits
l'échappent ; seul le texte d'un message passe par ``text.linkify`` (FR-010)."""

from datetime import timedelta

from django.db.models import F, Max
from django.utils import timezone
from django.utils.text import Truncator, capfirst

from apps.core.templatetags.texts import long_date
from apps.interventions.colors import initials, short_name

from .models import Event, Message

PREVIEW_LENGTH = 70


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


def decorate(messages, *, viewer, people=()) -> list:
    """Prépare chaque message pour ``chat/_message.html`` : le sien ou non, nom court, initiales
    (distinctes parmi les personnes du groupe), jour, heure, ligne d'information."""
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
    return list(messages)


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
