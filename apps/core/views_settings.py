"""Écran « Réglages » de la Direction et logo servi aux personnes connectées (FR-052)."""

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .policies import access_policy
from .site_settings import SiteSettingsForm, current_settings, save_settings
from .uploads import content_type_for


@access_policy("direction")
@require_http_methods(["GET", "POST"])
def site_settings(request):
    current = current_settings()
    initial = {"company_name": current.company_name if current else ""}
    form = SiteSettingsForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if save_settings(form.cleaned_data, actor=request.user):
            messages.success(request, "Réglages enregistrés.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("site_settings")
    return render(request, "core/site_settings.html", {"form": form, "current": current})


@access_policy("authenticated")
@require_GET
def site_logo(request):
    current = current_settings()
    if current is None or not current.logo:
        raise Http404
    try:
        handle = current.logo.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(handle, content_type=content_type_for(current.logo.name))
    # L'adresse change avec chaque logo (?v=…) : il peut rester en cache du navigateur.
    response["Cache-Control"] = "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
