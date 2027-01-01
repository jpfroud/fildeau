"""Écrans des chantiers : liste, fiche, fiche du bureau, étapes, fin et réouverture.

Pages communes (liste, fiche, fin et réouverture) : politique « authenticated » et filtre par
objet (``worksites_visible_to``) : un chantier non visible répond 404. Pages du bureau :
politique « office » (403 pour un technicien). Un geste visible mais interdit (terminer
l'étape d'une autre équipe) : 403 (D-228, contracts/routes.md). Fin annoncée (lot F11) :
politique « subcontractor », une de ses étapes seulement (sinon 404, que la liste fermée des
sous-traitants rend 403).
"""

from datetime import date

from django.contrib import messages
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.sections import TABS as SECTION_TABS
from apps.core.seen import locked
from apps.core.submissions import ALREADY, AlreadyRecordedError, already, recorded_once
from apps.directory import services as directory
from apps.directory.pickers import parse_id
from apps.interventions.views_field import route_url

from . import boxes, crew, extras, files, notify, provider, services, sheets, shift, states, usual
from .access import can_act_on_step, field_documents, worksites_visible_to
from .forms import (
    TEAM_READS,
    AnnounceForm,
    InvoiceForm,
    NewStepForm,
    NewWorksiteForm,
    ShiftForm,
    StepForm,
    UsualStepsForm,
    WorksiteForm,
    planned_steps,
    search_filter,
)
from .models import Step

office = access_policy("office")
everyone = access_policy("authenticated")
announcer = access_policy("subcontractor")
USUAL_STEPS_SAVED = "Étapes habituelles enregistrées."
CONTACT_FIELDS = ("contact_name", "contact_phone")
# Champs absents de certaines pages : ce qui n'est pas envoyé reste tel quel.
SENT_ONLY = (*CONTACT_FIELDS, *services.FROZEN_FIELDS)

TABS = ("etapes", "photos", "plans", "documents")
# Ordre de la liste : en cours d'abord (les retards avec eux), puis en préparation, terminés,
# facturés, annulés ; à état égal, la fin la plus proche.
STATE_ORDER = {
    states.RUNNING: 0,
    states.PREPARATION: 1,
    states.FINISHED: 2,
    states.INVOICED: 3,
    states.CANCELLED: 4,
}
# Chantiers dont la liste écrit l'étape à suivre (lot L5, C-G6).
ACTIVE = frozenset({states.PREPARATION, states.RUNNING})


def _visible(user):
    return worksites_visible_to(user).select_related(
        "requester", "building", "manager", "invoiced_by", "cancelled_by"
    )


def visible_worksite(request, number):
    return get_object_or_404(_visible(request.user), number=number)


def corrected_worksite(request, number):
    """Le chantier d'une page qui corrige ce qui y est déjà enregistré (D-661, D-671) : à l'envoi,
    verrouillé dès sa lecture, comme le font tous ses services. Ce que la page compare et ce
    qu'elle remplace sont alors la même chose, même pour deux envois au même instant."""
    return locked(request, _visible(request.user), number=number)


def is_stale(form) -> bool:
    """Le formulaire remplacerait ce que quelqu'un d'autre vient d'enregistrer (D-661)."""
    return form.has_error(NON_FIELD_ERRORS, code="stale")


def active_step(worksite, step_id) -> Step:
    """Étape non retirée de ce chantier, sinon 404."""
    queryset = Step.objects.filter(worksite=worksite, removed_at__isnull=True)
    step = get_object_or_404(queryset, pk=step_id)
    step.worksite = worksite
    return step


def own_step(request, worksite, step_id) -> Step:
    """Étape non retirée de ce chantier dont il est dans l'équipe (lot F11) ; sinon 404."""
    queryset = Step.objects.filter(worksite=worksite, removed_at__isnull=True, team=request.user)
    step = get_object_or_404(queryset, pk=step_id)
    step.worksite = worksite
    return step


def to_detail(worksite, tab: str = "etapes"):
    response = redirect("worksites:detail", number=worksite.number)
    if tab in TABS and tab != "etapes":
        response["Location"] += f"?onglet={tab}"
    return response


def refused(request, error: ValidationError) -> None:
    """Message du refus ; au terrain, jamais un mot de la facturation (D-221)."""
    codes = {getattr(item, "code", None) for item in error.error_list}
    if services.INVOICED_CODE in codes and not request.user.allows("office"):
        messages.error(request, services.FROZEN_FOR_FIELD)
        return
    messages.error(request, " ".join(error.messages))


