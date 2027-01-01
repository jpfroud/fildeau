"""Accueil, « Planifier », « À planifier » et planning du mois, de la semaine et du jour.

Les écrans du planning et des absences sont réservés au Bureau et à la Direction (FR-005 de la
V1, FR-021 de 002) ; chaque lecture des demandes passe par ``interventions_visible_to``.
L'accueil s'adapte au compte : le bureau voit son résumé et la semaine, l'intervenant son
planning (D-031, D-035). Fonctionnalité 002 : mois, jour et absences (D-072).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import back, sections
from apps.core.confirm import confirmed
from apps.core.policies import access_policy

from . import (
    absences,
    activities,
    agenda,
    extensions,
    fieldwork,
    library,
    meetings,
    planning,
    planning_person,
    services,
    sites,
    timekeeping,
)
from .access import interventions_visible_to
from .forms_field import StartForm
from .forms_planning import AbsenceForm, AppointmentFields, PlanForm, field_workers
from .models import Absence, Status
from .views import visible_intervention

office = access_policy("office")


@access_policy("authenticated")
@require_GET
@back.remembered("Retour à l'accueil")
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
    # En haut, les encadrés des apps du dessus (« À faire pour démarrer », V16, D-532 ; l'appareil
    # qui ne reçoit pas les alertes, D-644) : chacun dit pour quel compte il vaut.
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
    if lead is not None:
        _lead_action(user, lead.intervention, context)
    # « Ajouter des photos » (D-119, FR-040) : dans la carte de chaque intervention en cours
    # où il intervient, comme « Démarrer » dans la sienne (T-E1, D-359) ; rien au-dessus.
    shown = (*lists.today, *lists.late, *lists.upcoming)
    context["photo_numbers"] = {
        entry.intervention.number for entry in shown if entry.intervention.status == Status.EN_COURS
    }


def _lead_action(user, job, context) -> None:
    """Le bouton de la carte en tête du jour (D-359) : « Démarrer » une intervention planifiée ;
    un travail déjà en cours (recette R14-2, D-757) : « En cours depuis 07:40 » et « Terminer »
    si le temps tourne, sinon le bouton vert « Reprendre le travail », comme sur la fiche."""
    if job.status == Status.PLANIFIEE:
        context["start_number"] = job.number
        context["start_form"] = StartForm()
    elif job.status == Status.EN_COURS:
        timer = fieldwork.running_timer(job, user)
        if timer is None:
            context["resume_number"] = job.number
            context["start_form"] = StartForm()
        else:
            context["running_number"] = job.number
            context["running_since"] = _since(timer, user)


def _since(timer, user) -> str:
    """« 07:40 » ; « le 21.12 à 07:40 » s'il date d'un autre jour ; le nom du collègue qui l'a
    démarré, entre parenthèses."""
    when = timezone.localtime(timer.started_at)
    text = f"{when:%H:%M}" if when.date() == timezone.localdate() else f"le {when:%d.%m à %H:%M}"
    if timer.worker.pk != user.pk:
        text += f" ({timer.worker.display_name})"
    return text


def _person(request):
    """La personne de ``?personne=`` (rang 15, D-483), sinon ``None`` : toute l'équipe."""
    return planning_person.person_from(request.GET.get(planning_person.PARAM))


def _only(person) -> tuple:
    return () if person is None else (person,)


def _person_context(person, team_url: str) -> dict:
    """Ce que les gabarits du planning montrent et gardent d'une seule personne : son nom, le
    morceau d'adresse qui la suit d'une vue à l'autre et le retour à toute l'équipe."""
    return {"person": person, "person_keep": planning_person.keep(person), "team_url": team_url}


