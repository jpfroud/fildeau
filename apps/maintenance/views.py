"""Écrans des entretiens périodiques (spécification 014, contracts/routes.md).

Réservés au bureau, Direction et Bureau (D-257) : un technicien reçoit 403, un visiteur est
renvoyé à la connexion. Chaque geste passe par ``services``, sous le verrou de l'entretien et
avec sa version : une page périmée est refusée sans rien écraser.
"""

import re
from collections import Counter
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.submissions import AlreadyRecordedError, already, recorded_once
from apps.directory import pickers, search
from apps.directory.models import Building, Location

from . import display, forms, schedule, services
from .models import MaintenanceRule, Occurrence, State

PAGE_SIZE = 50  # comme les autres listes
# Renvoyé, « Nouvel entretien » mène à la liste, où le premier envoi se voit.
ALREADY = already("ouvrez l'entretien et corrigez-le")

office = access_policy("office")

# Filtre de la liste (FR-014) : actifs par défaut ; un filtre inconnu montre les actifs.
FILTERS = {
    "actifs": (State.ACTIVE, "Actifs"),
    "suspendus": (State.SUSPENDED, "Suspendus"),
    "arretes": (State.STOPPED, "Arrêtés et terminés"),
}
DEFAULT_FILTER = "actifs"
# Recherche du lieu sur la page de saisie : quelques immeubles, leurs lieux connus (T014).
PLACES_SHOWN = 8
# « Ajouter cette adresse » (D-431) : « Rue des Bains 12 » tapé devient la rue et le numéro.
# Un numéro seul est lu, pas l'adresse entière : pas de retour en arrière quadratique
# (CodeQL, py/polynomial-redos).
HOUSE_NUMBER = re.compile(r"\d+\s?[A-Za-z]?")
# Fiche (décision 9) : les dix demandes créées et les dix lignes du journal les plus récentes,
# puis « Voir tout », sur la même page (un entretien hebdomadaire crée 52 demandes par an).
SHEET_LINES = 10


def _rules():
    return MaintenanceRule.objects.select_related("location__building", "requester")