# Liste --------------------------------------------------------------------------------------


@office
@require_GET
def deadline_list(request):
    """Toutes les échéances, offres à rendre comprises (« Voir tout » du tableau de bord, D-829)."""
    lines = provider.deadlines(timezone.localdate())
    return render(request, "worksites/deadlines.html", {"lines": lines})


def _list_order(item: sheets.Card, today: date) -> tuple:
    return (STATE_ORDER[item.state], item.next_end or item.last_day or today, item.number)


@everyone
@require_GET
def worksite_list(request):
    """Liste au style s1-16 (FR-001) : recherche et filtre d'état ; le terrain voit ses
    chantiers seulement (FR-010), sans « Annulés » ni client (D-221)."""
    is_office = request.user.allows("office")
    today = timezone.localdate()
    names = states.OFFICE_FILTERS if is_office else states.FIELD_FILTERS
    chosen = request.GET.get("etat", states.DEFAULT_FILTER)
    if chosen not in names:
        chosen = states.DEFAULT_FILTER
    query = " ".join(request.GET.get("q", "").split())[:100]
    queryset = worksites_visible_to(request.user)
    if query:
        queryset = queryset.filter(search_filter(query, office=is_office))
    wanted = states.FILTERS[chosen][1]
    found = list(sheets.rows(queryset, today))
    cards = [sheets.card(row, today, office=is_office) for row in found]
    kept = [(row, item) for row, item in zip(found, cards, strict=True) if item.state in wanted]
    # Étape à suivre de chaque chantier actif, en une requête (lot L5, C-G6) ; au terrain, la sienne
    # d'abord, avec ses deux dates (R39-3, D-802).
    active = [row for row, item in kept if item.state in ACTIVE]
    focus = sheets.focus(active, today, person=None if is_office else request.user)
    # Au bureau, les travaux en plus qui attendent sa décision, sans ouvrir la fiche (D-805).
    waiting = extras.to_decide([row.pk for row, _ in kept]) if is_office else {}
    shown = sorted(
        (
            sheets.with_to_decide(
                sheets.with_focus(item, focus.get(item.number)), waiting.get(row.pk, 0)
            )
            for row, item in kept
        ),
        key=lambda item: _list_order(item, today),
    )
    # Décision 16 : chaque filtre dit son nombre, compté sur les cartes déjà lues.
    filters = [
        (name, label, sum(item.state in wanted_by for item in cards))
        for name in names
        for label, wanted_by in [states.FILTERS[name]]
    ]
    return render(
        request,
        "worksites/list.html",
        {
            "cards": shown,
            "count_label": sheets.count_text(len(shown)),
            "filters": filters,
            # Cherché dans « Actifs », trouvé ailleurs (un chantier facturé, par exemple) : la page
            # le dit et y mène (R38-11).
            "chosen_label": states.FILTERS[chosen][0],
            "elsewhere": sheets.count_text(len(cards)) if query and cards and not shown else "",
            "chosen": chosen,
            "query": query,
            "is_office": is_office,
        },
    )


# Fiche --------------------------------------------------------------------------------------


@everyone
@require_GET
def detail(request, number):
    """Même fiche au bureau et au téléphone (FR-011, D-229) ; le bureau a son panneau."""
    worksite = visible_worksite(request, number)
    tab = request.GET.get("onglet", "etapes")
    if tab not in TABS:
        tab = "etapes"
    today = timezone.localdate()
    sheet = sheets.sheet(
        worksite,
        request.user,
        today,
        field_documents(request.user, worksite),
        papers=boxes.papers(request.user, worksite),
        history_all=request.GET.get("historique") == "tout",
    )
    context = {
        "sheet": sheet,
        "tab": tab,
        "number": worksite.number,
        # Itinéraire depuis l'adresse du chantier, par le lien des interventions (rang 12, D-480).
        "route": route_url(worksite),
        # Encadrés des apps du dessus pour l'onglet affiché : sous les plans et documents,
        # « Ajouter à l'immeuble » (D-538) ; sous les étapes, le matériel pris au dépôt (lot F9).
        "boxes": boxes.boxes(request, worksite, tab),
    }
    if sheet.office is not None:
        context["invoice_form"] = InvoiceForm(initial=InvoiceForm.initial_for(worksite))
    return render(request, "worksites/detail.html", context)