@office
@require_GET
@back.remembered("Retour au planning")
def week(request):
    monday = planning.week_from(request.GET.get("semaine"))
    today = planning.today()
    person = _person(request)
    shown = planning.office_week(monday, lane_px=planning.WEEK_LANE_PX, extra=_only(person))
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
@back.remembered("Retour au planning")
def month(request):
    """Le mois (US1) : qui travaille chaque jour ; toucher un jour ouvre ce jour."""
    person = _person(request)
    current = agenda.month(agenda.month_from(request.GET.get("mois")), extra=_only(person))
    shown = (current.weeks[0][0].day, current.weeks[-1][-1].day)
    if person is not None:
        planning_person.only_month(current, person)
    context = {
        "month": current,
        "empty": planning_person.is_empty(current) if person else not current.legend,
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
@back.remembered("Retour au planning")
def day(request):
    """Le jour (US2, US4) : les rendez-vous dans l'ordre, puis l'état de chaque intervenant."""
    person = _person(request)
    view = agenda.day(agenda.day_from(request.GET.get("jour")), extra=_only(person))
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
@require_GET
@back.remembered("Retour au planning")
def person_list(request):
    """« Liste » (recette R29-2, D-832) : tout ce qui attend une personne, jour après jour ; sans
    personne choisie, la semaine de l'équipe."""
    person = _person(request)
    if person is None:
        return redirect("planning:week")
    today = planning.today()
    context = {
        "days": planning_person.coming(person, today=today),
        "today": today,
        "tab": "list",
        "tab_day": today,
        **_person_context(person, reverse("planning:week")),
    }
    return render(request, "interventions/planning/person_list.html", context)


@office
@require_http_methods(["GET", "POST"])
def absence_list(request):
    """Absences (US3) : la liste et la saisie ; ``?jour=`` préremplit le premier jour,
    ``?intervenant=`` la personne. Venu de la fiche d'un employé, on y revient (E-G7, D-429)."""
    today = planning.today()
    worker = _asked_worker(request.GET.get("intervenant", ""))
    # Venu du planning d'une personne : ses absences, puis retour à son planning (R29-3, D-832).
    person = _person(request)
    if request.method == "POST":
        form = AbsenceForm(request.POST)
        if form.is_valid():
            try:
                # La personne est prévenue (constat R28-11, D-642).
                added = absences.add_absence(actor=request.user, tell=True, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "Absence enregistrée.")
                if added.alerts:
                    messages.warning(request, absences.to_move(added.absence, len(added.alerts)))
                return _to_absences(added.absence.worker_id if worker else None, person)
    else:
        known = person if person and person.is_field_worker and person.still_here() else None
        initial = {"worker": worker or known}
        if request.GET.get("jour"):
            initial["start_date"] = agenda.day_from(request.GET["jour"], today=today)
        form = AbsenceForm(initial=initial)
    listed = absences.shown(today)
    if person is not None:
        listed = [absence for absence in listed if absence.worker_id == person.pk]
    context = {
        "form": form,
        "absences": listed,
        "can_add": person is None or person.is_field_worker,
        "worker": worker,
        # R-33 et R-118 : la saisie s'ouvre par « Ajouter une absence » (?ajouter), après une
        # erreur, depuis un jour du planning (?jour=), depuis la fiche d'un employé
        # (?intervenant=, L6 et L4b ensemble) ou sans absence listée.
        # Personne sur le terrain (constat R28-19) : pas de formulaire, un lien vers « Employés ».
        "nobody": not form.fields["worker"].queryset.exists(),
        "add_open": (
            bool(form.errors)
            or "start_date" in form.initial
            or worker is not None
            or (not listed and person is None)
            or "ajouter" in request.GET
        ),
        "direction": request.user.allows("direction"),
        "tab": "absences",
        "tab_day": today,
        **_person_context(person, reverse("planning:absences")),
    }
    return render(request, "interventions/planning/absences.html", context)


def _asked_worker(value: str):
    """L'intervenant demandé par l'adresse (un numéro de compte), ou None."""
    if not (value.isascii() and value.isdigit() and len(value) < 19):
        return None
    return field_workers().filter(pk=value).first()


def _to_absences(worker_id: int | None = None, person=None):
    """Après une saisie ou un retrait : les absences de la personne si l'on vient de sa fiche,
    sinon la page « Absences » du planning."""
    if worker_id is None:
        kept = f"?{planning_person.keep(person)}" if person else ""
        return redirect(f"{reverse('planning:absences')}{kept}")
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
    person = planning_person.person_from(request.POST.get(planning_person.PARAM))
    try:
        removed = absences.remove_absence(absence_id, actor=request.user, tell=True)
    except Absence.DoesNotExist:
        raise Http404 from None
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
        return _to_absences(worker_id, person)
    if removed:
        messages.success(request, "Absence retirée.")
    else:
        messages.info(request, "Cette absence était déjà retirée.")
    return _to_absences(worker_id, person)


@office
@require_GET
def to_plan(request):
    """« À planifier » est l'onglet de « Bons régie / Demandes » (décision 27, D-144) :
    l'ancienne adresse y renvoie, avec sa recherche et sa page."""
    return redirect(reverse("interventions:list", query=request.GET))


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
    même désactivés (revue technique R4), et l'échéance d'un entretien dit si ce jour est après
    (R08-9). N'écrit jamais rien."""
    intervention, assigned = None, ()
    if number := request.GET.get("intervention"):
        intervention = visible_intervention(request, number)
        assigned = list(intervention.assignments.values_list("worker", flat=True))
    form = AppointmentFields(request.GET, assigned=assigned)
    form.moved = intervention
    context = {"form": form, "intervention": intervention, "day_changed": True}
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
                timer_agreed=request.POST.get("drop_timer", ""),
            )
        except services.NotPlannableError as error:
            messages.error(request, error.message)
            return redirect("interventions:detail", number=number)
        except services.RunningTimerError as error:
            confirmed(
                form, "drop_timer", why=error.message, label=error.label, subject=error.subject
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            _report(request, intervention, result)
            return redirect("interventions:detail", number=number)
    return render(
        request, "interventions/planning/plan.html", {"form": form, "intervention": intervention}
    )
