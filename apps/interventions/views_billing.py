"""Écrans du bureau de L4 : listes, suivi, statut et facturation, corrections et journal.

Réservés au Bureau et à la Direction (FR-005, D-049 à D-051) ; chaque lecture passe par
``interventions_visible_to`` (droits par objet) ; chaque écriture passe par ``billing`` ou
``corrections``, qui revérifient le compte, le statut et la version (D-048).
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import back
from apps.core.models import AuditEntry
from apps.core.policies import access_policy
from apps.core.seen import sentences

from . import billing, corrections, extensions, fieldwork, services, sites, tracking, visits
from .access import interventions_visible_to
from .counted import billable
from .forms_billing import (
    INCOMPLETE,
    CountedForm,
    OfficeHoursCorrectionForm,
    OfficeHoursForm,
    OfficeMaterialForm,
    OfficeReportForm,
    StatusChangeForm,
    VersionForm,
)
from .forms_field import UNITS
from .models import AttachmentKind, Intervention, MaterialLine, Status, TimeEntry, duration_label
from .planning import name_order
from .services import StaleVersionError
from .views import URGENT_FIRST, visible_intervention, with_workers

office = access_policy("office")

PAGE_SIZE = 50
JOURNAL_PAGE_SIZE = 100
NOTHING_CHANGED = "Aucune modification."


def _page(request, queryset, size):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


# Listes -------------------------------------------------------------------------------------


@office
@require_GET
@back.remembered("Retour à « À facturer »")
def to_invoice(request):
    """Exactement les « Terminée » : urgentes d'abord, puis les plus anciennes (D-049) ; lignes
    partagées avec le tableau « À facturer » (lot F15, ``billing.ready_to_invoice``)."""
    interventions, text = tracking.searched(billing.ready_to_invoice(request.user), request.GET)
    page = _page(request, interventions, PAGE_SIZE)
    # Heures facturables et dépassement : au bureau seulement (lot F6, FR-019, FR-020).
    found = billing.invoice_rows(page.object_list)
    # Du matériel ou une photo ajoutés après la signature (recette R60-1, D-809) : une marque.
    added = visits.added_since(page.object_list)
    rows = [
        (row.intervention, row.total, row.hours, added.get(row.intervention.pk)) for row in found
    ]
    context = {"page": page, "rows": rows, **tracking.search_context(text)}
    if not text and page.number == 1:
        # Chantiers terminés sans référence de facture, en tête (lot F5, FR-060).
        context["sites"] = sites.provider().office(timezone.localdate())
    return render(request, "interventions/billing/to_invoice.html", context)


@office
@require_GET
@back.remembered("Retour à « À reprogrammer »")
def to_reschedule(request):
    """Exactement les « À poursuivre » : urgentes d'abord, puis les plus anciennes (D-049)."""
    interventions = with_workers(
        interventions_visible_to(request.user)
        .filter(status=Status.A_POURSUIVRE)
        .annotate(intervention_date=tracking.INTERVENTION_DATE)
        .select_related("requester", "location__building", "continue_photo")
        .order_by(URGENT_FIRST, "intervention_date", "created_at", "pk")
    )
    interventions, text = tracking.searched(interventions, request.GET)
    page = _page(request, interventions, PAGE_SIZE)
    context = {
        "page": page,
        "urgent_states": extensions.urgent_states(page.object_list),
        **tracking.search_context(text),
    }
    return render(request, "interventions/billing/to_reschedule.html", context)


@office
@require_GET
@back.remembered("Retour au suivi")
def tracking_page(request):
    """Vue de suivi filtrable (US5-7, D-050) ; aucune liste si un filtre est invalide."""
    result = tracking.tracked(request.GET, queryset=interventions_visible_to(request.user))
    page = rows = None
    if result.interventions is not None:
        # Les intervenants de chaque ligne (colonne « Intervenant », N-G11), lus avec la page.
        page = _page(request, with_workers(result.interventions), PAGE_SIZE)
        rows = [(intervention, tracking.row(intervention)) for intervention in page.object_list]
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "tracking": result,
        "listed": page is not None,
        "page": page,
        "rows": rows,
        "columns": tracking.PAGE_COLUMNS,
        "query": params.urlencode(),
        # Urgence ouverte à côté de l'état (N-G10) : lue une fois pour la page.
        "urgent_states": extensions.urgent_states(page.object_list if page else []),
    }
    return render(request, "interventions/billing/tracking.html", context)


