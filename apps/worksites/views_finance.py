"""Suivi financier d'un chantier (spec 020, contracts/routes.md) : travaux supplémentaires.

Chaque vue déclare sa politique ; la politique passe avant l'objet (403 avant 404). Le chantier
est lu par ``visible_worksite`` (404 s'il n'est pas visible) et un travail d'un autre chantier
reçoit 404. Un geste refusé par l'état revient à la fiche avec un message, rien n'est changé.
Le terrain ne reçoit jamais l'état d'un travail, ni dans une page ni dans un message.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy

from . import extras, files, finance, sheets, states
from .forms import ExtraWorkForm
from .models import ExtraWork, ExtraWorkState, Worksite
from .views import refused, to_detail, visible_worksite
from .views_files import _cancelled, _chosen_step, _page, _sent

office = access_policy("office")
everyone = access_policy("authenticated")
FORM = "worksites/extra_form.html"


def _work(worksite, work_id) -> ExtraWork:
    """Travail de ce chantier, retiré compris (le geste répond alors sans rien changer)."""
    queryset = ExtraWork.objects.filter(worksite=worksite).select_related("worksite")
    return get_object_or_404(queryset, pk=work_id)


@everyone
@require_http_methods(["GET", "POST"])
def extra_add(request, number):
    """Travail écrit ou dicté, étape et photos facultatives (FR-001) ; « À classer » ; aucune
    notification (D-330). Retour à l'onglet « Étapes »."""
    worksite = visible_worksite(request, number)
    if _cancelled(request, worksite):
        return to_detail(worksite)
    if request.method != "POST":
        step = _chosen_step(worksite, request.GET.get("etape"))
        form = ExtraWorkForm(worksite=worksite, initial={"step": step.pk if step else None})
        return _page(request, FORM, worksite, form)
    form = ExtraWorkForm(request.POST, request.FILES, worksite=worksite)
    if not form.is_valid():
        return _page(request, FORM, worksite, form)
    data = form.cleaned_data
    try:
        extras.add(
            worksite,
            actor=request.user,
            text=data["text"],
            step=data["step"],
            reduced=files.reduce_all(data["uploads"]),
        )
    except ValidationError as error:
        form.add_error(None, error)
        return _page(request, FORM, worksite, form)
    messages.success(request, "Travail supplémentaire enregistré.")
    return _sent(request, worksite)


@office
@require_POST
def extra_classify(request, number, work_id):
    """« À facturer » ou « Non facturable » (FR-004) ; même état : rien n'est écrit."""
    worksite = visible_worksite(request, number)
    work = _work(worksite, work_id)
    state = request.POST.get("state", "")
    if state not in extras.CLASSES:
        messages.error(request, "Choisissez « À facturer » ou « Non facturable ».")
        return to_detail(worksite)
    try:
        if extras.classify(work, state, actor=request.user):
            label = ExtraWorkState(state).label
            messages.success(
                request, f"Travail « {extras.excerpt(work.text)} » classé « {label} »."
            )
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@everyone
@require_POST
def extra_remove(request, number, work_id):
    """Retrait doux (D-330) : son auteur tant qu'il est « À classer », le bureau tant que le
    chantier n'est ni annulé ni facturé ; 403 pour une autre personne ; ses photos restent."""
    worksite = visible_worksite(request, number)
    work = _work(worksite, work_id)
    try:
        if extras.remove(work, actor=request.user):
            messages.success(request, "Travail supplémentaire retiré.")
        else:
            messages.info(request, extras.GONE)
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@office
@require_GET
def recap(request, number):
    """Récapitulatif d'un chantier « Terminé » ou « Facturé » (FR-008, D-331), imprimable ;
    sinon retour à la fiche avec un message. Jamais la rentabilité, même pour la Direction."""
    worksite = visible_worksite(request, number)
    today = timezone.localdate()
    row = sheets.rows(Worksite.objects.filter(pk=worksite.pk), today).get()
    summary = states.summary(row, today)
    if summary.state not in (states.FINISHED, states.INVOICED):
        messages.error(request, finance.RECAP_LATER)
        return to_detail(worksite)
    context = {
        "card": sheets.card(row, today, office=True),
        "quote": worksite.quote_amount,
        "invoice_reference": worksite.invoice_reference,
        "recap": finance.recap(worksite),
        "today": today,
    }
    return render(request, "worksites/recap.html", context)
