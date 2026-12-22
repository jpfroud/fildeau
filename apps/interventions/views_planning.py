"""Accueil, « Planifier », « À planifier » et planning du mois, de la semaine et du jour.

Les écrans du planning et des absences sont réservés au Bureau et à la Direction (FR-005 de la
V1, FR-021 de 002) ; chaque lecture des demandes passe par ``interventions_visible_to``.
L'accueil s'adapte au compte : le bureau voit son résumé et la semaine, l'intervenant son
planning (D-031, D-035). Fonctionnalité 002 : mois, jour et absences (D-072).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import sections
from apps.core.policies import access_policy

from . import (
    absences,
    activities,
    agenda,
    extensions,
    library,
    meetings,
    planning,
    planning_person,
    services,
    sites,
    timekeeping,
    tracking,
)
from .access import interventions_visible_to
from .forms_field import StartForm
from .forms_planning import AbsenceForm, AppointmentFields, PlanForm, field_workers
from .models import Absence, Assignment, Status
from .views import PAGE_SIZE, URGENT_FIRST, visible_intervention

office = access_policy("office")


def with_workers(queryset):
    """Intervenants affectés, dans l'ordre alphabétique, lus en une requête."""
    workers = Assignment.objects.select_related("worker").order_by(
        "worker__last_name", "worker__first_name", "worker__username"
    )
    return queryset.prefetch_related(Prefetch("assignments", queryset=workers))


@access_policy("authenticated")
@require_GET
def home(request):
    user = request.user
    today = planning.today()
    monday = planning.monday_of(today)
    context = {"today": today}
    if user.is_office:
        # Tableau de bord (M4, D-131) : chiffres réels, planning des équipes, urgentes, du jour.
        visible = interventions_visible_to(user)
        context["summary"] = planning.summary(interventions=visible)
        # Chantiers (lot F5, D-220) : compteurs et blocs du fournisseur inscrit.
        context["sites"] = sites.provider().office(today)
        context["to_invoice"] = context["summary"]["a_facturer"] + context["sites"].to_invoice
        # Rubrique « Documents » (lot F8, s1-13) : troisième tuile et bloc « Documents récents ».
        context["library"] = library.provider().office(user, today)
        # Avec l'état du jour de chaque employé (D-181) : le point vert de s1-13 (lot L8).
        context["week"] = planning.with_presences(planning.office_week(monday))
        context["urgent"] = planning.urgent_open(visible, today=today)
        context["today_lines"] = planning.today_interventions(visible, today=today)
        # Au téléphone, l'accueil du bureau (D-119, FR-041) : ses dernières activités.
        context["activities"] = activities.latest(visible)
        if not user.allows("field"):
            # « Mes rendez-vous » (spécification 025, R12) : son accueil du terrain les montre
            # déjà à qui intervient aussi.
            context["my_meetings"] = [
                planning.MeetingCard(meeting) for meeting in meetings.upcoming_for(user, today)
            ]
        # En haut, les encadrés des apps du dessus (« À faire pour démarrer », V16, D-532).
        context["home_boxes"] = extensions.home_boxes(request)
    if user.allows("field"):
        _field_home(request, user, today, context)
        # Urgences qui attendent sa réponse, propositions comprises (spec 004, FR-026).
        context["top_boxes"] = extensions.detail_boxes(request, None, for_field=True)
    if user.is_office or user.allows("field"):
        # « Accès rapide » (FR-040) : les seules rubriques que ce compte peut ouvrir (FR-042).
        context["quick_links"] = sections.quick_links(user)
    # État des urgences ouvertes sur les barres et les cartes (spec 004, FR-023) : une lecture.
    context["urgent_states"] = extensions.urgent_states(
        planning.shown_interventions(week=context.get("week"), lists=context.get("field_lists"))
    )
    return render(request, "interventions/home.html", context)


def _field_home(request, user, today, context) -> None:
    """Accueil de qui intervient (s1-07, D-146), même du bureau : jamais de prix (FR-004)."""
    # Son planning, comme sur /mes-interventions/ (D-035), et ses chiffres du jour.
    lists = planning.worker_lists(user, today=today)
    context["field_lists"] = lists
    if not user.is_office:
        # « Heures du jour » (lot F6, FR-007) : les heures comptées jusqu'à l'instant et le lien
        # vers « Mes heures », par le fournisseur inscrit ; sans lui, les minutes saisies du
        # jour, sans lien. Le tableau de bord du bureau n'a pas cette tuile.
        found = timekeeping.home(user, timezone.now())
        context["hours_today"] = found.label
        context["hours_url"] = found.url
    # « Aujourd'hui » ou « À venir », comme la maquette (s1-07, D-146) ; en tête du jour, le
    # bouton vert sur la prochaine à démarrer, sauf si une autre est déjà en cours (D-359).
    context["view"] = "a-venir" if request.GET.get("vue") == "a-venir" else "aujourdhui"
    lead = lists.lead
    if lead is not None and lead.intervention.status == Status.PLANIFIEE:
        context["start_number"] = lead.intervention.number
        context["start_form"] = StartForm()
    # « Ajouter des photos » (D-119, FR-040) : dans la carte de chaque intervention en cours
    # où il intervient, comme « Démarrer » dans la sienne (T-E1, D-359) ; rien au-dessus.
    shown = (*lists.today, *lists.late, *lists.upcoming)
    context["photo_numbers"] = {
        entry.intervention.number for entry in shown if entry.intervention.status == Status.EN_COURS
    }