# État et facturation ------------------------------------------------------------------------


def _keep(form, intervention, error) -> None:
    """Saisie gardée, avec la version actuelle : un nouvel envoi sera accepté (D-048)."""
    data = form.data.copy()
    data[form.add_prefix("version")] = str(intervention.version)
    form.data = data
    form.add_error(None, error)


def _status_page(request, intervention, posted=None, lost=None):
    available = billing.actions_for(intervention.status)
    forms = [
        posted
        if posted is not None and posted.transition == transition
        else StatusChangeForm(transition, initial={"version": intervention.version})
        for transition in available
    ]
    context = {
        "intervention": intervention,
        "forms": forms,
        "lost": lost,
        "reschedule": intervention.status == Status.A_POURSUIVRE,
        # Ce qui s'est ajouté au rapport signé (D-809) ; un refus le dit déjà dans sa phrase.
        "added": billing.added_to_invoice(intervention) if posted is None else None,
        # Pourquoi « Facturée » n'est pas encore là (N-G15, D-596).
        "billing_later": intervention.status
        in {Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE},
    }
    return render(request, "interventions/billing/status.html", context)


def _report_status(request, intervention, transition, outcome) -> None:
    if not outcome.changed:
        messages.info(request, NOTHING_CHANGED)
        return
    intervention.refresh_from_db()
    if transition.action == billing.CORRECT_REFERENCE:
        messages.success(
            request,
            f"Intervention {intervention.number} : référence « {intervention.invoice_ref} » "
            "enregistrée.",
        )
    else:
        messages.success(
            request,
            f"Intervention {intervention.number} : « {intervention.get_status_display()} ».",
        )
    if outcome.duplicates:
        messages.warning(
            request,
            f"La référence « {intervention.invoice_ref} » figure aussi sur "
            f"{', '.join(outcome.duplicates)} : vérifiez qu'il ne s'agit pas d'une faute de "
            "frappe.",
        )


@dataclass(frozen=True)
class Lost:
    """Envoi qui n'a plus d'objet : l'action n'est plus possible sur l'état actuel."""

    errors: list
    typed: str


@office
@require_http_methods(["GET", "POST"])
def status(request, number):
    """« État et facturation » : transitions du bureau (D-044 à D-046, D-048)."""
    intervention = visible_intervention(request, number)
    if request.method == "GET":
        return _status_page(request, intervention)
    transition = billing.TRANSITIONS.get(request.POST.get("action", ""))
    if transition is None:
        messages.error(request, "Cette action n'existe pas : rien n'est enregistré.")
        return redirect("interventions:status", number=number)
    form = StatusChangeForm(transition, request.POST)
    if form.is_valid():
        try:
            outcome = billing.apply(
                intervention,
                transition.action,
                actor=request.user,
                version=form.cleaned_data["version"],
                reference=form.cleaned_data.get("reference", ""),
                reason=form.cleaned_data.get("reason", ""),
            )
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            intervention = visible_intervention(request, number)
            form.add_error(None, error)
        else:
            _report_status(request, intervention, transition, outcome)
            return redirect("interventions:detail", number=number)
    if transition not in billing.actions_for(intervention.status):
        lost = Lost(errors=[*form.non_field_errors()], typed=form.typed())
        return _status_page(request, intervention, lost=lost)
    return _status_page(request, intervention, posted=form)


# Corrections --------------------------------------------------------------------------------


def _corrected(request, intervention, text) -> None:
    messages.success(request, text)
    intervention.refresh_from_db(fields=["status"])
    if intervention.status == Status.FACTUREE:
        messages.warning(request, corrections.BEXIO_REMINDER)


def _line_or_list(request, model, intervention, line_id, gone, name):
    """Ligne de cette intervention (404 sinon) ; une ligne retirée renvoie à la liste."""
    line = get_object_or_404(model, pk=line_id, intervention=intervention)
    if line.is_removed:
        messages.error(request, gone)
        return None, redirect(f"interventions:{name}", number=intervention.number)
    return line, None


