"""Écrans de l'intervenant : « Mon planning », sa semaine, la fiche et les saisies (D-031, D-035).

Seules les interventions affectées et planifiées s'ouvrent (``interventions_assigned_to``),
même pour un compte du bureau qui intervient aussi sur le terrain ; sinon 404. Rien de la
facturation n'y figure : ni demandeur, ni destinataire de la facture, ni référence du bon, ni
statut de facturation, ni prix. Une saisie n'est possible que sur une intervention
« Planifiée » ou « En cours » ; chaque écriture passe par ``fieldwork``, qui revérifie tout.

Les formulaires partent par HTMX (D-040) : en cas de succès, la réponse redirige par l'en-tête
HX-Redirect ; en cas d'erreur, la page revient avec la saisie gardée, et l'adresse ne change pas
(en-tête HX-Push-Url). Sans JavaScript, ce sont de simples envois suivis d'une redirection.
"""

from functools import partial
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect, push_url

from apps.core.policies import access_policy

from . import fieldwork, planning
from .access import interventions_assigned_to
from .forms_field import (
    UNITS,
    EndForm,
    MaterialForm,
    PhotoForm,
    ReportForm,
    StartForm,
    TimeEntryForm,
)
from .models import Assignment, AttachmentKind, duration_label
from .views_planning import with_workers

field = access_policy("field")

FINISH_IDS, CONTINUE_IDS = "fin_%s", "suite_%s"
ALREADY = "Déjà enregistré : cet envoi était bien arrivé."
NO_CHANGE = "Aucune modification."
APPLE_DEVICES = ("iPhone", "iPad", "iPod")


# Planning -----------------------------------------------------------------------------------


@field
@require_GET
def my_planning(request):
    """« Aujourd'hui », « À venir » et « Pas encore terminées » (US4-1, FR-035)."""
    lists = planning.worker_lists(request.user)
    return render(request, "interventions/field/planning.html", {"field_lists": lists})


@field
@require_GET
def week(request):
    """Ses interventions d'une semaine, passées comprises (FR-035, vue de L2)."""
    monday = planning.week_from(request.GET.get("semaine"))
    context = {"field_week": planning.worker_week(request.user, monday)}
    return render(request, "interventions/field/week.html", context)


# Outils communs -----------------------------------------------------------------------------


def _intervention(request, number, *, full=False):
    queryset = interventions_assigned_to(request.user).select_related("location__building")
    if full:
        queryset = with_workers(queryset.select_related("onsite_contact", "report_updated_by"))
    return get_object_or_404(queryset, number=number)


# Pages où revenir après un envoi, nommées par le champ « retour » : une liste fermée, jamais
# une adresse reçue (pas de redirection ouverte). Le rapport y ramène ce qu'on y a ouvert :
# « Modifier », les photos et le matériel (D-148) ; sans le champ, ou fermée, c'est la fiche.
RETURNS = {"fin": "field:end"}


def _return_to(request) -> str:
    """« fin » si l'envoi ou l'adresse le demande, sinon "" (toute autre valeur est ignorée)."""
    value = request.POST.get("retour") or request.GET.get("retour", "")
    return value if value in RETURNS else ""


def _back(request, intervention, *, closed=False):
    """Retour à la fiche, ou à la page de ``RETURNS`` demandée tant que l'intervention est
    ouverte : par l'en-tête HX-Redirect pour HTMX, sinon une redirection."""
    name = "field:detail" if closed else RETURNS.get(_return_to(request), "field:detail")
    url = reverse(name, args=[intervention.number])
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)


def _form_page(request, template, context):
    """Page d'un formulaire de saisie ; revenue par HTMX (envoi refusé), l'adresse reste la même.

    HTMX 2.0.10 ignore ``hx-push-url="false"`` sur un formulaire « boosté » : sans l'en-tête,
    l'envoi refusé ajouterait l'adresse du formulaire à l'historique et perdrait « ?terminer=1 ».
    """
    context.setdefault("retour", _return_to(request))
    response = render(request, template, context)
    if request.htmx:
        push_url(response, False)
    return response


def _closed(request, intervention):
    messages.info(request, fieldwork.locked_message(intervention))
    return _back(request, intervention, closed=True)


