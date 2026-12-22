"""Écrans « Réglages » de la Direction (FR-052, FR-016) et logo servi aux personnes connectées."""

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .policies import access_policy
from .site_settings import SiteSettingsForm, current_settings, save_settings
from .uploads import content_type_for
from .working_hours import (
    WorkingHoursForm,
    company_hours,
    initial_values,
    lock_settings,
    save_working_hours,
    total_text,
)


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
    # « saved », pas « current » : base.html nomme déjà « current » la vue affichée (menu).
    return render(request, "core/site_settings.html", {"form": form, "saved": current})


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


@access_policy("direction")
@require_http_methods(["GET", "POST"])
def working_hours(request):
    """Horaires de l'entreprise et confirmation des absences (FR-016) : la Direction seulement."""
    if request.method == "POST":
        # Un second envoi au même instant attend le premier, puis s'y compare (D-661).
        lock_settings()
    form = WorkingHoursForm(request.POST or None, initial=initial_values())
    if request.method == "POST" and form.is_valid():
        if save_working_hours(form.cleaned_data, actor=request.user):
            total = total_text(company_hours())
            messages.success(request, f"Horaires enregistrés\u00a0: {total}.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("working_hours")
    saved = company_hours()
    context = {"form": form, "is_set": bool(saved), "total": total_text(saved)}
    return render(request, "core/working_hours.html", context)
