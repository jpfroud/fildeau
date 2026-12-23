"""Cloche, liste des notifications et appareils (spec 004, US5 et US6 ; contracts/routes.md).

Chacun ne voit que ses notifications et ses appareils : ceux d'un autre donnent 404.
"""

import hashlib
from pathlib import Path

from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.accounts import sessions
from apps.core.policies import access_policy, public_view

from . import audience, push, services
from .context_processors import Bell
from .forms import SubscribeForm
from .models import Device, Notification

authenticated = access_policy("authenticated")

SERVICE_WORKER = Path(__file__).resolve().parent / "static" / "notifications" / "sw.js"
REFUSED = (
    "Ce navigateur n'a pas pu être activé : son service de notification n'est pas reconnu. "
    "Essayez avec Chrome, Edge, Firefox ou Safari à jour."
)


def _digest(endpoint: str) -> str:
    """Empreinte d'une adresse d'envoi : les pages la donnent, jamais l'adresse (constat R58-1)."""
    return hashlib.sha256(endpoint.encode()).hexdigest()


@authenticated
@require_GET
def notification_list(request):
    """La liste (FR-003) : les plus récentes d'abord, 50 par page."""
    page = services.page_of(request.user, request.GET.get("page"))
    mine = Device.objects.filter(user=request.user).values_list("endpoint", flat=True)
    context = {
        "page": page,
        "rows": services.rows(request.user, page.object_list),
        # Le script cache « Recevoir aussi … » sur l'appareil qui reçoit déjà (constat R58-4).
        "endpoints": " ".join(_digest(endpoint) for endpoint in mine),
    }
    return render(request, "notifications/list.html", context)


@sessions.passive_view
@authenticated
@require_GET
def bell(request):
    """Nombre de non lues pour ``bell.js`` (FR-002) : requête passive, jamais en cache (R17) ;
    ni elle ni le rappel de la double authentification ne prolongent la session."""
    response = JsonResponse(Bell(services.unread_count(request.user)).as_json())
    response["Cache-Control"] = "no-store"
    return response


@authenticated
@require_GET
def open_notification(request, pk):
    """Marque lue, puis ouvre la page liée si l'accès existe encore, sinon la montre seule."""
    try:
        note, url = services.open_notification(request.user, pk)
    except Notification.DoesNotExist:
        raise Http404 from None
    if url:
        return redirect(url)
    row = services.rows(request.user, [note])[0]
    return render(request, "notifications/open.html", {"row": row})


@authenticated
@require_POST
def read_all(request):
    count = services.mark_all_read(request.user)
    if count:
        messages.success(request, "Toutes vos notifications sont marquées comme lues.")
    return redirect("notifications:list")


@authenticated
@require_GET
def devices(request):
    """Appareils de la personne (FR-004, FR-005) et activation de celui qu'elle tient."""
    found = push.keys()
    devices = list(Device.objects.filter(user=request.user))
    for device in devices:
        # Le script nomme « Cet appareil » celui qu'on tient (constat R58-4).
        device.endpoint_digest = _digest(device.endpoint)
    context = {
        "devices": devices,
        # Ce que cette personne recevra, d'après son rôle (constat P43-12).
        "receives": audience.devices_sentence(request.user),
        "public_key": found.public if found else "",
        # Empreintes des adresses d'envoi, jamais les adresses : le script reconnaît l'appareil
        # qu'on tient déjà inscrit et le dit, sans le bouton « Activer » (constat R58-1).
        "endpoints": " ".join(device.endpoint_digest for device in devices),
    }
    return render(request, "notifications/devices.html", context)


@authenticated
@require_POST
def subscribe(request):
    """Abonnement du navigateur (``devices.js``) ; réponse JSON, puis notification d'essai."""
    form = SubscribeForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"ok": False, "message": REFUSED}, status=400)
    try:
        device = services.subscribe(
            request.user,
            endpoint=form.cleaned_data["endpoint"],
            p256dh=form.cleaned_data["p256dh"],
            auth=form.cleaned_data["auth"],
            user_agent=request.headers.get("User-Agent", ""),
        )
    except services.RefusedSubscription:
        return JsonResponse({"ok": False, "message": REFUSED}, status=400)
    transaction.on_commit(lambda: push.start_test(device.pk))
    messages.success(
        request,
        f"Notifications activées sur « {device.name} ». Une notification d'essai arrive "
        "dans quelques secondes.",
    )
    return JsonResponse({"ok": True})


@authenticated
@require_POST
def test(request, pk):
    device = get_object_or_404(Device, pk=pk, user=request.user)
    transaction.on_commit(lambda: push.start_test(device.pk))
    messages.success(
        request,
        f"Notification d'essai envoyée à « {device.name} ». Elle arrive dans quelques secondes ; "
        "sinon, retirez cet appareil puis activez-le de nouveau.",
    )
    return redirect("notifications:devices")


@authenticated
@require_POST
def remove(request, pk):
    device = get_object_or_404(Device, pk=pk, user=request.user)
    name = device.name
    device.delete()
    messages.success(request, f"« {name} » ne recevra plus de notifications.")
    return redirect("notifications:devices")


@public_view
@require_GET
def service_worker(request):
    """Le service worker, servi à la racine pour couvrir tout le site : il affiche les
    notifications et ouvre la page au toucher, sans rien garder en cache (D-041)."""
    response = HttpResponse(
        SERVICE_WORKER.read_bytes(), content_type="text/javascript; charset=utf-8"
    )
    response["Cache-Control"] = "no-cache"
    return response
