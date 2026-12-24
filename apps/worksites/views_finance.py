"""Suivi financier d'un chantier (spec 020, contracts/routes.md) : travaux supplémentaires.

Chaque vue déclare sa politique ; la politique passe avant l'objet (403 avant 404). Le chantier
est lu par ``visible_worksite`` (404 s'il n'est pas visible) et un travail d'un autre chantier
reçoit 404. Un geste refusé par l'état revient à la fiche avec un message, rien n'est changé.
Le terrain ne reçoit jamais l'état d'un travail, ni dans une page ni dans un message.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.core.policies import access_policy
from apps.core.submissions import AlreadyRecordedError, recorded_once

from . import extras, files, finance, sheets, states
from . import hours as site_hours
from .forms import DepositForm, ExtraStateForm, ExtraWorkForm, InvoiceForm, LabourCostForm
from .models import Deposit, ExtraWork, LabourCost, Worksite
from .views import (
    corrected_worksite,
    refused,
    save_invoice,
    to_detail,
    told_stale,
    visible_worksite,
)
from .views_files import _already, _page, _sent, accepted, not_open, proposed_step, shut

office = access_policy("office")
everyone = access_policy("authenticated")
direction = access_policy("direction")
FORM = "worksites/extra_form.html"
DEPOSIT_FORM = "worksites/deposit_form.html"
FINANCE = "suivi-financier"  # ancre de la carte « Suivi financier » sur la fiche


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
    reason = shut(request, worksite)
    if request.method != "POST":
        if reason:
            return not_open(request, worksite, reason)
        form = ExtraWorkForm(worksite=worksite, initial={"step": proposed_step(request, worksite)})
        return _page(request, FORM, worksite, form)
    form = ExtraWorkForm(request.POST, request.FILES, worksite=worksite)
    if not accepted(form, reason):
        return _page(request, FORM, worksite, form)
    data = form.cleaned_data
    try:
        with recorded_once(request, form):
            extras.add(
                worksite,
                actor=request.user,
                text=data["text"],
                step=data["step"],
                reduced=files.reduce_all(data["uploads"]),
            )
    except AlreadyRecordedError:
        return _already(request, worksite)
    except ValidationError as error:
        form.refuse(error)
        return _page(request, FORM, worksite, form)
    messages.success(request, "Travail supplémentaire enregistré.")
    return _sent(request, worksite)


def _classified_meanwhile(request, worksite, work) -> bool:
    """Quelqu'un a classé ce travail depuis que cette fiche du bureau est ouverte : sa décision
    est dite, rien ne la remplace sans avoir été lue (D-671). Jamais au terrain, qui n'apprend
    pas l'état d'un travail (D-330)."""
    form = ExtraStateForm(request.POST, initial={"state": extras.reading(worksite, work)})
    if form.is_valid():
        return False
    state = extras.label(worksite, work)
    messages.error(
        request,
        f"Quelqu'un vient de classer ce travail « {state} » : rien n'est changé. Vérifiez, puis "
        "recommencez ici si besoin.",
    )
    return True


@office
@require_POST
def extra_classify(request, number, work_id):
    """« À facturer », « Non facturable » ou, sur un chantier facturé, « Compris dans la facture »
    (FR-004, D-673) ; même décision : rien n'est écrit."""
    worksite = corrected_worksite(request, number)
    work = _work(worksite, work_id)
    choice = request.POST.get("state", "")
    if choice not in extras.GESTURES:
        messages.error(request, "Choisissez « Classer à facturer » ou « Classer non facturable ».")
        return to_detail(worksite)
    if _classified_meanwhile(request, worksite, work):
        return to_detail(worksite)
    try:
        if extras.classify(work, choice, actor=request.user):
            work.refresh_from_db()
            messages.success(
                request,
                f"Travail « {extras.excerpt(work.text)} » classé "
                f"« {extras.label(worksite, work)} ».",
            )
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@everyone
@require_POST
def extra_remove(request, number, work_id):
    """Retrait doux (D-330) : son auteur tant qu'il est « À classer », le bureau tant que le
    chantier n'est ni annulé ni facturé ; 403 pour une autre personne ; ses photos restent."""
    worksite = corrected_worksite(request, number)
    work = _work(worksite, work_id)
    if request.user.allows("office") and _classified_meanwhile(request, worksite, work):
        return to_detail(worksite)
    try:
        if extras.remove(work, actor=request.user):
            messages.success(request, "Travail supplémentaire retiré.")
        else:
            messages.info(request, extras.GONE)
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@office
@require_http_methods(["GET", "POST"])
def recap(request, number):
    """Récapitulatif d'un chantier « Terminé » ou « Facturé » (FR-008, D-331, D-676), imprimable :
    ce qu'il faut pour facturer sans rouvrir la fiche ; sinon retour à la fiche avec un message.
    Jamais la rentabilité, même pour la Direction. Sa référence de facture s'y enregistre ;
    refusée, l'erreur reste sous le champ (R38-3, D-677)."""
    worksite = corrected_worksite(request, number)
    today = timezone.localdate()
    row = sheets.rows(Worksite.objects.filter(pk=worksite.pk), today).get()
    summary = states.summary(row, today)
    if summary.state not in (states.FINISHED, states.INVOICED):
        messages.error(request, finance.RECAP_LATER)
        return to_detail(worksite)
    form = InvoiceForm(initial=InvoiceForm.initial_for(worksite))
    if request.method == "POST":
        form = save_invoice(request, worksite)
        if form is None:
            return to_detail(worksite)
        if told_stale(request, worksite, form):
            return redirect("worksites:recap", number=worksite.number)
    hours = site_hours.of(worksite, timezone.now())
    budget = finance.budget_line(worksite, hours)
    context = {
        "card": sheets.card(row, today, office=True),
        "quote": worksite.quote_amount,
        "quote_reference": worksite.quote_reference,
        "steps": sheets.recap_steps(worksite),
        "hours": hours,
        "hours_line": finance.hours_line(hours, budget),
        "budget": budget,
        "can_complete": request.user.allows("direction"),
        "invoice_reference": worksite.invoice_reference,
        "recap": finance.recap(worksite),
        "today": today,
        # La suite (C-G14) : la référence de la facture à la fin, comme sur la fiche (FR-061).
        "number": worksite.number,
        "invoice_form": form,
        "invoice_url": request.path,
        "is_invoiced": worksite.is_invoiced,
        "invoiced": sheets.invoiced_text(worksite),
    }
    return render(request, "worksites/recap.html", context)