def _form_page(request, form, *, worksite=None, title, plan=None, blocks=()):
    """Page de la fiche ; à la création, les lignes des étapes habituelles (rang 10, D-485)."""
    return render(
        request,
        "worksites/form.html",
        {
            "form": form,
            "pickers": form.pickers(),
            "number": worksite and worksite.number,
            # Facturé : son devis et son budget se lisent, avec la phrase qui dit comment les
            # rouvrir (R38-2, D-674).
            "settled": worksite if worksite and worksite.is_invoiced else None,
            "settled_text": services.SHEET_FROZEN,
            "title": title,
            "plan": plan,
            # Les libellés des étapes sont lus par l'équipe (spec 024, FR-015, revue M2).
            "team_reads": TEAM_READS,
            # Blocs des apps du dessus sur « Nouveau chantier » (lot F13, devis bexio).
            "blocks": blocks,
        },
    )


def _directory_choices(form, actor) -> tuple:
    """Client et lieu : choisis, ou repris s'ils sont déjà connus, sinon créés (D-023)."""
    data = form.cleaned_data
    requester = data["requester"]
    if requester is None:
        requester, _ = directory.find_or_create_requester(
            kind=data["requester_kind"],
            name=data["requester_name"],
            actor=actor,
            phone=data.get("requester_phone", ""),
            email=data.get("requester_email", ""),
        )
    building = data["building"]
    if building is None:
        building, _ = directory.find_or_create_building(
            street=data["street"],
            number=data["number"],
            postal_code=data["postal_code"],
            city=data["city"],
            actor=actor,
        )
    return requester, building


def _save_cover(request, worksite, uploaded) -> bool:
    """Image envoyée avec la fiche : une photo du chantier, choisie comme sa photo."""
    if not uploaded:
        return True
    try:
        added = files.add_photos(worksite, files.reduce_all([uploaded]), actor=request.user)
        services.set_cover(worksite, added[0], actor=request.user)
    except ValidationError as error:
        refused(request, error)
        return False
    return True


# Renvoyé, « Nouveau chantier » mène à la liste : la saisie ne dit pas quel chantier elle a créé.
CREATED_ALREADY = already("ouvrez le chantier et corrigez-le")


def _created_text(worksite, steps: int) -> str:
    if not steps:
        return f"Chantier {worksite.number} créé."
    plural = "s" if steps > 1 else ""
    return f"Chantier {worksite.number} créé avec {steps} étape{plural}."


def _create(request, form, plan) -> tuple:
    """Le chantier et ses étapes datées, avec le client et le lieu choisis ou saisis."""
    data = form.cleaned_data
    requester, building = _directory_choices(form, request.user)
    # Un seul message par personne pour le chantier et ses étapes (spec 024, FR-016, T034).
    with notify.record(request.user):
        worksite = services.create_worksite(
            actor=request.user,
            name=data["name"],
            requester=requester,
            building=building,
            team=data["team"],
            contact_name=data["contact_name"],
            contact_phone=data["contact_phone"],
            quote_reference=data["quote_reference"],
            quote_amount=data["quote_amount"],
            hours_budget=data["hours_budget"],
            manager=data["manager"],
        )
        # Dans l'ordre de la fiche (dates, puis page) : le rang écrit dans les messages de l'équipe
        # est celui de l'étape une fois toutes créées (revue GStack, cas limites).
        dated = plan.dated() if plan.is_bound else []
        rows = sorted(dated, key=lambda row: (row["start_date"], row["end_date"]))
        steps = [
            services.add_step(
                worksite,
                actor=request.user,
                label=row["label"],
                start_date=row["start_date"],
                end_date=row["end_date"],
                slot=row["slot"],
                start_time=row["start_time"],
                end_time=row["end_time"],
                team=data["team"],
            )
            for row in rows
        ]
    return worksite, steps


