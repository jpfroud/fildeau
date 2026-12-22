"""Pièces jointes d'une demande : ajout, ouverture, visibilité et retrait (FR-025 à FR-028).

Réservé au Bureau et à la Direction, sauf l'ouverture d'un fichier : un intervenant ouvre
aussi ceux qui lui sont visibles (L2). Chaque accès passe par la requête filtrée des droits.
Les fichiers ne sont jamais servis sous /media/ : seulement ici, après le contrôle des droits,
sans mise en cache et avec le type reconnu à l'envoi (jamais deviné par le navigateur).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import photo_viewer
from apps.core.policies import access_policy
from apps.core.uploads import private_file

from . import attachments, photos, services
from .forms import LaterWorkOrderForm
from .models import AttachmentKind
from .views import detail_page, visible_intervention, with_attachments

office = access_policy("office")


def _attachment(request, pk):
    queryset = attachments.attachments_visible_to(request.user).select_related("intervention")
    return get_object_or_404(queryset, pk=pk)


def _back_to(attachment):
    return redirect("interventions:detail", number=attachment.intervention.number)


@office
@require_POST
def add(request, number):
    """Bon reçu plus tard (avec sa référence) ou autres documents, sur la même demande."""
    intervention = visible_intervention(request, number)
    form = LaterWorkOrderForm(request.POST, request.FILES)
    if not form.is_valid():
        return detail_page(request, intervention, add_form=form)
    services.set_work_order_ref(
        intervention, form.cleaned_data["work_order_ref"], actor=request.user
    )
    added = attachments.add_all(
        intervention,
        form.cleaned_data["files"],
        actor=request.user,
        shown=form.cleaned_data["shown"],
        has_prices=form.cleaned_data["has_prices"],
    )
    messages.success(
        request, f"Intervention {intervention.number} complétée{with_attachments(len(added))}."
    )
    return redirect("interventions:detail", number=intervention.number)


@access_policy("office_or_field")
@require_GET
def serve(request, pk):
    """La pièce, affichée ou enregistrée (``?telecharger=1``, la fiche de « Documents »)."""
    attachment = _attachment(request, pk)
    if attachment.is_removed:
        raise Http404
    return private_file(
        attachment.file,
        content_type=attachment.content_type,
        filename=attachment.original_name,
        download=request.GET.get("telecharger") == "1",
    )


@access_policy("office_or_field")
@require_GET
def photo_open(request, pk):
    """Une photo de l'intervention en grand, avec les autres (recette R33-2, D-679) : mêmes droits
    que le fichier lui-même, contrôlés à chaque demande ; une autre pièce : 404."""
    attachment = _attachment(request, pk)
    if attachment.is_removed or attachment.kind != AttachmentKind.PHOTO:
        raise Http404
    intervention = attachment.intervention
    shown = attachments.attachments_visible_to(request.user).filter(
        intervention=intervention, kind=AttachmentKind.PHOTO, removed_at__isnull=True
    )

    def slides(pks):
        for photo in shown.filter(pk__in=pks).select_related("uploaded_by"):
            image = reverse("attachments:serve", args=[photo.pk])
            yield photo_viewer.Slide(
                pk=photo.pk,
                url=reverse("attachments:photo_open", args=[photo.pk]),
                image=image,
                thumb=reverse("attachments:thumb", args=[photo.pk])
                if photo.has_thumbnail
                else image,
                name=photo.original_name,
                title=photo.get_label_display() if photo.label else "Photo",
                author=photo.uploaded_by.display_name,
                at=timezone.localtime(photo.uploaded_at),
            )

    sheet, place = "field:detail", "documents"
    if request.user.allows("office"):
        sheet, place = "interventions:detail", "pieces-jointes"
    close = f"{reverse(sheet, args=[intervention.number])}#{place}"
    album = list(shown.values_list("pk", flat=True))
    return photo_viewer.show(request, album, attachment.pk, slides, close=close)


@access_policy("office_or_field")
@require_GET
def thumb(request, pk):
    """Vignette d'une photo du terrain (D-147) : mêmes droits que le fichier lui-même. Faite
    une fois par le serveur puis gardée en mémoire ; la clé porte l'empreinte du fichier."""
    attachment = _attachment(request, pk)
    if attachment.is_removed or not attachment.has_thumbnail:
        raise Http404
    return photos.thumbnail_response(
        attachment.file, key=f"vignette:{attachment.pk}:{attachment.sha256}"
    )


@office
@require_POST
def label(request, pk):
    """Étiquette d'une photo au bureau (F1, FR-023) : à tout statut ; une autre pièce : 404."""
    attachment = _attachment(request, pk)
    if attachment.is_removed or attachment.kind != AttachmentKind.PHOTO:
        raise Http404
    wanted = request.POST.get("label", "")
    try:
        changed = attachments.set_label(attachment, wanted, actor=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if changed:
            text = attachments.LABELS[wanted]
            messages.success(request, f"« {attachment.original_name} » : étiquette « {text} ».")
    return _back_to(attachment)


@office
@require_POST
def visibility(request, pk):
    """Case « visible par le technicien » (D-020), journalisée."""
    attachment = _attachment(request, pk)
    visible = request.POST.get("visible") == "1"
    if visible and attachment.has_prices:
        messages.error(request, attachments.PRICES_STAY)
    elif attachments.set_visibility(attachment, visible, actor=request.user):
        state = "visible" if visible else "non visible"
        messages.success(request, f"« {attachment.original_name} » : {state} par le technicien.")
    return _back_to(attachment)


@office
@require_http_methods(["GET", "POST"])
def remove(request, pk):
    """Retrait d'une pièce ajoutée par erreur (FR-028) : confirmation, puis trace gardée."""
    attachment = _attachment(request, pk)
    if request.method == "POST" and attachments.remove_attachment(attachment, actor=request.user):
        messages.success(request, f"Pièce jointe « {attachment.original_name} » retirée.")
        return _back_to(attachment)
    if attachment.is_removed or request.method == "POST":
        messages.info(request, "Cette pièce jointe était déjà retirée.")
        return _back_to(attachment)
    return render(request, "interventions/attachment_remove.html", {"attachment": attachment})