def _counted_form(intervention, data=None) -> CountedForm:
    initial = {"version": intervention.version, "counted": intervention.counted_minutes}
    return CountedForm(data, initial=initial)


def _hours_page(request, intervention, form, counted_form=None, *, done_work=False):
    entries = list(intervention.time_entries.select_related("worker", "entered_by", "removed_by"))
    kept = [entry for entry in entries if not entry.is_removed]
    context = {
        "intervention": intervention,
        "form": form,
        # Venu de « Travail déjà fait », ou rien encore à corriger : ajouter d'abord (R18-2).
        "done_work": done_work,
        "add_first": done_work or not kept,
        "entries": kept,
        "removed": [entry for entry in entries if entry.is_removed],
        "invoiced": intervention.status == Status.FACTUREE,
        # Durée comptée et heures facturables (lot F6, FR-018 à FR-020).
        "counted_form": counted_form or _counted_form(intervention),
        "billable": billable(kept, intervention.counted_minutes),
    }
    return render(request, "interventions/billing/hours.html", context)


@office
@require_http_methods(["GET", "POST"])
def hours(request, number):
    """« Corriger les heures » : la liste, et des heures ajoutées par le bureau (D-047).

    ``?fait=1`` vient de « Travail déjà fait » (recette R18-2) : le formulaire en tête, le jour,
    le début, la fin et la première personne sans heures déjà remplis ; après l'ajout, la
    suivante, tant qu'il en reste."""
    intervention = visible_intervention(request, number)
    done_work = request.GET.get("fait") == "1"
    initial = {"version": intervention.version}
    first = intervention.appointment_start_date
    if first is not None and first <= timezone.localdate():
        initial["day"] = first  # le jour du rendez-vous, déjà mis (constat R42-3, D-841)
    if done_work and request.method == "GET":
        initial |= _done_work_initial(intervention)
    form = OfficeHoursForm(
        request.POST or None,
        workers=corrections.eligible_workers(intervention),
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        try:
            corrections.add_hours(
                intervention,
                actor=request.user,
                version=form.cleaned_data["version"],
                worker=form.cleaned_data["worker"],
                **form.times(),
            )
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            _corrected(request, intervention, "Heures ajoutées.")
            target = reverse("interventions:hours", kwargs={"number": number})
            if done_work and _without_hours(intervention):
                target += "?fait=1"
            return redirect(target)
    return _hours_page(request, intervention, form, done_work=done_work)


def _without_hours(intervention) -> list:
    """Les intervenants de l'intervention qui n'ont encore aucune heure, dans l'ordre des noms."""
    with_hours = set(
        intervention.time_entries.filter(removed_at__isnull=True).values_list(
            "worker_id", flat=True
        )
    )
    workers = (a.worker for a in intervention.assignments.select_related("worker"))
    return sorted((w for w in workers if w.pk not in with_hours), key=name_order)


def _done_work_initial(intervention) -> dict:
    """Le rendez-vous du travail déjà fait : son premier jour, ses heures précises s'il en a,
    et la première personne sans heures (recette R18-2)."""
    initial = {
        "day": intervention.appointment_start_date,
        "start_time": intervention.start_time,
        "end_time": intervention.end_time,
    }
    waiting = _without_hours(intervention)
    if waiting:
        initial["worker"] = waiting[0].pk
    return {key: value for key, value in initial.items() if value is not None}


@office
@require_POST
def set_counted(request, number):
    """Durée comptée d'un dépannage, déplacement compris (lot F6, FR-018) ; vide l'efface."""
    intervention = visible_intervention(request, number)
    form = CountedForm(request.POST)
    if form.is_valid():
        minutes = form.cleaned_data["counted"]
        try:
            changed = corrections.set_counted(
                intervention,
                actor=request.user,
                version=form.cleaned_data["version"],
                minutes=minutes,
            )
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if not changed:
                messages.info(request, NOTHING_CHANGED)
            elif minutes is None:
                messages.success(
                    request, "Durée comptée effacée : les heures saisies sont facturées."
                )
            else:
                messages.success(request, f"Durée comptée enregistrée : {duration_label(minutes)}.")
            return redirect("interventions:hours", number=number)
    hours_form = OfficeHoursForm(
        workers=corrections.eligible_workers(intervention),
        initial={"version": intervention.version},
    )
    return _hours_page(request, intervention, hours_form, counted_form=form)


@office
@require_POST
def timer_stop(request, number):
    """« Arrêter le chronomètre » sans heures, depuis la fiche (lot F6, FR-023, FR-024)."""
    intervention = visible_intervention(request, number)
    timer = request.POST.get("timer", "")
    if corrections.stop_timer(intervention, actor=request.user, timer=timer):
        messages.success(request, "Chronomètre arrêté : aucune heure n'est enregistrée.")
    else:
        messages.info(request, fieldwork.TIMER_NOT_RUNNING)
    return redirect("interventions:detail", number=number)


@office
@require_http_methods(["GET", "POST"])
def hours_correct(request, number, entry_id):
    intervention = visible_intervention(request, number)
    entry, back = _line_or_list(
        request, TimeEntry, intervention, entry_id, corrections.HOURS_GONE, "hours"
    )
    if back:
        return back
    initial = {
        "version": intervention.version,
        "day": entry.day,
        "start_time": entry.start_time,
        "end_time": entry.end_time,
        "duration": entry.duration_minutes,
        "outside_hours": entry.outside_hours,
    }
    form = OfficeHoursCorrectionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            new = corrections.correct_hours(
                intervention,
                entry.pk,
                actor=request.user,
                version=form.cleaned_data["version"],
                **form.times(),
            )
        except corrections.LineGoneError as gone:
            messages.error(request, sentences(gone.messages))
            return redirect("interventions:hours", number=number)
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if new is None:
                messages.info(request, NOTHING_CHANGED)
            else:
                _corrected(request, intervention, "Heures corrigées.")
            return redirect("interventions:hours", number=number)
    context = {"intervention": intervention, "entry": entry, "form": form}
    return render(request, "interventions/billing/hours_correct.html", context)


def _removal(request, number, remove, done) -> None:
    """Retrait d'une ligne par le bureau ; la ligne reste, marquée retirée."""
    intervention = visible_intervention(request, number)
    form = VersionForm(request.POST)
    if not form.is_valid():
        messages.error(request, INCOMPLETE)
        return
    try:
        remove(intervention, actor=request.user, version=form.cleaned_data["version"])
    except ValidationError as error:
        # Ligne retirée ou corrigée entre-temps, ou intervention changée : rien n'est fait.
        messages.error(request, sentences(error.messages))
    else:
        _corrected(request, intervention, done)


@office
@require_POST
def hours_remove(request, number, entry_id):
    _removal(
        request,
        number,
        lambda intervention, **kwargs: corrections.remove_hours(intervention, entry_id, **kwargs),
        "Heures retirées.",
    )
    return redirect("interventions:hours", number=number)


def _material_page(request, intervention, form):
    lines = intervention.material_lines.select_related("added_by", "removed_by")
    context = {
        "intervention": intervention,
        "form": form,
        "lines": [line for line in lines if not line.is_removed],
        "removed": [line for line in lines if line.is_removed],
        "units": UNITS,
        "suggestions": fieldwork.material_suggestions(request.user),
        "invoiced": intervention.status == Status.FACTUREE,
    }
    return render(request, "interventions/billing/material.html", context)


@office
@require_http_methods(["GET", "POST"])
def material(request, number):
    """« Corriger le matériel » : la liste, et du matériel ajouté par le bureau (D-047)."""
    intervention = visible_intervention(request, number)
    form = OfficeMaterialForm(request.POST or None, initial={"version": intervention.version})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            corrections.add_material(
                intervention,
                actor=request.user,
                version=data["version"],
                quantity=data["quantity"],
                unit=data["unit"],
                label=data["label"],
            )
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            _corrected(request, intervention, "Matériel ajouté.")
            return redirect("interventions:material", number=number)
    return _material_page(request, intervention, form)


@office
@require_http_methods(["GET", "POST"])
def material_correct(request, number, line_id):
    intervention = visible_intervention(request, number)
    line, back = _line_or_list(
        request, MaterialLine, intervention, line_id, corrections.MATERIAL_GONE, "material"
    )
    if back:
        return back
    initial = {
        "version": intervention.version,
        "quantity": line.quantity_display,
        "unit": line.unit,
        "label": line.label,
    }
    form = OfficeMaterialForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            new = corrections.correct_material(
                intervention,
                line.pk,
                actor=request.user,
                version=data["version"],
                quantity=data["quantity"],
                unit=data["unit"],
                label=data["label"],
            )
        except corrections.LineGoneError as gone:
            messages.error(request, sentences(gone.messages))
            return redirect("interventions:material", number=number)
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if new is None:
                messages.info(request, NOTHING_CHANGED)
            else:
                _corrected(request, intervention, "Matériel corrigé.")
            return redirect("interventions:material", number=number)
    context = {
        "intervention": intervention,
        "line": line,
        "form": form,
        "units": UNITS,
        "suggestions": fieldwork.material_suggestions(request.user),
    }
    return render(request, "interventions/billing/material_correct.html", context)


@office
@require_POST
def material_remove(request, number, line_id):
    _removal(
        request,
        number,
        lambda intervention, **kwargs: corrections.remove_material(intervention, line_id, **kwargs),
        "Matériel retiré.",
    )
    return redirect("interventions:material", number=number)


@office
@require_http_methods(["GET", "POST"])
def report(request, number):
    """« Corriger le compte rendu » : avant et après au journal (D-047, D-048)."""
    intervention = visible_intervention(request, number)
    form = OfficeReportForm(
        request.POST or None,
        initial={"version": intervention.version, "text": intervention.report},
    )
    conflict = False
    if request.method == "POST" and form.is_valid():
        try:
            changed = corrections.save_report(
                intervention,
                actor=request.user,
                version=form.cleaned_data["version"],
                text=form.cleaned_data["text"],
            )
        except StaleVersionError as stale:
            intervention = visible_intervention(request, number)
            _keep(form, intervention, stale)
            conflict = True
        except ValidationError as error:
            form.add_error("text", error)
        else:
            if changed:
                _corrected(request, intervention, "Compte rendu enregistré.")
            else:
                messages.info(request, NOTHING_CHANGED)
            return redirect("interventions:detail", number=number)
    context = {"intervention": intervention, "form": form, "conflict": conflict}
    return render(request, "interventions/billing/report.html", context)


# Journal ------------------------------------------------------------------------------------

ACTIONS = {
    "intervention.create": "Demande créée",
    "intervention.import": "Importée",  # lot L7 (D-476) : intervention sans bon importée
    "intervention.update": "Modification",
    "intervention.status": "Changement d'état",  # « État », jamais « Statut »
    "intervention.appointment": "Rendez-vous",
    "assignment.add": "Intervenant ajouté",
    "assignment.remove": "Intervenant retiré",
    "assignment.start": "Démarrage noté",  # « Démarrer » sur le terrain (L6, R3, D-069)
    "assignment.stop": "Arrêt noté",  # chronomètre arrêté sans heures (lot F6, D-263)
    "intervention.counted": "Durée comptée modifiée",  # bureau (lot F6, FR-018)
    "time_entry.add": "Heures ajoutées",
    "time_entry.update": "Heures corrigées",
    "time_entry.remove": "Heures retirées",
    "material.add": "Matériel ajouté",
    "material.update": "Matériel corrigé",
    "material.remove": "Matériel retiré",
    "attachment.add": "Pièce jointe ajoutée",
    "attachment.visibility": "Visibilité d'une pièce jointe",
    "attachment.remove": "Pièce jointe retirée",
    "export.report_pdf": "Rapport PDF produit",  # L5, D-056
    "export.report_sent": "Rapport envoyé",  # « Envoyer le rapport » (rang 9, D-469)
    "visit.record": "Passage enregistré",  # F1, D-191 : issue, preuve et empreintes
    "attachment.label": "Étiquette d'une photo",  # F1, D-197
    # Urgences (spec 004, D-217) : écrites par l'app des notifications, lues ici.
    "urgence.send": "Urgence envoyée",
    "urgence.propose": "Urgence proposée à l'équipe",
    "urgence.resend": "Urgence renvoyée",
    "urgence.answer": "Réponse à l'urgence",
    "urgence.take": "Urgence prise",
    "urgence.alert": "Urgence sans réponse",
    "urgence.withdrawn": "Proposition d'urgence retirée",
    "urgence.replaced": "Urgence remplacée par un nouvel envoi",
    "urgence.closed": "Urgence fermée",
    # Entretiens périodiques (lot F14, D-253) : écrit par le passage quotidien, lu ici.
    "intervention.maintenance": "Créée par l'entretien périodique",
    # bexio (lot F13, data-model.md, « Journal ») : sans montant ni secret ; les deux derniers
    # sont écrits sur l'intervention ou le chantier, les autres sur la connexion ou un demandeur.
    "bexio.connect": "bexio relié",
    "bexio.disconnect": "bexio déconnecté",
    "bexio.renew": "Connexion bexio à renouveler",
    "bexio.article": "Article de main-d'œuvre bexio choisi",
    "bexio.contact_link": "Contact bexio relié",
    "bexio.contact_unlink": "Lien au contact bexio retiré",
    "bexio.contact_create": "Contact créé dans bexio",
    "bexio.draft": "Facture préparée dans bexio",
    "bexio.invoiced": "Facturée d'après bexio",
    "bexio.seen": "Écart avec la facture bexio vu",
}
FIELDS = {
    "status": "État",
    "counted_minutes": "Durée comptée",
    "report": "Compte rendu",
    "invoice_ref": "Référence de facture",
    "closing_reason": "Motif",
    "continue_reason_kind": "Motif de « À poursuivre »",
    "continue_access": "Raison de l'accès impossible",  # T1, D-151
    "continue_reason": "Précision du motif",
    "continue_photo": "Photo du motif",
    "appointment": "Rendez-vous",
    "worker": "Intervenant",
    "visit": "Passage",
    "label": "Étiquette",
    "urgent": "Urgence",
    "due_date": "Échéance",
    **{
        name: str(Intervention._meta.get_field(name).verbose_name).capitalize()
        for name in services.EDITABLE
    },
    **{kind.value: kind.label for kind in AttachmentKind},
}


@dataclass(frozen=True)
class JournalRow:
    at: datetime
    who: str
    action: str
    field: str
    old: str
    new: str
    prints: tuple[str, ...] = ()


# Une action qui nomme déjà son champ ne le redit pas (relecture de l'iPhone : « Rendez-vous ·
# Rendez-vous », « Changement d'état · État ») : la cellule reste vide, et son « · » avec elle.
SAYS_ITS_FIELD = {
    ("intervention.status", "status"),
    ("intervention.appointment", "appointment"),
    ("visit.record", "visit"),
    ("assignment.add", "worker"),
    ("assignment.remove", "worker"),
}


def _prints(text: str) -> tuple[str, tuple[str, ...]]:
    """Les empreintes d'un passage (« récapitulatif SHA-256 … ») restent dans la base et le PDF ;
    à l'écran, elles se replient sous « Empreintes » (liste t1, V10)."""
    parts = text.split(" · ")
    prints = tuple(part for part in parts if "SHA-256 " in part)
    if not prints:
        return text, ()
    return " · ".join(part for part in parts if "SHA-256 " not in part), prints


def journal_row(entry) -> JournalRow:
    said = (entry.action, entry.field) in SAYS_ITS_FIELD
    new, prints = _prints(entry.new_value)
    return JournalRow(
        at=timezone.localtime(entry.at),
        who=entry.actor.display_name if entry.actor else "Système",
        action=ACTIONS.get(entry.action, entry.action),
        field="" if said else FIELDS.get(entry.field, entry.field),
        old=entry.old_value,
        new=new,
        prints=prints,
    )


@office
@require_GET
def journal(request, number):
    """Journal de l'intervention et de ses pièces jointes, le plus récent d'abord (D-051)."""
    intervention = visible_intervention(request, number)
    entries = (
        AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
        .select_related("actor")
        .order_by("-at", "-id")
    )
    page = _page(request, entries, JOURNAL_PAGE_SIZE)
    context = {
        "intervention": intervention,
        "page": page,
        "rows": [journal_row(entry) for entry in page.object_list],
    }
    return render(request, "interventions/billing/journal.html", context)