def _person(request):
    """La personne de ``?personne=`` (rang 15, D-483), sinon ``None`` : toute l'équipe."""
    return planning_person.person_from(request.GET.get(planning_person.PARAM))


def _person_context(person, team_url: str) -> dict:
    """Ce que les gabarits du planning montrent et gardent d'une seule personne : son nom, le
    morceau d'adresse qui la suit d'une vue à l'autre et le retour à toute l'équipe."""
    return {"person": person, "person_keep": planning_person.keep(person), "team_url": team_url}


@office
@require_GET
def week(request):
    monday = planning.week_from(request.GET.get("semaine"))
    today = planning.today()
    shown = planning.office_week(monday, lane_px=planning.WEEK_LANE_PX)
    person = _person(request)
    if person is not None:
        planning_person.only_week(shown, person)
    context = {
        "week": shown,
        "tab": "week",
        "tab_day": today if planning.monday_of(today) == monday else monday,
        "urgent_states": extensions.urgent_states(planning.shown_interventions(week=shown)),
        **_person_context(person, f"{reverse('planning:week')}?semaine={monday:%Y-%m-%d}"),
    }
    return render(request, "interventions/planning/week.html", context)


@office
@require_GET
def month(request):
    """Le mois (US1) : qui travaille chaque jour ; toucher un jour ouvre ce jour."""
    current = agenda.month(agenda.month_from(request.GET.get("mois")))
    shown = (current.weeks[0][0].day, current.weeks[-1][-1].day)
    person = _person(request)
    if person is not None:
        planning_person.only_month(current, person)
    context = {
        "month": current,
        "tab": "month",
        "tab_day": current.tab_day,
        # Spec 004, FR-023 : l'état des urgences ouvertes sur le jour de leur rendez-vous ;
        # celles de la personne seulement quand le planning est le sien (rang 15).
        "urgent_days": planning.urgent_days(*shown, worker=person),
        **_person_context(person, f"{reverse('planning:month')}?mois={current.first:%Y-%m}"),
    }
    return render(request, "interventions/planning/month.html", context)


@office
@require_GET
def day(request):
    """Le jour (US2, US4) : les rendez-vous dans l'ordre, puis l'état de chaque intervenant."""
    view = agenda.day(agenda.day_from(request.GET.get("jour")))
    person = _person(request)
    if person is not None:
        planning_person.only_day(view, person)
    shown = planning.shown_interventions(
        visits=[visit.intervention for visit in view.visits if visit.intervention is not None]
    )
    context = {
        "view": view,
        "tab": "day",
        "tab_day": view.tab_day,
        "urgent_states": extensions.urgent_states(shown),
        **_person_context(person, f"{reverse('planning:day')}?jour={view.day:%Y-%m-%d}"),
    }
    return render(request, "interventions/planning/day.html", context)


@office
@require_http_methods(["GET", "POST"])
def absence_list(request):
    """Absences (US3) : la liste et la saisie ; ``?jour=`` préremplit le premier jour,
    ``?intervenant=`` la personne. Venu de la fiche d'un employé, on y revient (E-G7, D-429)."""
    today = planning.today()
    worker = _asked_worker(request.GET.get("intervenant", ""))
    if request.method == "POST":
        form = AbsenceForm(request.POST)
        if form.is_valid():
            try:
                added = absences.add_absence(actor=request.user, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "Absence enregistrée.")
                for alert in added.alerts:
                    messages.warning(request, alert)
                return _to_absences(added.absence.worker_id if worker else None)
    else:
        initial = {"worker": worker}
        if request.GET.get("jour"):
            initial["start_date"] = agenda.day_from(request.GET["jour"], today=today)
        form = AbsenceForm(initial=initial)
    listed = absences.with_reasons(absences.recent(today))
    context = {
        "form": form,
        "absences": listed,
        "worker": worker,
        # R-33 et R-118 : la saisie s'ouvre par « Ajouter une absence » (?ajouter), après une
        # erreur, depuis un jour du planning (?jour=), depuis la fiche d'un employé
        # (?intervenant=, L6 et L4b ensemble) ou sans absence listée.
        "add_open": (
            bool(form.errors)
            or "start_date" in form.initial
            or worker is not None
            or not listed
            or "ajouter" in request.GET
        ),
        "direction": request.user.allows("direction"),
        "tab": "absences",
        "tab_day": today,
    }
    return render(request, "interventions/planning/absences.html", context)


