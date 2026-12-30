"""Urgences : envoi, renvoi et retrait par le bureau ; fiche, réponse et prise par
l'intervenant ; délai d'alerte par la Direction (spec 004, US1 à US3 ; FR-026).

Les règles sont dans ``urgent`` ; ici, les droits de la page et les messages. Une urgence que
la personne n'a pas reçue donne 404, comme une notification d'un autre.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.seen import locked_row, reopen, sentences
from apps.interventions.access import interventions_assigned_to
from apps.interventions.forms_field import StartForm
from apps.interventions.models import Intervention, Status, duration_label
from apps.interventions.planning import name_order
from apps.interventions.services import URGENT_STATUS, NotPlannableError, StaleVersionError
from apps.interventions.views_field import route_url

from . import urgent
from .forms import AlertDelayForm, AnswerForm, DispatchForm
from .models import Mode, NotificationSettings, State, UrgentDispatch

authenticated = access_policy("authenticated")
office = access_policy("office")
direction = access_policy("direction")

STALE_DISPATCH = reopen(
    "Cette intervention a été modifiée par quelqu'un d'autre entre-temps : l'urgence n'est pas "
    "envoyée. Envoyez-la de nouveau depuis sa dernière version."
)
NO_LONGER_CURRENT = "Cette urgence n'est plus en cours."


def _errors(error: ValidationError) -> list[str]:
    return list(error.messages)


@office
@require_http_methods(["GET", "POST"])
def dispatch(request, number):
    """« Envoyer en urgence » (FR-014 à FR-017) depuis la fiche du bureau."""
    intervention = get_object_or_404(Intervention.objects.select_related("location"), number=number)
    if intervention.status not in urgent.DESIGNATED_STATUSES:
        messages.error(
            request,
            URGENT_STATUS.format(
                number=intervention.number, status=intervention.get_status_display()
            ),
        )
        return redirect("interventions:detail", number)
    now = timezone.localtime()
    form = DispatchForm(request.POST or None, intervention=intervention, now=now)
    current_dispatch = urgent.open_dispatch(intervention)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        alerts = []
        try:
            if data["mode"] == Mode.DESIGNATED:
                sent = urgent.send_designated(
                    intervention,
                    worker=data["worker"],
                    start=data["start"],
                    duration=data["duration"],
                    message=data["message"],
                    version=data["version"],
                    actor=request.user,
                )
                done = _designated_message(sent.dispatch, request.user)
                # Une phrase pour chaque alerte, comme le planning (constat R16-1).
                alerts = [conflict.message() for conflict in sent.conflicts]
                alerts += [*sent.absences, urgent.unreached_text([data["worker"]])]
            else:
                proposal = urgent.propose_to_team(
                    intervention,
                    duration=data["duration"],
                    message=data["message"],
                    version=data["version"],
                    actor=request.user,
                )
                count = proposal.recipients.count()
                # Qui ne sera pas averti, et lequel (constat R16-2).
                people = proposal.recipients.order_by("last_name", "first_name", "pk")
                alerts = [urgent.unreached_text(people)]
                done = (
                    f"Urgence {intervention.number} proposée à {count} intervenant"
                    f"{'s' if count > 1 else ''} : le premier qui répond la prend."
                )
        except StaleVersionError:
            form.add_error(None, STALE_DISPATCH)
        except NotPlannableError as error:
            # Le texte seul, jamais la liste entre crochets (recette R28-10, D-631).
            for text in _errors(error):
                form.add_error(None, text)
        except ValidationError as error:
            for text in _errors(error):
                form.add_error(None, text)
        else:
            # L'envoi d'abord, puis ce qu'il faut savoir : une alerte avant la confirmation se lit
            # comme un envoi raté (recette R15-1, D-812).
            messages.success(request, done)
            for alert in filter(None, alerts):
                messages.warning(request, alert)
            return redirect("interventions:detail", number)
    context = {
        "intervention": intervention,
        "form": form,
        "worker_rows": form.worker_rows(),
        "replaces": current_dispatch,
        "replaced": _replaced(intervention),
        "alert_delay": NotificationSettings.load().alert_delay,
        # « Toute l'équipe » : qui ne sera pas averti, avant l'envoi (constat R16-2).
        "team_unreached": urgent.unreached_text(
            urgent.available_workers(timezone.now(), exclude=request.user)
        ),
    }
    return render(request, "notifications/dispatch.html", context)


def _replaced(intervention) -> str:
    """Le rendez-vous et les personnes que l'envoi à un intervenant remplace (FR-015), dits avant
    d'envoyer ; vide quand il n'y en a pas."""
    workers = sorted(
        (a.worker for a in intervention.assignments.select_related("worker")), key=name_order
    )
    names = [worker.display_name for worker in workers]
    names = " et ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))
    if intervention.appointment:
        people = f", avec {names}" if names else ""
        return f"Son rendez-vous actuel ({intervention.appointment.label()}{people}) est remplacé."
    return f"Les personnes prévues ({names}) sont remplacées." if names else ""


def _designated_message(dispatch, actor) -> str:
    start = timezone.localtime(dispatch.starts_at)
    if dispatch.state == State.ACKNOWLEDGED:
        return (
            f"Urgence {dispatch.intervention.number} planifiée pour vous aujourd'hui à "
            f"{start:%H:%M}."
        )
    return (
        f"Urgence {dispatch.intervention.number} envoyée à {dispatch.worker.display_name}, "
        f"aujourd'hui à {start:%H:%M}. Le bureau est alerté s'il ne répond pas dans les "
        f"{dispatch.alert_delay} minutes."
    )


def _dispatch_or_404(pk) -> UrgentDispatch:
    return get_object_or_404(UrgentDispatch.objects.select_related("intervention"), pk=pk)


@office
@require_POST
def resend(request, pk):
    found = _dispatch_or_404(pk)
    try:
        urgent.resend(found.pk, actor=request.user)
    except ValidationError as error:
        messages.error(request, sentences(_errors(error)))
    else:
        messages.success(request, f"Urgence {found.intervention.number} renvoyée.")
    return redirect("interventions:detail", found.intervention.number)


@office
@require_POST
def withdraw(request, pk):
    found = _dispatch_or_404(pk)
    try:
        urgent.withdraw(found.pk, actor=request.user)
    except ValidationError as error:
        messages.error(request, sentences(_errors(error)))
    else:
        messages.success(
            request,
            f"La proposition de l'urgence {found.intervention.number} est retirée : "
            "plus personne ne peut la prendre.",
        )
    return redirect("interventions:detail", found.intervention.number)


def _received(request, pk) -> UrgentDispatch:
    """Seulement pour qui a reçu cette urgence (FR-026) ; 404 pour les autres."""
    found = (
        UrgentDispatch.objects.filter(pk=pk, recipients=request.user)
        .select_related(
            "intervention__location__building__concierge",
            "intervention__onsite_contact",
            "worker",
            "sent_by",
        )
        .prefetch_related("intervention__more_contacts__person")
        .first()
    )
    if found is None:
        raise Http404
    return found


def _slot(found: UrgentDispatch) -> tuple[str, str]:
    """Créneau de la pastille, comme la fiche (s1-08, D-203) : « 14:00–16:00 », le jour devant
    s'il n'est pas aujourd'hui ; et la phrase lue par les lecteurs d'écran. C'est le créneau
    planifié, calculé comme à l'envoi (fin au plus tard à 23:55, D-217). Vide tant qu'une
    proposition n'est pas prise (elle commence quand quelqu'un la prend)."""
    if found.starts_at is None:
        return "", ""
    start = timezone.localtime(found.starts_at)
    planned = urgent.urgent_appointment(start.date(), start.time(), found.duration_minutes)
    begin, end = planned.start_time, planned.end_time
    hours = f"{begin:%H:%M}–{end:%H:%M}"
    spoken = f"de {begin:%H:%M} à {end:%H:%M}"
    if start.date() == timezone.localdate():
        return hours, f"aujourd'hui, {spoken}"
    return f"{start:%d.%m} · {hours}", f"le {start:%d.%m.%Y}, {spoken}"


@authenticated
@require_http_methods(["GET"])
def card(request, pk):
    """Fiche réduite de l'urgence (FR-026), bâtie comme la fiche du technicien (s1-08, D-203) :
    numéro, objet, adresse, description, début, durée, message ; ni prix, ni facturation, ni
    pièces jointes, ni journal. Le contact sur place seulement pour qui voit déjà la fiche
    (l'urgence lui est envoyée ou il l'a prise), jamais pour une proposition encore ouverte.
    Aussi pour un compte du bureau qui intervient sur le terrain : il reçoit les propositions et
    les prend ici comme les autres.

    Le détail ne se lit que pour une proposition encore ouverte, ou pour l'urgence encore
    ouverte de la personne qui l'a reçue ou prise, tant que l'intervention est à elle au
    planning (TM-023). Ensuite, remplacée, fermée ou retirée à cette personne, la fiche dit
    seulement qu'elle est prise ou qu'elle n'est plus en cours."""
    found = _received(request, pk)
    mine = found.worker_id == request.user.pk
    offered = found.mode == Mode.TEAM and found.state == State.PROPOSED
    current = (
        mine
        and found.is_open
        and interventions_assigned_to(request.user).filter(pk=found.intervention_id).exists()
    )
    closed_text = ""
    if not (offered or current):
        if found.mode == Mode.TEAM and found.state == State.TAKEN and not mine:
            closed_text = urgent.taken_by(found.worker)
        elif found.mode == Mode.TEAM and not mine:
            closed_text = urgent.NO_LONGER_OFFERED
        else:
            closed_text = NO_LONGER_CURRENT
    slot_label, slot_spoken = _slot(found)
    context = {
        "dispatch": found,
        "intervention": found.intervention,
        "closed_text": closed_text,
        "mine": mine,
        "duration": duration_label(found.duration_minutes),
        "slot_label": slot_label,
        "slot_spoken": slot_spoken,
        "route": route_url(found.intervention),
        "show_contact": current and bool(found.intervention.contacts),
        # Le concierge de l'immeuble, seulement sans contact sur place (spéc. 023, FR-026).
        "show_concierge": (
            current
            and not found.intervention.contacts
            and found.intervention.location.building.concierge_id is not None
        ),
        "answer_form": AnswerForm(),
        # La suite en grand une fois l'urgence prise, comme sur la fiche (constat R16-5).
        "start_form": (
            StartForm()
            if current
            and found.state in (State.ACKNOWLEDGED, State.TAKEN)
            and found.intervention.status == Status.PLANIFIEE
            else None
        ),
    }
    return render(request, "notifications/card.html", context)


