"""Écrans « Réglages » de la Direction (FR-052, FR-016) et logo servi aux personnes connectées."""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from . import logo
from .decoding import UNREADABLE
from .models import SiteSettings
from .policies import access_policy
from .seen import locked_row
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
    # « saved », pas « current » : base.html nomme déjà « current » la vue affichée (menu).
    saved = locked_row(request, SiteSettings)
    initial = {"company_name": saved.company_name, "logo": saved.logo}
    form = SiteSettingsForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if save_settings(form.cleaned_data, actor=request.user):
            messages.success(request, "Réglages enregistrés.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("site_settings")
    return render(request, "core/site_settings.html", {"form": form, "saved": saved})


@access_policy("authenticated")
@require_GET
def site_logo(request):
    """Le logo de l'en-tête, lisible sur le fond noir : tel qu'envoyé, ou ses lettres foncées
    devenues claires (D-715). Fichier illisible, ou serveur occupé : l'original, cette fois."""
    current = current_settings()
    if current is None or not current.logo:
        raise Http404
    # L'adresse change avec chaque logo et avec le calcul (?v=…) : le navigateur peut garder la
    # réponse, sauf sous l'adresse d'une autre version (mise en ligne progressive, D-071).
    lasting = request.GET.get("v") == current.logo_version
    try:
        original = current.logo.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    try:
        content = logo.for_screen(current.logo.name)
    except (*UNREADABLE, ValidationError):
        content, lasting = None, False
    if content is None:
        response = FileResponse(original, content_type=content_type_for(current.logo.name))
    else:
        original.close()
        response = HttpResponse(content, content_type="image/png")
    response["Cache-Control"] = "private, max-age=86400" if lasting else "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@access_policy("direction")
@require_GET
def site_logo_paper(request):
    """Le logo tel que le rapport PDF l'imprime, pour l'aperçu de « Paramètres »."""
    current = current_settings()
    if current is None or not current.logo:
        raise Http404
    try:
        content = logo.for_paper(current.logo.name)
    except (*UNREADABLE, ValidationError):  # le rapport sortirait sans logo : pas d'aperçu
        raise Http404 from None
    response = HttpResponse(content, content_type="image/png")
    response["Cache-Control"] = "no-store"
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