@office
@require_GET
def rule_list(request):
    key = request.GET.get("etat", DEFAULT_FILTER)
    if key not in FILTERS:
        key = DEFAULT_FILTER
    today = timezone.localdate()
    # « Terminé » : sa fin est passée, il ne demande plus rien ; il est avec les arrêtés (R08-11).
    finished = display.finished(_rules().filter(state=State.ACTIVE), today=today)
    ended = Q(pk__in=finished)
    counts = Counter(MaintenanceRule.objects.exclude(ended).values_list("state", flat=True))
    counts[State.STOPPED] += len(finished)
    filters = [
        (name, label, counts[state], name == key) for name, (state, label) in FILTERS.items()
    ]
    shown = Q(state=FILTERS[key][0])
    shown = shown | ended if key == "arretes" else shown & ~ended
    rows = display.rows(_rules().filter(shown), today=today)
    page = Paginator(rows, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(
        request,
        "maintenance/list.html",
        {
            "page": page,
            "filters": filters,
            "state": key,
            "query": "" if key == DEFAULT_FILTER else urlencode({"etat": key}),
        },
    )


def _place(request):
    """Lieu choisi par ``?lieu=`` (fiche du lieu, recherche de la page) ; inconnu : aucun."""
    pk = pickers.parse_id(request.GET.get("lieu"))
    if pk is None:
        return None
    return (
        Location.objects.select_related("building__managing_agency", "building__concierge")
        .filter(pk=pk)
        .first()
    )


def _places(request) -> tuple[str, list]:
    """Immeubles qui répondent à l'adresse tapée, avec leurs lieux connus (jamais créés ici)."""
    typed = request.GET.get("adresse", "").strip()[:100]
    found = []
    for building in search.buildings(typed)[:PLACES_SHOWN]:
        locations = list(search.locations(building)[: pickers.OPTIONS_SHOWN])
        found.append((building, locations))
    return typed, found


def _typed_building(request):
    """Immeuble connu où ajouter un lieu (``?immeuble=``) ; inconnu : aucun."""
    pk = pickers.parse_id(request.GET.get("immeuble"))
    return Building.objects.filter(pk=pk).first() if pk else None


def _typed_address(request) -> dict:
    """Valeurs de départ de « Ajouter cette adresse » : l'immeuble choisi, sinon l'adresse
    tapée dans la recherche, coupée en rue et numéro quand elle finit par un numéro."""
    building = _typed_building(request)
    if building is not None:
        return {"building_id": building.pk}
    typed = request.GET.get("adresse", "").strip()[:100]
    words = typed.split()
    for size in (2, 1):  # « 12 a » d'abord, puis « 12a » ou « 12 »
        number = " ".join(words[-size:])
        if len(words) > size and HOUSE_NUMBER.fullmatch(number):
            return {"street": " ".join(words[:-size]), "number": number}
    return {"street": typed}


def _page(request, form, *, rule=None, location=None, due=None):
    """Formulaire de saisie ou de modification. Sans lieu choisi : d'abord le choix du lieu,
    seul (recherche de l'adresse, lieux connus de l'immeuble) ; « Ajouter cette adresse » :
    l'adresse et le lieu saisis dans le formulaire, comme pour une demande (D-431). ``due`` : la
    prochaine échéance envoyée, recomptée si le rythme a changé (D-776)."""
    context = {"form": form, "rule": rule, "location": location, "new_place": form.new_place}
    if location is None and not form.new_place:
        typed, places = _places(request)
        context |= {"typed": typed, "places": places}
    else:
        values = forms.preview_values(form.data if form.is_bound else _initial(form))
        if rule is not None:
            context["proposed_due"] = due.proposed if due else form.initial.get("next_due")
        context |= {
            "requester": form.requester_picker(),
            "preview": _preview_context(values, rule, note=due.note if due else ""),
            "preview_fields": forms.PREVIEW_FIELDS,
        }
        if form.new_place:
            context |= {"place": form.place_pickers(), "common_places": pickers.common_places()}
        else:
            context["contact"] = services.site_contact(location)
    return render(request, "maintenance/form.html", context)


def _initial(form) -> dict:
    return {
        name: form.initial.get(name, form.fields[name].initial) for name in forms.PREVIEW_FIELDS
    }


def _create(request, form, today):
    data = form.cleaned_data
    requester = form.requester(actor=request.user)
    return services.create_rule(
        actor=request.user,
        location=form.place(actor=request.user, requester=requester),
        requester=requester,
        subject=data["subject"],
        description=data["description"],
        every=data["every"],
        unit=data["unit"],
        next_due=data["next_due"],
        ends_on=data["ends_on"],
        lead_days=data["lead_days"],
        usual_workers=form.chosen_workers(),
        today=today,
    )


@office
@require_http_methods(["GET", "POST"])
def create(request):
    today = timezone.localdate()
    if request.method == "POST":
        form = forms.NewRuleForm(request.POST, today=today)
        if form.is_valid():
            try:
                with recorded_once(request, form):
                    rule = _create(request, form, today)
            except AlreadyRecordedError:
                messages.info(request, ALREADY)
                return redirect("maintenance:list")
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "Entretien enregistré.")
                return redirect("maintenance:detail", pk=rule.pk)
        location = form.cleaned_data.get("location")
        return _page(request, form, location=location)
    if forms.NEW_PLACE in request.GET:
        initial = _typed_address(request)
        building = _typed_building(request)
        if building is not None:
            initial["requester_id"] = building.managing_agency_id
        form = forms.NewRuleForm(initial=initial, today=today, new_place=True)
        return _page(request, form)
    location = _place(request)
    initial = {}
    if location is not None:
        initial["location"] = location.pk
        # La régie de l'immeuble est proposée comme demandeur (T014) ; le bureau la change.
        initial["requester_id"] = location.building.managing_agency_id
    form = forms.NewRuleForm(initial=initial, today=today)
    return _page(request, form, location=location)