@office
@require_http_methods(["GET", "POST"])
def create(request):
    """Nouveau chantier (FR-002) : numéroté à l'envoi, « En préparation ». Les étapes habituelles
    qui ont leurs dates sont créées avec lui, avec son équipe par défaut (rang 10, D-485, D-413) ;
    les autres restent proposées sur la fiche ; une seule ligne refusée et rien n'est créé."""
    title = "Nouveau chantier"
    if request.method != "POST":
        return _form_page(
            request,
            NewWorksiteForm(initial=WorksiteForm.start_values(request.GET)),
            title=title,
            plan=planned_steps(labels=usual.labels()),
            blocks=boxes.creation_blocks(request),
        )
    form = NewWorksiteForm(request.POST, request.FILES)
    plan = planned_steps(request.POST)
    plan_ok = plan.is_valid() if plan.is_bound else True
    if not (form.is_valid() and plan_ok):
        return _form_page(request, form, title=title, plan=plan)
    try:
        with recorded_once(request, form):
            worksite, steps = _create(request, form, plan)
    except AlreadyRecordedError:
        messages.info(request, CREATED_ALREADY)
        return redirect("worksites:list")
    except ValidationError as error:
        form.add_error(None, error)
        return _form_page(request, form, title=title, plan=plan)
    _save_cover(request, worksite, form.cleaned_data.get("cover_upload"))
    messages.success(request, _created_text(worksite, len(steps)))
    _warn(request, steps)
    return to_detail(worksite)


def _usual_steps(*, lock: bool = False) -> dict:
    return {"labels": "\n".join(usual.labels(lock=lock))}


@office
@require_http_methods(["GET", "POST"])
def usual_steps_settings(request):
    """Onglet « Chantiers » de Paramètres (rang 10, D-485) : la liste proposée à
    « Nouveau chantier », réglée par le bureau (Direction et Bureau)."""
    if request.method == "POST":
        form = UsualStepsForm(request.POST, initial=_usual_steps(lock=True))
        if form.is_valid():
            try:
                changed = usual.save(form.cleaned_data["labels"], actor=request.user)
            except ValidationError as error:
                form.add_error("labels", error)
            else:
                if changed:
                    messages.success(request, USUAL_STEPS_SAVED)
                else:
                    messages.info(request, "Aucune modification.")
                return redirect("usual_steps:settings")
    else:
        form = UsualStepsForm(initial=_usual_steps())
    # Un seul onglet de Paramètres pour ce rôle (le Bureau, D-345) : pas d'onglet, mais le titre
    # de la page et sa flèche de retour (relecture iOS R-127, D-539).
    tabs = [tab for tab in SECTION_TABS["settings"] if request.user.allows(tab.policy)]
    return render(request, "worksites/usual_steps.html", {"form": form, "alone": len(tabs) < 2})


@office
@require_http_methods(["GET", "POST"])
def edit(request, number):
    """Fiche du chantier (FR-002) ; refusée sur un chantier annulé (D-224), et quand elle
    remplacerait ce que quelqu'un d'autre vient d'y corriger (D-671)."""
    worksite = corrected_worksite(request, number)
    title = f"Modifier le chantier {worksite.number}"
    if worksite.is_cancelled:
        messages.error(request, services.CANCELLED)
        return to_detail(worksite)
    saved = {"worksite": worksite, "initial": WorksiteForm.initial_for(worksite)}
    if request.method != "POST":
        return _form_page(request, WorksiteForm(**saved), worksite=worksite, title=title)
    form = WorksiteForm(request.POST, request.FILES, **saved)
    if not form.is_valid():
        return _form_page(request, form, worksite=worksite, title=title)
    data = form.cleaned_data
    try:
        requester, building = _directory_choices(form, request.user)
        changed = services.update_worksite(
            worksite,
            actor=request.user,
            team=data["team"],
            name=data["name"],
            requester=requester,
            building=building,
            manager=data["manager"],
            cover=data.get("cover"),
            # Le contact manque à une fiche ouverte avant la mise en ligne (rang 12, D-071), le
            # devis et le budget à celle d'un chantier facturé (D-674) : ils restent.
            **{name: data[name] for name in SENT_ONLY if name in request.POST},
        )
    except ValidationError as error:
        form.add_error(None, error)
        return _form_page(request, form, worksite=worksite, title=title)
    if data.get("cover_upload") and _save_cover(request, worksite, data["cover_upload"]):
        changed.append("photo du chantier")
    if changed:
        messages.success(request, f"Chantier {worksite.number} enregistré.")
    else:
        messages.info(request, "Aucune modification.")
    return to_detail(worksite)