def _to_card(request, worksite):
    """Retour à la carte « Suivi financier » de la fiche ; par HX-Redirect pour HTMX (D-040)."""
    response = to_detail(worksite)
    location = f"{response['Location']}#{FINANCE}"
    if request.htmx:
        return HttpResponseClientRedirect(location)
    response["Location"] = location
    return response


def _deposit_refused(request, worksite) -> bool:
    """Chantier annulé ou facturé : retour à la fiche avec le message, rien n'est changé."""
    for refused_state, text in (
        (worksite.is_cancelled, finance.DEPOSIT_CANCELLED),
        (worksite.is_invoiced, finance.DEPOSIT_INVOICED),
    ):
        if refused_state:
            messages.error(request, text)
            return True
    return False


def _deposit_page(request, worksite, form):
    """Le formulaire de l'acompte, avec devis, déjà versé et reste dans son encadré d'aide
    (C-G17, décision 14)."""
    return _page(
        request, DEPOSIT_FORM, worksite, form, balance_lines=finance.deposit_context(worksite)
    )


@office
@require_http_methods(["GET", "POST"])
def deposit_add(request, number):
    """Acompte : montant, date (aujourd'hui proposé), référence bexio facultative (FR-012) ;
    refusé sur un chantier annulé ou facturé, et quand un autre acompte a été noté ou retiré
    depuis que la page est ouverte (D-671). Aucun appel à bexio (lot F13)."""
    worksite = corrected_worksite(request, number)
    if _deposit_refused(request, worksite):
        return _to_card(request, worksite)
    shown = {"today": timezone.localdate(), "paid": finance.paid(worksite)}
    if request.method != "POST":
        return _deposit_page(request, worksite, DepositForm(**shown))
    form = DepositForm(request.POST, **shown)
    if not form.is_valid():
        return _deposit_page(request, worksite, form)
    data = form.cleaned_data
    try:
        finance.add_deposit(
            worksite,
            actor=request.user,
            amount=data["amount"],
            day=data["day"],
            reference=data["reference"],
        )
    except ValidationError as error:
        form.add_error(None, error)
        return _deposit_page(request, worksite, form)
    messages.success(request, f"Acompte de {finance.chf(data['amount'])} enregistré.")
    return _to_card(request, worksite)


@office
@require_POST
def deposit_remove(request, number, deposit_id):
    """Retrait doux d'un acompte (FR-013) : il sort des totaux et reste au journal."""
    worksite = visible_worksite(request, number)
    deposit = get_object_or_404(Deposit.objects.filter(worksite=worksite), pk=deposit_id)
    try:
        if finance.remove_deposit(deposit, actor=request.user):
            messages.success(request, f"Acompte de {finance.chf(deposit.amount)} retiré.")
        else:
            messages.info(request, finance.DEPOSIT_GONE)
    except ValidationError as error:
        refused(request, error)
    return _to_card(request, worksite)


@direction
@require_http_methods(["GET", "POST"])
def cost_settings(request):
    """Onglet « Coût horaire » de Paramètres (FR-017, D-334) : montant actuel, dernier
    réglage, changements passés ; la Direction seulement (FR-019). Un seul coût, sans date : le
    changer change aussi les chantiers déjà facturés, une question le dit d'abord (R37-3)."""
    saved = LabourCost.objects.select_related("updated_by").filter(pk=1)
    if request.method == "POST":
        saved = saved.select_for_update(of=("self",))
    current = saved.first()
    initial = {"hourly_rate": current.hourly_rate} if current else {}
    form = LabourCostForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        rate, confirmed = form.cleaned_data["hourly_rate"], form.cleaned_data["confirmed"]
        if current and rate != current.hourly_rate and confirmed != str(rate):
            context = {
                "form": form,
                "code": str(rate),
                "old": finance.rate_text(current.hourly_rate),
                "new": finance.rate_text(rate),
            }
            return render(request, "worksites/cost_confirm.html", context)
        if finance.set_rate(rate, actor=request.user):
            messages.success(request, f"Coût horaire enregistré : {finance.rate_text(rate)}.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("hourly_cost:settings")
    context = {"form": form, "cost": current, "changes": finance.rate_changes()}
    return render(request, "worksites/cost_settings.html", context)