def _preview_context(values, rule=None, *, note: str = "") -> dict | None:
    """Rythme en toutes lettres et trois prochaines échéances avec leur jour de création ;
    ``note`` dit d'où vient la première quand le rythme change (D-776).

    Sur la page de modification, rythme et prochaine échéance inchangés : la série reste
    celle de l'entretien (départ d'origine, échéances servies), comme à l'enregistrement
    (services.update_rule) ; sinon elle part de la prochaine échéance saisie."""
    if values is None:
        return None
    today = timezone.localdate()
    words = schedule.describe(values["every"], values["unit"])
    rhythm = schedule.Rhythm(
        values["every"], values["unit"], values["next_due"], values["lead_days"], values["ends_on"]
    )
    since, served, same = values["next_due"], set(), False
    if rule is not None:
        served = services.served_dates(rule)
        current = schedule.next_due(schedule.Rhythm.of(rule), rule.counts_from, served)
        same = (values["every"], values["unit"], values["next_due"]) == (
            rule.every,
            rule.unit,
            current,
        )
        if same:
            rhythm = schedule.Rhythm(
                rule.every, rule.unit, rule.first_due, values["lead_days"], values["ends_on"]
            )
            since = rule.counts_from
        else:
            # Série changée : comptée d'aujourd'hui, une échéance déjà servie n'y revient pas.
            served = services.served_dates(rule, since=today)
    if not same and values["next_due"] < today:
        # Refusée à l'enregistrement : l'aperçu ne promet aucune demande (R08-7).
        return {"rhythm": words, "past": forms.PAST_DUE}
    return {
        "rhythm": words,
        "steps": schedule.upcoming(rhythm, since, served),
        "note": note,
        # Jour de création déjà arrivé : la demande vient au passage suivant (spec, cas limites).
        "today": today,
    }


@office
@require_GET
def preview(request):
    """Fragment de l'aperçu : lit les cinq champs du rythme, et le numéro de l'entretien sur la
    page de modification ; rien d'autre (revue technique R15)."""
    query, rule, due = request.GET, None, None
    pk = pickers.parse_id(query.get("entretien"))
    if pk is not None:
        rule = MaintenanceRule.objects.filter(pk=pk).first()
    if rule is not None:
        due = forms.next_due(query, rule, today=timezone.localdate())
        query = forms.with_next_due(query, due)
    note = due.note if due else ""
    context = {"preview": _preview_context(forms.preview_values(query), rule, note=note)}
    if due and due.moved:
        # Le champ suit le rythme pendant la frappe : lui et son champ caché, hors bande.
        field = forms.RuleForm(initial={"next_due": due.value}, rule=rule)["next_due"]
        context["moved_due"] = field.as_widget(attrs={"hx-swap-oob": "true"})
        context["proposed_due"] = due.proposed
    return render(request, "maintenance/_preview.html", context)


def _see_all(every: set, anchor: str) -> str:
    """Adresse de « Voir tout » d'une carte de la fiche, l'autre carte gardée ouverte."""
    query = urlencode([(name, "tout") for name in ("demandes", "journal") if name in every])
    return "?" + query + "#" + anchor


@office
@require_GET
def detail(request, pk):
    rule = get_object_or_404(_rules(), pk=pk)
    today = timezone.localdate()
    served = services.served_dates(rule)
    row = display.rows([rule], today=today)[0]
    steps = services.upcoming(rule, served) if rule.state == State.ACTIVE else []
    # « Voir tout » d'une carte garde l'autre ouverte. Sinon, une ligne de plus que celles
    # écrites dit s'il faut le lien.
    every = {name for name in ("demandes", "journal") if request.GET.get(name) == "tout"}
    requests_all, journal_all = "demandes" in every, "journal" in every
    occurrences = list(
        Occurrence.objects.filter(rule=rule)
        .select_related("intervention")
        .order_by("-due_date", "-pk")[: None if requests_all else SHEET_LINES + 1]
    )
    lines = display.journal(rule, limit=None if journal_all else SHEET_LINES + 1)
    context = {
        "rule": rule,
        "row": row,
        "steps": steps,
        "today": today,
        "occurrences": occurrences if requests_all else occurrences[:SHEET_LINES],
        "more_occurrences": not requests_all and len(occurrences) > SHEET_LINES,
        "all_requests_url": _see_all(every | {"demandes"}, "demandes-creees"),
        "workers": rule.usual_workers.order_by("last_name", "first_name", "username"),
        "journal": lines if journal_all else lines[:SHEET_LINES],
        "more_journal": not journal_all and len(lines) > SHEET_LINES,
        "all_journal_url": _see_all(every | {"journal"}, "journal-entretien"),
    }
    return render(request, "maintenance/detail.html", context)


