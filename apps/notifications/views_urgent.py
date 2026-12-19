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
from apps.interventions.access import interventions_assigned_to
from apps.interventions.models import Intervention, duration_label
from apps.interventions.services import URGENT_STATUS, NotPlannableError, StaleVersionError

from . import urgent
from .forms import AlertDelayForm, AnswerForm, DispatchForm
from .models import Mode, NotificationSettings, State, UrgentDispatch

authenticated = access_policy("authenticated")
office = access_policy("office")
direction = access_policy("direction")

STALE_DISPATCH = (
    "Cette demande a été modifiée par quelqu'un d'autre entre-temps : l'urgence n'est pas "
    "envoyée. Rechargez la page pour voir la dernière version, puis envoyez-la de nouveau."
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
                for alert in [*sent.conflicts, *sent.absences]:
                    messages.warning(request, str(alert))
            else:
                proposal = urgent.propose_to_team(
                    intervention,
                    duration=data["duration"],
                    message=data["message"],
                    version=data["version"],
                    actor=request.user,
                )
                count = proposal.recipients.count()
                done = (
                    f"Urgence {intervention.number} proposée à {count} intervenant"
                    f"{'s' if count > 1 else ''} : le premier qui répond la prend."
                )
        except StaleVersionError:
            form.add_error(None, STALE_DISPATCH)
        except NotPlannableError as error:
            form.add_error(None, str(error))
        except ValidationError as error:
            for text in _errors(error):
                form.add_error(None, text)
        else:
            messages.success(request, done)
            return redirect("interventions:detail", number)
    context = {
        "intervention": intervention,
        "form": form,
        "replaces": current_dispatch,
    }
    return render(request, "notifications/dispatch.html", context)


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
        messages.error(request, " ".join(_errors(error)))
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
        messages.error(request, " ".join(_errors(error)))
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
        .select_related("intervention__location__building", "worker", "sent_by")
        .first()
    )
    if found is None:
        raise Http404
    return found


@authenticated
@require_http_methods(["GET"])
def card(request, pk):
    """Fiche réduite de l'urgence (FR-026) : numéro, objet, adresse, description, début, durée,
    message ; ni prix, ni facturation, ni contacts, ni pièces jointes, ni journal. Aussi pour
    un compte du bureau qui intervient sur le terrain : il reçoit les propositions et les prend
    ici comme les autres.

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
    context = {
        "dispatch": found,
        "intervention": found.intervention,
        "closed_text": closed_text,
        "mine": mine,
        "duration": duration_label(found.duration_minutes),
        "answer_form": AnswerForm(),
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
    current_settings = NotificationSettings.load()
    form = AlertDelayForm(
        request.POST or None, initial={"alert_delay": current_settings.alert_delay}
    )
    if request.method == "POST" and form.is_valid():
        urgent.set_alert_delay(form.cleaned_data["alert_delay"], actor=request.user)
        messages.success(request, "Délai d'alerte enregistré.")
        return redirect("notifications:settings")
    context = {"form": form, "tab": "notifications"}
    return render(request, "notifications/settings.html", context)
