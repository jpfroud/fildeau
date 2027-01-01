"""Conversation d'un groupe (contracts/routes.md, §Conversation et §Fichiers ; FR-007 à FR-019).

Chaque adresse d'un groupe répond 403 à qui n'en est pas membre, Direction comprise, et 404
pour un groupe inconnu (``access.membership_or_403``). Le rafraîchissement, la présence et les
vignettes des photos sont des requêtes passives : elles ne prolongent jamais la session (R17 de
F2).
"""

import uuid

from django.contrib import messages
from django.core.cache import caches
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_safe

from apps.accounts import sessions
from apps.core import photo_viewer, ranges
from apps.core.policies import access_policy
from apps.interventions import photos
from apps.interventions.colors import short_name

from . import display, files, services
from .access import can_manage, membership_or_403
from .forms import MessageForm
from .models import JPEG, Membership, Message, MessageFile
from .templatetags.chat import split_name

authenticated = access_policy("authenticated")


def _number(value) -> int | None:
    try:
        number = int(value)
    except TypeError, ValueError:
        return None
    return number if number >= 0 else None


def _people(group) -> list:
    """Membres du groupe : leurs initiales restent distinctes d'une page à l'autre."""
    return [m.user for m in Membership.objects.filter(group=group).select_related("user")]


def _html(request, group, reading) -> str:
    """Messages rendus pour le script (rafraîchissement, envoi, messages précédents)."""
    if not reading.messages:
        return ""
    shown = display.decorate(reading.messages, viewer=request.user, people=_people(group))
    return render_to_string(
        "chat/_messages.html", {"messages": shown, "group": group}, request=request
    )


def _json(payload, *, status=200) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _page(request, membership, reading, *, read=None, paged=False, text="", errors=(), status=200):
    """La conversation ; un envoi refusé (sans script) garde le texte saisi, avec un jeton neuf :
    rien n'a été écrit avec l'ancien. Groupe archivé pendant l'écriture : plus de zone
    d'écriture, le texte refusé reste à l'écran, à copier (cas limite de la spec, revue GStack)."""
    group = membership.group
    people = _people(group)
    shown = display.decorate(reading.messages, viewer=request.user, people=people, read=read)
    form = None
    if group.is_active:
        form = MessageForm(
            initial={"text": text, "token": uuid.uuid4(), "apres": reading.last},
            group_name=group.name,
        )
    context = {
        "group": group,
        "membership": membership,
        "mute_button": display.MUTE_BUTTONS[membership.muted],
        "mute_line": display.MUTE_LINES[True] if membership.muted else "",
        "messages_shown": shown,
        "read": read if any(message.opens_new for message in shown) else None,
        "people": len(people),
        "older": reading.older,
        "oldest": reading.messages[0].id if reading.messages else 0,
        "last": reading.last,
        "form": form,
        # R40-3 : au bureau seul, qui peut retirer cette personne ou prolonger son accès.
        "gone": display.no_longer_reading(people) if form and request.user.is_office else "",
        "kept": text if form is None and text.strip() else "",
        "errors": list(errors),
        "paged": paged,
        "live": group.is_active and not paged,
        "manager": can_manage(request.user, membership),
    }
    response = render(request, "chat/conversation.html", context, status=status)
    response["Cache-Control"] = "no-store"
    return response


@authenticated
@require_GET
def conversation(request, pk):
    """Les 50 derniers messages, tout marqué lu (FR-019) ; la ligne « Nouveaux messages » vient de
    ce qui était lu avant cette ouverture (R40-2). ``?avant=`` : les 50 d'avant, sans script et
    sans rien marquer."""
    membership = membership_or_403(request.user, pk)
    before = _number(request.GET.get("avant"))
    if before is None:
        read = membership.last_read_id
        return _page(request, membership, services.seen(membership), read=read)
    start = services.history_start(membership)
    reading = services.latest(membership.group, before=before, start=start)
    return _page(request, membership, reading, paged=True)


@sessions.passive_view
@authenticated
@require_GET
def poll(request, pk):
    """Rafraîchissement (D-236) : les messages d'après ``apres``, les retraits et les pouces
    depuis ``depuis`` (pouces : lot L7, FR-029) ; ``actif=1`` (page utilisée) : lus, présence
    notée, ligne de la cloche lue."""
    membership = membership_or_403(request.user, pk)
    group = membership.group
    after_id = _number(request.GET.get("apres")) or 0
    start = services.history_start(membership)
    if request.GET.get("actif") == "1":
        reading = services.seen(membership, after_id=after_id)
    else:
        reading = services.after(group, after_id, start=start)
    since = _number(request.GET.get("depuis"))
    return _json(
        {
            "html": _html(request, group, reading),
            "last": reading.last,
            "more": reading.newer,
            "retracted": services.retracted_since(group, since, start=start) if since else [],
            "thumbs": (
                display.thumbs_since(group, since, viewer=request.user, start=start)
                if since
                else {}
            ),
            "writable": group.is_active,
            "notice": "" if group.is_active else services.ARCHIVED,
        }
    )