@office
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    rule = get_object_or_404(_rules(), pk=pk)
    if rule.state == State.STOPPED:
        messages.error(request, services.STOPPED)
        return redirect("maintenance:detail", pk=rule.pk)
    today = timezone.localdate()
    initial = forms.RuleForm.initial_for(rule, next_due=services.next_due(rule))
    if request.method == "POST":
        due = forms.next_due(request.POST, rule, today=today)
        posted = forms.with_next_due(request.POST, due)
        form = forms.RuleForm(posted, rule=rule, initial=initial, today=today)
        if form.is_valid():
            data = form.cleaned_data
            try:
                # Refusée, la modification ne laisse ni demandeur, ni adresse créés pour elle.
                with transaction.atomic():
                    requester = form.requester(actor=request.user)
                    changed = services.update_rule(
                        rule.pk,
                        actor=request.user,
                        version=data["version"] or 0,
                        location=form.place(actor=request.user, requester=requester),
                        requester=requester,
                        subject=data["subject"],
                        description=data["description"],
                        every=data["every"],
                        unit=data["unit"],
                        next_due=data["next_due"],
                        ends_on=data["ends_on"],
                        lead_days=data["lead_days"],
                        usual_workers=form.chosen_workers(),
                        today=today,
                    )
            except services.StoppedRuleError as error:
                messages.error(request, error.message)
                return redirect("maintenance:detail", pk=rule.pk)
            except services.StaleRuleError as error:
                rule = get_object_or_404(_rules(), pk=pk)
                fresh = forms.RuleForm(
                    initial=forms.RuleForm.initial_for(rule, next_due=services.next_due(rule)),
                    rule=rule,
                    today=today,
                )
                messages.error(request, error.message)
                return _page(request, fresh, rule=rule, location=rule.location)
            done = "Entretien modifié."
            if due.note:
                done = f"{done} Prochaine échéance le {due.value:%d.%m.%Y}, {due.note}."
            if changed:
                messages.success(request, done)
            else:
                messages.info(request, "Aucune modification.")
            return redirect("maintenance:detail", pk=rule.pk)
        location = form.cleaned_data.get("location")
        return _page(request, form, rule=rule, location=location, due=due)
    # « Changer de lieu » : la recherche du lieu ; un lieu choisi (``?lieu=``) remplace l'ancien ;
    # « Ajouter cette adresse » (D-431) : une adresse et un lieu saisis, créés à l'enregistrement.
    if forms.NEW_PLACE in request.GET:
        form = forms.RuleForm(
            initial=initial | _typed_address(request), rule=rule, today=today, new_place=True
        )
        return _page(request, form, rule=rule)
    if "lieu" in request.GET:
        location = _place(request)
    elif "changer" in request.GET or "adresse" in request.GET:
        location = None
    else:
        location = rule.location
    if location is not None:
        initial["location"] = location.pk
    form = forms.RuleForm(initial=initial, rule=rule, today=today)
    return _page(request, form, rule=rule, location=location)


def _state_change(request, pk, change, done: str):
    rule = get_object_or_404(MaintenanceRule, pk=pk)
    version = pickers.parse_id(request.POST.get("version")) or 0
    try:
        change(rule.pk, actor=request.user, version=version)
    except ValidationError as error:
        messages.error(request, error.message)
    else:
        messages.success(request, done)
    return redirect("maintenance:detail", pk=rule.pk)


@office
@require_POST
def suspend(request, pk):
    return _state_change(request, pk, services.suspend, "Entretien suspendu : aucune demande.")


@office
@require_POST
def resume(request, pk):
    return _state_change(
        request,
        pk,
        services.resume,
        "Entretien repris : les échéances passées pendant la suspension ne sont pas rattrapées.",
    )


@office
@require_http_methods(["GET", "POST"])
def stop(request, pk):
    rule = get_object_or_404(_rules(), pk=pk)
    if request.method == "POST":
        return _state_change(request, pk, services.stop, "Entretien arrêté.")
    if rule.state == State.STOPPED:
        return redirect("maintenance:detail", pk=rule.pk)
    return render(request, "maintenance/stop.html", {"rule": rule})