def _asked_worker(value: str):
    """L'intervenant demandé par l'adresse (un numéro de compte), ou None."""
    if not (value.isascii() and value.isdigit() and len(value) < 19):
        return None
    return field_workers().filter(pk=value).first()


def _to_absences(worker_id: int | None = None):
    """Après une saisie ou un retrait : les absences de la personne si l'on vient de sa fiche,
    sinon la page « Absences » du planning."""
    if worker_id is None:
        return redirect("planning:absences")
    return redirect("staff:employee_absences", worker_id)


@office
@require_POST
def absence_remove(request, absence_id):
    """Retire une absence (FR-014) : elle reste en base, marquée retirée et journalisée.
    L'absence d'un congé accepté se retire par le congé (garde du lot F4) : message."""
    worker_id = None
    if "back" in request.POST:  # « Retirer » depuis les absences de la personne
        found = Absence.objects.filter(pk=absence_id)
        worker_id = found.values_list("worker_id", flat=True).first()
    try:
        removed = absences.remove_absence(absence_id, actor=request.user)
    except Absence.DoesNotExist:
        raise Http404 from None
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
        return _to_absences(worker_id)
    if removed:
        messages.success(request, "Absence retirée.")
    else:
        messages.info(request, "Cette absence était déjà retirée.")
    return _to_absences(worker_id)


@office
@require_GET
def to_plan(request):
    """Demandes « À planifier » : urgentes d'abord, puis les plus anciennes (US3-1)."""
    interventions = with_workers(
        interventions_visible_to(request.user)
        .filter(status=Status.A_PLANIFIER)
        .select_related("requester", "location__building")
        .order_by(URGENT_FIRST, "created_at", "pk")
    )
    interventions, text = tracking.searched(interventions, request.GET)
    page = Paginator(interventions, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {"page": page, **tracking.search_context(text)}
    return render(request, "interventions/planning/to_plan.html", context)


def _report(request, intervention, result) -> None:
    """Message après l'enregistrement, puis une alerte par chevauchement et par absence."""
    if not result.changed:
        messages.info(request, "Aucune modification.")
        return
    intervention.refresh_from_db()
    if intervention.status == Status.PLANIFIEE:
        messages.success(request, f"Intervention {intervention.number} planifiée.")
    elif intervention.status == Status.EN_COURS:
        messages.success(
            request, f"Intervention {intervention.number} enregistrée : elle reste « En cours »."
        )
    else:
        missing = []
        if not intervention.appointment:
            missing.append("la date")
        if not intervention.assignments.exists():
            missing.append("un intervenant")
        messages.info(
            request,
            f"Intervention {intervention.number} enregistrée : elle reste à planifier, "
            f"il manque {' et '.join(missing)}.",
        )
    for conflict in result.conflicts:
        messages.warning(request, conflict.message())
    for alert in result.absences:
        messages.warning(request, alert)


@office
@require_GET
def workers_day(request):
    """Intervenants avec la journée de chacun pour le premier jour choisi (spéc. 023, US2) :
    le fragment que « Nouvelle intervention » et « Planifier » rechargent quand ce jour change.
    Depuis « Planifier » (``intervention``), ses intervenants déjà affectés restent dans la liste,
    même désactivés (revue technique R4). N'écrit jamais rien."""
    intervention, assigned = None, ()
    if number := request.GET.get("intervention"):
        intervention = visible_intervention(request, number)
        assigned = list(intervention.assignments.values_list("worker", flat=True))
    form = AppointmentFields(request.GET, assigned=assigned)
    context = {"form": form, "intervention": intervention}
    return render(request, "interventions/planning/_workers.html", context)


@office
@require_http_methods(["GET", "POST"])
def plan(request, number):
    """Rendez-vous et intervenants (US3-2 à US3-5, US3-7) ; jamais d'écrasement (FR-047)."""
    intervention = visible_intervention(request, number)
    if intervention.status not in services.PLANNABLE:
        messages.error(request, services.not_plannable_message(intervention))
        return redirect("interventions:detail", number=number)
    form = PlanForm(request.POST or None, intervention=intervention)
    if request.method == "POST" and form.is_valid():
        try:
            result = services.plan_intervention(
                intervention,
                appointment=form.cleaned_data["appointment"],
                workers=form.chosen_workers(),
                version=form.cleaned_data["version"],
                actor=request.user,
            )
        except services.NotPlannableError as error:
            messages.error(request, error.message)
            return redirect("interventions:detail", number=number)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            _report(request, intervention, result)
            return redirect("interventions:detail", number=number)
    return render(
        request, "interventions/planning/plan.html", {"form": form, "intervention": intervention}
    )