@authenticated
@require_GET
def older(request, pk):
    """« Messages précédents » : les 50 d'avant ``avant`` (JSON pour le script)."""
    membership = membership_or_403(request.user, pk)
    before = _number(request.GET.get("avant"))
    if before is None:
        return _json({"errors": ["Adresse incomplète."], "latest": True}, status=400)
    start = services.history_start(membership)
    reading = services.latest(membership.group, before=before, start=start)
    return _json(
        {
            "html": _html(request, membership.group, reading),
            "oldest": reading.messages[0].id if reading.messages else before,
            "more": reading.older,
        }
    )


def _wants_json(request) -> bool:
    return "application/json" in request.headers.get("Accept", "")


@authenticated
@require_POST
def send(request, pk):
    """Envoi (D-234) : JSON pour le script (messages d'après ``apres`` et jeton neuf), sinon
    retour à la conversation ; un refus garde le texte saisi."""
    membership = membership_or_403(request.user, pk)
    group = membership.group
    form = MessageForm(request.POST, request.FILES)
    status, errors = 400, []
    if not form.is_valid():
        errors = [services.STALE_FORM] if "token" in form.errors else []
        errors += [text for name, found in form.errors.items() if name != "token" for text in found]
    else:
        try:
            posted = services.post(
                group,
                author=request.user,
                text=form.cleaned_data["text"],
                uploads=form.cleaned_data["files"],
                token=form.cleaned_data["token"],
            )
        except services.Archived:
            status, errors = 409, [services.ARCHIVED]
        except ValidationError as error:
            errors = error.messages
    if errors:
        if _wants_json(request):
            body = {"errors": errors, "writable": status != 409}
            if services.STALE_FORM in errors:
                # Envoi déjà servi : le script ajoute « Ouvrir la dernière version » (C2, D-665).
                body["latest"] = True
            return _json(body, status=status)
        if status == 409:
            messages.error(request, services.ARCHIVED)
        reading = services.latest(group, start=services.history_start(membership))
        text = request.POST.get("text", "")
        return _page(request, membership, reading, text=text, errors=errors, status=status)
    if not _wants_json(request):
        return redirect("chat:conversation", group.pk)
    try:
        reading = services.seen(membership, after_id=form.cleaned_data.get("apres") or 0)
        html = _html(request, group, reading)
    except Exception:
        files.delete(posted.names)  # le message est annulé avec la requête : ses fichiers aussi
        raise
    return _json(
        {
            "html": html,
            "last": reading.last,
            "more": reading.newer,
            "token": str(uuid.uuid4()),
        }
    )


@sessions.passive_view
@authenticated
@require_POST
def away(request, pk):
    """La page est cachée (``navigator.sendBeacon``) : présence vidée (research.md R3)."""
    services.away(membership_or_403(request.user, pk))
    return HttpResponse(status=204)


@authenticated
@require_POST
def mute(request, pk):
    """Notifications du groupe coupées ou rétablies, pour soi seul (FR-016). JSON pour le script,
    qui change le bouton et le dit sans recharger la page (R53-2) ; sinon retour à la page."""
    membership = membership_or_403(request.user, pk)
    muted = request.POST.get("muted") == "1"
    services.set_muted(membership, muted)
    if _wants_json(request):
        return _json(
            {
                "muted": muted,
                "button": display.MUTE_BUTTONS[muted],
                "line": display.MUTE_LINES[muted],
            }
        )
    messages.success(
        request,
        "Notifications de ce groupe coupées." if muted else "Notifications de ce groupe rétablies.",
    )
    return redirect("chat:conversation", membership.group_id)


@authenticated
@require_POST
def retract(request, pk, message_id):
    """« Retirer » (FR-012) : l'auteur seul, groupe actif ; un message d'un autre groupe : 404."""
    membership = membership_or_403(request.user, pk)
    try:
        services.retract(membership.group, message_id, actor=request.user)
    except Message.DoesNotExist:
        raise Http404 from None
    except services.Archived:
        if _wants_json(request):
            return _json({"errors": [services.ARCHIVED], "writable": False}, status=409)
        messages.error(request, services.ARCHIVED)
        return redirect("chat:conversation", membership.group_id)
    if _wants_json(request):
        return _json({"retracted": message_id})
    messages.success(request, "Message retiré.")
    return redirect("chat:conversation", membership.group_id)