@office
@require_POST
def cancel(request, number):
    """Annulation (FR-062) ; refusée, avec un message, si le chantier est facturé."""
    worksite = visible_worksite(request, number)
    try:
        if services.cancel(worksite, actor=request.user):
            messages.success(request, f"Chantier {worksite.number} annulé.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@office
@require_POST
def restore(request, number):
    worksite = visible_worksite(request, number)
    if services.restore(worksite, actor=request.user):
        messages.success(request, f"Chantier {worksite.number} réactivé.")
    return to_detail(worksite)


def _invoiced_meanwhile(worksite, data) -> str:
    """Quelqu'un a noté ou effacé la facture entre-temps (D-671) : les deux références sont dites,
    et la fiche rouverte montre celle qui est enregistrée."""
    found = worksite.invoice_reference
    news = f"noter la facture « {found} »" if found else "effacer la référence de la facture"
    typed = " ".join(data.get("invoice_reference", "").split())
    mine = f"« {typed} » n'est pas enregistrée" if typed else "rien n'est effacé"
    return f"Quelqu'un vient de {news} : {mine}. Vérifiez, puis corrigez ici si besoin."


@office
@require_POST
def invoice(request, number):
    """Référence de facture d'un chantier terminé, depuis sa fiche : saisie, corrigée ou effacée
    (FR-061). Refusée : la fiche, avec le message en haut ; le récapitulatif la prend aussi, et
    garde l'erreur sous son champ (``views_finance.recap``)."""
    worksite = corrected_worksite(request, number)
    form = save_invoice(request, worksite)
    if form is not None and not told_stale(request, worksite, form):
        refused(request, ValidationError(sum(form.errors.values(), [])))
    return to_detail(worksite)


def save_invoice(request, worksite) -> InvoiceForm | None:
    """Enregistre la référence envoyée et le dit ; sinon rend le formulaire, avec ses erreurs. Une
    référence déjà prise par un autre chantier est enregistrée, et dite (R38-6, D-677)."""
    form = InvoiceForm(request.POST, initial=InvoiceForm.initial_for(worksite))
    if not form.is_valid():
        return form
    reference = form.cleaned_data["invoice_reference"]
    try:
        changed = services.set_invoice(worksite, reference, actor=request.user)
    except ValidationError as error:
        form.add_error(None, error)
        return form
    if not changed:
        return None
    if not reference:
        messages.success(request, f"Référence de facture effacée : {worksite.number} à facturer.")
        return None
    text = f"Chantier {worksite.number} facturé ({reference})."
    if others := services.same_invoice(worksite, reference):
        listed = " et ".join(filter(None, [", ".join(others[:-1]), others[-1]]))
        messages.warning(request, f"{text} Cette référence est déjà celle de {listed}.")
    else:
        messages.success(request, text)
    return None


def told_stale(request, worksite, form) -> bool:
    """La référence a changé depuis que la page est ouverte : dit, rien n'est remplacé (D-671)."""
    if not is_stale(form):
        return False
    messages.error(request, _invoiced_meanwhile(worksite, request.POST))
    return True


# Étapes du bureau ---------------------------------------------------------------------------


def unused_usual_steps(worksite) -> list[str]:
    """Étapes habituelles dont aucune étape du chantier ne porte encore le nom (lot L5, D-413) :
    une étape retirée rend le sien."""
    used = Step.objects.filter(worksite=worksite, removed_at__isnull=True).values_list(
        "label", flat=True
    )
    taken = {" ".join(label.split()).casefold() for label in used}
    return [label for label in usual.labels() if label.casefold() not in taken]


def _step_page(request, form, worksite, *, step=None):
    return render(
        request,
        "worksites/step_form.html",
        {"form": form, "number": worksite.number, "name": worksite.name, "step": step},
    )


def _warn(request, steps) -> None:
    """Ce que le bureau doit savoir des étapes qu'il vient d'enregistrer (D-684) : jours tous
    fermés, absences de l'équipe, accès trop court. Rien n'est refusé, personne n'est alerté."""
    pks = [step.pk for step in steps]
    saved = Step.objects.filter(pk__in=pks).prefetch_related("team")
    for text in crew.warnings(states.ordered(saved), timezone.localdate()):
        messages.warning(request, text)


def _step_values(form) -> dict:
    """Ce qu'une étape enregistre ; l'empreinte de la page (D-671) n'en fait pas partie."""
    names = ("label", "start_date", "end_date", "team", "slot", "start_time", "end_time")
    return {name: form.cleaned_data[name] for name in names}


@office
@require_http_methods(["GET", "POST"])
def step_add(request, number):
    """Étape datée (FR-005) ; l'équipe par défaut du chantier est proposée."""
    worksite = visible_worksite(request, number)
    suggestions = unused_usual_steps(worksite)
    if request.method != "POST":
        # Seuls les membres encore actifs sur le terrain : l'envoi n'accepte qu'eux.
        team = [p for p in worksite.team.all() if p.still_here() and p.is_field_worker]
        initial = {"team": [person.pk for person in team]}
        form = NewStepForm(initial=initial, suggestions=suggestions)
        return _step_page(request, form, worksite)
    form = NewStepForm(request.POST, suggestions=suggestions)
    if not form.is_valid():
        return _step_page(request, form, worksite)
    try:
        with recorded_once(request, form):
            step = services.add_step(worksite, actor=request.user, **_step_values(form))
    except AlreadyRecordedError:
        messages.info(request, ALREADY)
        return to_detail(worksite)
    except ValidationError as error:
        refused(request, error)
        return to_detail(worksite)
    messages.success(request, f"Étape « {step.label} » ajoutée.")
    _warn(request, [step])
    return to_detail(worksite)


@office
@require_GET
def step_team(request, number):
    """L'équipe d'une étape avec ce que chacun a déjà entre les deux dates choisies (R46-2,
    D-684) : le fragment que la page d'une étape recharge quand une date change. ``etape`` : celle
    qu'on modifie, qui ne compte pas contre elle-même et garde ses membres dans la liste. N'écrit
    jamais rien."""
    worksite = visible_worksite(request, number)
    pk = parse_id(request.GET.get("etape"))
    step = active_step(worksite, pk) if pk is not None else None
    form = StepForm(request.GET, keep=list(step.team.all()) if step else (), step=step)
    context = {"form": form, "number": worksite.number, "step": step}
    return render(request, "worksites/_step_team.html", context)


# Phrases de « Décaler la suite » (R32-1, D-801) quand l'envoi n'enregistre pas encore.
NOT_YET = "Rien n'est encore enregistré : vérifiez les nouvelles dates, puis enregistrez."
SHIFT_CHANGED = (
    "Les dates ont changé depuis cet aperçu : rien n'est enregistré. Vérifiez les nouvelles "
    "dates, puis enregistrez."
)


@office
@require_http_methods(["GET", "POST"])
def steps_shift(request, number):
    """« Décaler la suite » (R32-1, D-801) : une étape prend un nouveau début, les suivantes
    suivent. L'aperçu se lit par la même adresse, sans rien écrire ; l'envoi n'enregistre que
    l'aperçu qu'il a montré, sous le verrou du chantier."""
    worksite = corrected_worksite(request, number)
    try:
        services.check_steps_open(worksite)
    except ValidationError as error:
        refused(request, error)
        return to_detail(worksite)
    steps = shift.waiting(worksite)
    if not steps:
        messages.info(request, "Toutes les étapes sont terminées : rien à décaler.")
        return to_detail(worksite)
    today = timezone.localdate()
    sent = request.method == "POST"
    data = request.POST if sent else request.GET if "debut" in request.GET else None
    known = {step.pk for _, step in steps}
    asked = parse_id(request.GET.get("etape"))
    initial = {"etape": asked if asked in known else shift.proposed(steps, today).pk}
    form = ShiftForm(data, steps=steps, initial=initial)
    context = {"form": form, "number": worksite.number, "name": worksite.name}
    if form.is_valid():
        step = form.steps[form.cleaned_data["etape"]]
        try:
            found = shift.plan(steps, step, form.cleaned_data["debut"])
        except ValidationError as error:
            form.add_error("debut", error)
        else:
            seen = form.cleaned_data["vu"]
            if sent and found.moves and seen == found.token:
                saved = shift.apply(found, actor=request.user)
                plural = "s" if len(saved) > 1 else ""
                messages.success(request, f"{len(saved)} étape{plural} décalée{plural}.")
                _warn(request, saved)
                return to_detail(worksite)
            context["plan"] = found
            context["warnings"] = crew.warnings([move.moved() for move in found.moves], today)
            if sent and found.moves:
                changed = seen and shift.same_choice(seen, found.token)
                context["notice"] = SHIFT_CHANGED if changed else NOT_YET
    return render(request, "worksites/shift_form.html", context)


@office
@require_http_methods(["GET", "POST"])
def step_edit(request, number, step_id):
    """Nom, dates, moment et équipe d'une étape ; refusé quand l'envoi remplacerait ce que
    quelqu'un d'autre vient d'y corriger (D-671)."""
    worksite = corrected_worksite(request, number)
    step = active_step(worksite, step_id)
    # Moment (spec 024) : gardé si la page a été ouverte avant sa mise en ligne ; aide des jours
    # passés dès que l'étape a commencé (FR-002, début ≤ aujourd'hui).
    options = {
        "initial": StepForm.initial_for(step),
        "keep": list(step.team.all()),
        "moment": step.moment,
        "started": step.start_date <= timezone.localdate(),
        "step": step,
    }
    if request.method != "POST":
        return _step_page(request, StepForm(**options), worksite, step=step)
    form = StepForm(request.POST, **options)
    if not form.is_valid():
        return _step_page(request, form, worksite, step=step)
    data = _step_values(form)
    try:
        changed = services.update_step(step, actor=request.user, **data)
    except ValidationError as error:
        refused(request, error)
        return to_detail(worksite)
    if changed:
        messages.success(request, f"Étape « {data['label']} » enregistrée.")
        _warn(request, [step])
    else:
        messages.info(request, "Aucune modification.")
    return to_detail(worksite)


@office
@require_POST
def step_remove(request, number, step_id):
    """Retrait doux d'une étape non terminée, sans photo ni observation (FR-005)."""
    worksite = visible_worksite(request, number)
    step = active_step(worksite, step_id)
    try:
        if services.remove_step(step, actor=request.user):
            messages.success(request, f"Étape « {step.label} » retirée.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


# Fin et réouverture : équipe de l'étape, responsable ou bureau (FR-012, FR-013) -----------


def _acting_step(request, number, step_id):
    worksite = visible_worksite(request, number)
    step = active_step(worksite, step_id)
    if not can_act_on_step(request.user, step, worksite=worksite):
        raise PermissionDenied
    return worksite, step


@everyone
@require_POST
def step_done(request, number, step_id):
    """Fin d'une étape ; sans photo et sans « Terminer quand même » : page de rappel, rien
    n'est changé (FR-012) ; une fin déjà faite : un message, sans erreur."""
    worksite, step = _acting_step(request, number, step_id)
    try:
        outcome = services.finish_step(
            step, actor=request.user, without_photo=request.POST.get("sans_photo") == "1"
        )
    except ValidationError as error:
        refused(request, error)
        return to_detail(worksite)
    if outcome.needs_photo:
        return render(
            request,
            "worksites/step_reminder.html",
            {"number": worksite.number, "name": worksite.name, "step": step},
        )
    if outcome.already:
        messages.info(request, f"L'étape « {step.label} » était déjà terminée.")
    else:
        messages.success(request, f"Étape « {step.label} » terminée.")
    return to_detail(worksite)


@everyone
@require_POST
def step_reopen(request, number, step_id):
    """Réouverture (FR-013) ; refusée sur un chantier facturé."""
    worksite, step = _acting_step(request, number, step_id)
    try:
        if services.reopen_step(step, actor=request.user):
            messages.success(request, f"Étape « {step.label} » rouverte.")
        else:
            messages.info(request, f"L'étape « {step.label} » n'était pas terminée.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


@announcer
@require_http_methods(["GET", "POST"])
def step_announce(request, number, step_id):
    """Fin annoncée d'une de ses étapes par un sous-traitant (lot F11, FR-025) ; une étape
    terminée : un message clair, rien n'est changé."""
    worksite = corrected_worksite(request, number)
    step = own_step(request, worksite, step_id)
    if step.done_at is not None:
        messages.error(request, services.ANNOUNCE_DONE)
        return to_detail(worksite)
    initial = {"fin": step.announced_end, "remarque": step.announced_note}
    if request.method == "POST":
        form = AnnounceForm(request.POST, initial=initial, step=step)
        if form.is_valid():
            data = form.cleaned_data
            try:
                changed = services.announce_end(
                    step, actor=request.user, end=data["fin"], note=data["remarque"]
                )
            except ValidationError as error:
                refused(request, error)
                return to_detail(worksite)
            if changed:
                messages.success(request, f"Fin annoncée pour l'étape « {step.label} ».")
            else:
                messages.info(request, "Cette fin était déjà annoncée.")
            return to_detail(worksite)
    else:
        form = AnnounceForm(initial=initial, step=step)
    return render(
        request,
        "worksites/announce.html",
        {
            "form": form,
            "number": worksite.number,
            "name": worksite.name,
            "step": step,
            "dates": states.step_dates(step.start_date, step.end_date),
        },
    )