@authenticated
@require_POST
def answer(request, pk):
    found = _received(request, pk)
    form = AnswerForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choisissez votre réponse.")
        return redirect("notifications:card", found.pk)
    try:
        result = urgent.answer(
            found.pk,
            actor=request.user,
            accept=form.cleaned_data["answer"] == "ok",
            reason=form.cleaned_data["reason"],
        )
    except PermissionDenied:
        raise Http404 from None
    (messages.success if result.done else messages.info)(request, result.message)
    return redirect("notifications:card", found.pk)


@authenticated
@require_POST
def take(request, pk):
    """« Je la prends » (FR-018) : une seule prise, contrôlée par le serveur."""
    found = _received(request, pk)
    try:
        result = urgent.take(found.pk, actor=request.user)
    except PermissionDenied:
        raise Http404 from None
    except StaleVersionError, NotPlannableError, ValidationError:
        messages.info(request, urgent.NO_LONGER_OFFERED)
        return redirect("notifications:card", found.pk)
    if result.done:
        messages.success(request, result.message)
        return redirect("field:detail", found.intervention.number)
    messages.info(request, result.message)
    return redirect("notifications:card", found.pk)


@direction
@require_http_methods(["GET", "POST"])
def alert_settings(request):
    """Délai d'alerte au bureau (FR-021, D-219), de 5 à 60 minutes."""
    saved = locked_row(request, NotificationSettings)
    form = AlertDelayForm(request.POST or None, initial={"alert_delay": saved.alert_delay})
    if request.method == "POST" and form.is_valid():
        if urgent.set_alert_delay(form.cleaned_data["alert_delay"], actor=request.user):
            messages.success(request, "Délai d'alerte enregistré.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("notifications:settings")
    context = {"form": form, "tab": "notifications"}
    return render(request, "notifications/settings.html", context)