@authenticated
@require_POST
def thumbs_up(request, pk, message_id):
    """Pouce mis (``pouce=1``) ou retiré (``pouce=0``) sur le message d'un autre membre (lot L7,
    FR-028, D-511) : répéter ne change rien ; JSON ``{"thumbs": {id: état}}`` pour le script,
    sinon retour au message. Retiré entre-temps : 200 ``{"retracted": id}``, jamais une erreur
    qui fermerait la conversation (revue R4, D-517) ; groupe archivé : 409. Ni notification ni
    journal (FR-030)."""
    membership = membership_or_403(request.user, pk)
    # Message d'un autre groupe ou hors de son historique : 404 avant de lire la demande, qui
    # ne dit donc rien de lui (parcours des deux équipes, D-565). Revérifié sous le verrou.
    if not services.can_thumb(membership, message_id):
        raise Http404
    wanted = request.POST.get("pouce")
    if wanted not in ("0", "1"):
        return HttpResponseBadRequest("pouce=1 ou pouce=0")
    wants_json = _wants_json(request)
    try:
        services.set_thumbs_up(membership, message_id, on=wanted == "1")
    except Message.DoesNotExist:
        raise Http404 from None
    except services.Retracted:
        if wants_json:
            return _json({"retracted": message_id})
        messages.info(request, "Ce message a été retiré.")
        return redirect("chat:conversation", pk)
    except services.Archived:
        if wants_json:
            return _json({"errors": [services.ARCHIVED], "writable": False}, status=409)
        messages.error(request, services.ARCHIVED)
        return redirect("chat:conversation", pk)
    if wants_json:
        state = display.thumbs([message_id], viewer=request.user).get(message_id)
        return _json({"thumbs": {str(message_id): state or display.NO_THUMBS}})
    # L'identifiant à droite d'une concaténation : CodeQL (py/url-redirection) le sait hors de
    # l'hôte, ce qu'il ne lit pas dans une f-string.
    return redirect(reverse("chat:conversation", args=[pk]) + f"#m{message_id}")


def _file_and_start(request, pk) -> tuple:
    """Le fichier d'un message, pour un membre de son groupe, et le début de ce qu'il en lit ;
    retiré ou absent : 404 ; envoyé avant l'arrivée d'un sous-traitant dans le groupe : 403 (lot
    F11, revue R5)."""
    item = get_object_or_404(MessageFile.objects.select_related("message__group"), pk=pk)
    membership = membership_or_403(request.user, item.message.group_id)
    start = services.history_start(membership)
    if start is not None and item.message.created_at < start:
        raise PermissionDenied
    if item.message.is_retracted:
        raise Http404
    return item, start


def _file_of(request, pk) -> MessageFile:
    return _file_and_start(request, pk)[0]


@authenticated
@require_safe
def file(request, pk):
    """Photo, PDF ou vidéo d'un message (TM-036) : type reconnu à l'envoi, jamais deviné, sans
    cache, affiché dans le navigateur ; servi par plages (l'iPhone lit une vidéo par plages,
    lot L7, D-510), ``HEAD`` compris (``core.ranges``, comme « Documents », D-518)."""
    item = _file_of(request, pk)
    return ranges.response(
        request, item.file, content_type=item.content_type, filename=item.original_name
    )


@authenticated
@require_GET
def photo_open(request, pk):
    """Une photo du groupe en grand, avec les autres (recette R33-2, D-679) : mêmes droits que
    son fichier, contrôlés à chaque demande ; un sous-traitant n'y trouve que les photos envoyées
    depuis son arrivée. « Fermer » revient au message, même plus ancien que les 50 derniers."""
    item, start = _file_and_start(request, pk)
    if not item.is_photo:
        raise Http404
    group = item.message.group
    shown = MessageFile.objects.filter(
        message__group=group, message__retracted_at__isnull=True, content_type=JPEG
    )
    if start is not None:
        shown = shown.filter(message__created_at__gte=start)
    album = shown.order_by("message_id", "position")

    def slides(pks):
        for photo in album.filter(pk__in=pks).select_related("message__author"):
            yield photo_viewer.Slide(
                pk=photo.pk,
                url=reverse("chat:photo_open", args=[photo.pk]),
                image=reverse("chat:file", args=[photo.pk]),
                thumb=reverse("chat:thumb", args=[photo.pk]),
                name=photo.original_name,
                title=split_name(group.name)[0],
                author=short_name(photo.message.author),
                at=timezone.localtime(photo.message.created_at),
            )

    address = reverse("chat:conversation", args=[group.pk])
    if services.is_older(item.message, start=start):
        address += f"?avant={item.message_id + 1}"
    pks = list(album.values_list("pk", flat=True))
    close = f"{address}#m{item.message_id}"
    return photo_viewer.show(request, pks, item.pk, slides, close=close, by_link=True)


@sessions.passive_view
@authenticated
@require_GET
def thumb(request, pk):
    """Vignette d'une photo (480 px), gardée en mémoire sous une clé propre aux groupes ; lue
    seulement après le contrôle d'appartenance et de retrait. Requête passive : le navigateur la
    charge seul quand le rafraîchissement apporte une photo (TM-039, revue de sécurité)."""
    item = _file_of(request, pk)
    if not item.is_photo:
        raise Http404
    cache = caches["vignettes"]
    key = f"vignette-chat:{item.pk}:{item.sha256}"
    content = cache.get(key)
    if content is None:
        try:
            content = photos.thumbnail(item.file)
        except photos.ThumbnailError:
            raise Http404 from None
        cache.set(key, content)
    response = HttpResponse(content, content_type=photos.JPEG)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