def _done(request, intervention, outcome, message):
    if outcome.replayed:
        messages.info(request, ALREADY)
    elif outcome.changed:
        messages.success(request, message)
    else:
        messages.info(request, NO_CHANGE)
    return _back(request, intervention)


def _write(request, intervention, form, action, message):
    """Écriture d'un formulaire valide ; None si elle est refusée (l'erreur va au formulaire)."""
    try:
        outcome = action()
    except fieldwork.FieldLockedError as error:
        messages.info(request, error.message)
        return _back(request, intervention, closed=True)
    except ValidationError as error:
        form.add_error(None, error)
        return None
    return _done(request, intervention, outcome, message)


def _token(form):
    return form.cleaned_data["token"]


def route_url(intervention, user_agent: str) -> str:
    """Itinéraire : Plans d'Apple sur iPhone et iPad, Google Maps ailleurs (D-035).

    L'adresse ne part chez ce service que si l'intervenant touche le lien.
    """
    address = str(intervention.location.building)
    apple = any(device in user_agent for device in APPLE_DEVICES) or (
        "Macintosh" in user_agent and "Mobile" in user_agent
    )
    if apple:
        return "https://maps.apple.com/?" + urlencode({"daddr": address})
    return "https://www.google.com/maps/dir/?" + urlencode({"api": "1", "destination": address})


def _my_start(intervention, user):
    return next(
        (a.started_at for a in intervention.assignments.all() if a.worker_id == user.pk), None
    )


def _photos(intervention):
    """Photos que le terrain voit : celles que le bureau a masquées n'y sont pas (D-020)."""
    return intervention.attachments.filter(
        kind=AttachmentKind.PHOTO, visible_to_field=True, removed_at__isnull=True
    ).select_related("uploaded_by")


# Fiche --------------------------------------------------------------------------------------


@field
@require_GET
def detail(request, number):
    """Fiche de L2, plus l'itinéraire, l'appel, les saisies et les actions (US4-2, FR-036)."""
    intervention = _intervention(request, number, full=True)
    context = {
        "intervention": intervention,
        "files": intervention.attachments.filter(
            visible_to_field=True, removed_at__isnull=True
        ).select_related("uploaded_by"),
        "entries": intervention.time_entries.filter(removed_at__isnull=True).select_related(
            "worker", "entered_by"
        ),
        "material": intervention.material_lines.filter(removed_at__isnull=True),
        "started_at": _my_start(intervention, request.user),
        "others": [
            a.worker.display_name
            for a in intervention.assignments.all()
            if a.worker_id != request.user.pk
        ],
        "slot_label": planning.slot_label(intervention),
        "route": route_url(intervention, request.headers.get("User-Agent", "")),
        "start_form": StartForm(),
        "locked_message": fieldwork.locked_message(intervention),
    }
    return render(request, "interventions/field/detail.html", context)


@field
@require_POST
def start(request, number):
    """« Démarrer » (US4-3) : heure notée, « En cours » au premier démarrage."""
    intervention = _intervention(request, number)
    form = StartForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(form.errors["token"]))
        return _back(request, intervention)
    try:
        outcome = fieldwork.start(intervention, actor=request.user, token=_token(form))
    except fieldwork.FieldLockedError as error:
        messages.info(request, error.message)
        return _back(request, intervention)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return _back(request, intervention)
    if outcome.replayed:
        messages.info(request, ALREADY)
    else:
        at = f"{timezone.localtime(outcome.started_at):%H:%M}"
        if outcome.changed:
            messages.success(request, f"Intervention {intervention.number} démarrée à {at}.")
        else:
            messages.info(request, f"Vous l'aviez déjà démarrée à {at}.")
    return _back(request, intervention)


# Heures -------------------------------------------------------------------------------------


def _removable_entries(intervention, user):
    entries = intervention.time_entries.filter(removed_at__isnull=True).select_related(
        "worker", "entered_by"
    )
    return [(entry, user.pk in (entry.entered_by_id, entry.worker_id)) for entry in entries]


@field
@require_http_methods(["GET", "POST"])
def hours(request, number):
    """Heures pour soi ou un collègue affecté ; « Terminer » reprend le démarrage (FR-037)."""
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    now = timezone.localtime()
    initial = {"day": now.date(), "workers": [request.user.pk]}
    started = (
        Assignment.objects.filter(intervention=intervention, worker=request.user)
        .values_list("started_at", flat=True)
        .first()
    )
    if request.GET.get("terminer") and started is not None:
        started = timezone.localtime(started)
        initial |= {
            "day": started.date(),
            "start_time": started.time().replace(second=0, microsecond=0),
            "end_time": now.time().replace(second=0, microsecond=0),
            "from_timer": True,
        }
    form = TimeEntryForm(
        request.POST or None, intervention=intervention, user=request.user, initial=initial
    )
    if request.method == "POST":
        if form.is_valid():
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.record_hours,
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    **form.hours(),
                ),
                "Heures enregistrées.",
            )
            if response:
                return response
        elif not intervention.is_field_open:
            return _closed(request, intervention)
    context = {
        "intervention": intervention,
        "form": form,
        "entries": _removable_entries(intervention, request.user),
        "timer": bool(request.GET.get("terminer") and started),
    }
    return _form_page(request, "interventions/field/hours.html", context)


def _removal(request, intervention, remove, message):
    try:
        removed = remove()
    except fieldwork.FieldLockedError as error:
        messages.info(request, error.message)
        return _back(request, intervention, closed=True)
    else:
        if removed:
            messages.success(request, message)
        else:
            messages.info(request, NO_CHANGE)
    return _back(request, intervention)


@field
@require_POST
def hours_remove(request, number, pk):
    intervention = _intervention(request, number)
    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_time_entry, intervention, pk, actor=request.user),
        "Heures retirées.",
    )


# Matériel -----------------------------------------------------------------------------------


@field
@require_http_methods(["GET", "POST"])
def material(request, number):
    """Matériel utilisé, avec des suggestions qui ne révèlent rien d'ailleurs (D-037)."""
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    form = MaterialForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.add_material,
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    quantity=data["quantity"],
                    unit=data["unit"],
                    label=data["label"],
                ),
                "Matériel ajouté.",
            )
            if response:
                return response
        elif not intervention.is_field_open:
            return _closed(request, intervention)
    lines = intervention.material_lines.filter(removed_at__isnull=True)
    context = {
        "intervention": intervention,
        "form": form,
        "lines": [(line, line.added_by_id == request.user.pk) for line in lines],
        "suggestions": fieldwork.material_suggestions(request.user),
        "units": UNITS,
    }
    return _form_page(request, "interventions/field/material.html", context)


@field
@require_POST
def material_remove(request, number, pk):
    intervention = _intervention(request, number)
    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_material, intervention, pk, actor=request.user),
        "Matériel retiré.",
    )


# Photos -------------------------------------------------------------------------------------


@field
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def photos(request, number):
    """Photos de l'appareil photo ou de la galerie, réduites avant l'enregistrement (D-038).

    Le formulaire ne lit que les en-têtes ; les photos ne sont décodées qu'après le jeton
    d'envoi et le contrôle « intervention ouverte » (revue de sécurité de L6, M1, D-065).
    Hors de la transaction de la requête : le verrou de ces contrôles est rendu avant le
    décodage, qui peut durer quelques secondes ; un collègue n'attend pas pour écrire sur la
    même intervention. ``fieldwork.add_photos`` refait les contrôles et enregistre tout ou rien.
    """
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    form = PhotoForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            count = len(form.cleaned_data["uploads"])
            response = _write(
                request,
                intervention,
                form,
                partial(
                    fieldwork.add_photos_from,
                    intervention,
                    form.reduce,
                    actor=request.user,
                    token=_token(form),
                ),
                f"{count} photos ajoutées." if count > 1 else "Photo ajoutée.",
            )
            if response:
                return response
        elif not intervention.is_field_open:
            return _closed(request, intervention)
    context = {
        "intervention": intervention,
        "form": form,
        "photos": [
            (photo, photo.uploaded_by_id == request.user.pk) for photo in _photos(intervention)
        ],
    }
    return _form_page(request, "interventions/field/photos.html", context)


@field
@require_POST
def photo_remove(request, number, pk):
    intervention = _intervention(request, number)
    return _removal(
        request,
        intervention,
        partial(fieldwork.remove_photo, intervention, pk, actor=request.user),
        "Photo retirée.",
    )


# Compte rendu -------------------------------------------------------------------------------


@field
@require_http_methods(["GET", "POST"])
def report(request, number):
    """Compte rendu commun : une modification simultanée est montrée, jamais écrasée (D-039)."""
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    initial = {"text": intervention.report, "base": fieldwork.fingerprint(intervention.report)}
    form = ReportForm(request.POST or None, initial=initial)
    conflict = None
    if request.method == "POST":
        if form.is_valid():
            try:
                outcome = fieldwork.save_report(
                    intervention,
                    actor=request.user,
                    token=_token(form),
                    text=form.cleaned_data["text"],
                    base=form.cleaned_data["base"],
                )
            except fieldwork.FieldLockedError as error:
                messages.info(request, error.message)
                return _back(request, intervention, closed=True)
            except fieldwork.ReportConflictError as error:
                conflict = error
                # Le texte saisi reste ; l'empreinte devient celle de la version de l'autre.
                data = request.POST.copy()
                data["base"] = fieldwork.fingerprint(error.current)
                form = ReportForm(data)
                form.is_valid()
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return _done(request, intervention, outcome, "Compte rendu enregistré.")
        elif not intervention.is_field_open:
            return _closed(request, intervention)
    context = {"intervention": intervention, "form": form, "conflict": conflict}
    return _form_page(request, "interventions/field/report.html", context)


# Fin de l'intervention ----------------------------------------------------------------------


@field
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def end(request, number):
    """Récapitulatif et avertissements, puis « Terminée » ou « À poursuivre » (US4-9, D-151).

    Hors de la transaction de la requête, comme les photos (D-065) : la photo facultative de
    « À poursuivre » se décode verrou rendu ; ``fieldwork`` fait chaque écriture en une
    transaction et revérifie tout.
    """
    intervention = _intervention(request, number)
    if request.method == "GET" and not intervention.is_field_open:
        return _closed(request, intervention)
    # Deux formulaires sur la page : des identifiants distincts pour chacun.
    finish_form, continue_form = EndForm(auto_id=FINISH_IDS), EndForm(auto_id=CONTINUE_IDS)
    if request.method == "POST":
        finishing = request.POST.get("outcome") == "terminee"
        form = EndForm(
            request.POST,
            request.FILES or None,
            auto_id=FINISH_IDS if finishing else CONTINUE_IDS,
        )
        if form.is_valid():
            data = form.cleaned_data
            if data["outcome"] == "terminee":
                action = partial(
                    fieldwork.finish, intervention, actor=request.user, token=_token(form)
                )
                message = f"Intervention {intervention.number} terminée."
            else:
                action = partial(
                    fieldwork.to_continue_from,
                    intervention,
                    form.reduce,
                    actor=request.user,
                    token=_token(form),
                    kind=data["kind"],
                    access=data["access"],
                    reason=data["reason"],
                )
                message = f"Intervention {intervention.number} mise « À poursuivre »."
            response = _write(request, intervention, form, action, message)
            if response:
                return response
        elif not intervention.is_field_open:
            return _closed(request, intervention)
        if finishing:
            finish_form = form
        else:
            continue_form = form
    minutes = sum(entry.minutes for entry in intervention.time_entries.filter(removed_at=None))
    # Comme la page des photos : on ne retire que les siennes (corbeille sur la vignette).
    photos = [(photo, photo.uploaded_by_id == request.user.pk) for photo in _photos(intervention)]
    context = {
        "intervention": intervention,
        "retour": "",
        "finish_form": finish_form,
        "continue_form": continue_form,
        "warnings": fieldwork.end_warnings(intervention, request.user),
        "hours_total": duration_label(minutes) if minutes else "Aucune",
        "material": intervention.material_lines.filter(removed_at__isnull=True),
        "photos": photos,
        "photo_count": len(photos),
    }
    return _form_page(request, "interventions/field/end.html", context)
