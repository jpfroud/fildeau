"""Pages des rendez-vous simples (spécification 025, contracts/routes.md).

Noter, modifier, retirer et « Rendue » : bureau et Direction (403 au terrain, D-524). La fiche :
bureau et Direction, ou une personne du rendez-vous, jamais une offre au terrain ; 403 pour tout
autre numéro, même inconnu ; « n'existe plus » (404) pour un rendez-vous retiré qu'on pouvait voir
(R10). Le sous-traitant n'a aucune de ces adresses (liste fermée de ``apps.subcontractors``).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy

from . import agenda, meetings, planning
from .forms_meetings import MeetingForm, initial_of
from .models import Meeting, MeetingKind

office = access_policy("office")
signed_in = access_policy("authenticated")


def _initial(request, today) -> dict:
    """``?jour=`` remplit le premier jour, ``?personne=`` coche la personne, ``?sorte=offre``
    choisit l'offre ; une valeur invalide est ignorée (contracts/routes.md)."""
    initial = {}
    if request.GET.get("jour"):
        initial["start_date"] = agenda.day_from(request.GET["jour"], today=today)
    person = request.GET.get("personne", "")
    if (
        person.isascii()
        and person.isdigit()
        and len(person) <= 9  # « 9 » × 5000 ne se convertit pas (D-558)
        and meetings.proposed_people().filter(pk=int(person)).exists()
    ):
        initial["people"] = [int(person)]
    if request.GET.get("sorte") == MeetingKind.OFFRE:
        initial["kind"] = MeetingKind.OFFRE
    return initial


def _saved(request, saved: meetings.Saved, text: str):
    messages.success(request, text)
    for alert in saved.alerts:
        messages.warning(request, alert)
    return redirect("planning:meeting", meeting_id=saved.meeting.pk)


@office
@require_http_methods(["GET", "POST"])
def meeting_new(request):
    """« Nouveau rendez-vous » (FR-001, FR-002)."""
    today = planning.today()
    if request.method == "POST":
        form = MeetingForm(request.POST)
        if form.is_valid():
            try:
                saved = meetings.create_meeting(
                    actor=request.user, people=form.cleaned_data["people"], **form.values()
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return _saved(request, saved, "Rendez-vous enregistré.")
    else:
        form = MeetingForm(initial=_initial(request, today))
    return render(
        request,
        "interventions/meetings/form.html",
        {"form": form, "meeting": None, "tab_day": today},
    )


def _week_url(meeting) -> str:
    """La semaine du rendez-vous au planning du bureau."""
    return f"{reverse('planning:week')}?semaine={planning.monday_of(meeting.start_date):%Y-%m-%d}"


def _gone(request):
    return render(request, "interventions/meetings/gone.html", status=404)


@signed_in
@require_GET
def meeting_detail(request, meeting_id):
    """Fiche d'un rendez-vous (FR-011) ; les gestes du bureau seulement pour lui."""
    try:
        meeting = meetings.openable(request.user, meeting_id)
    except Meeting.DoesNotExist:
        return _gone(request)
    span = meeting.span()
    context = {
        "meeting": meeting,
        "span": span,
        "can_edit": request.user.allows("office"),
        "week_url": _week_url(meeting),
    }
    return render(request, "interventions/meetings/detail.html", context)


@office
@require_http_methods(["GET", "POST"])
def meeting_edit(request, meeting_id):
    """« Modifier » (FR-014) ; une version dépassée est refusée, rien n'est écrit (FR-015)."""
    meeting = Meeting.objects.filter(pk=meeting_id, removed_at__isnull=True).first()
    if meeting is None:
        raise Http404
    if request.method == "POST":
        form = MeetingForm(request.POST, meeting=meeting)
        if form.is_valid():
            try:
                saved = meetings.update_meeting(
                    meeting.pk,
                    actor=request.user,
                    version=form.cleaned_data.get("version") or 0,
                    people=form.cleaned_data["people"],
                    **form.values(),
                )
            except Meeting.DoesNotExist:
                return _gone(request)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return _saved(request, saved, "Rendez-vous modifié.")
    else:
        form = MeetingForm(initial=initial_of(meeting), meeting=meeting)
    return render(
        request,
        "interventions/meetings/form.html",
        {"form": form, "meeting": meeting, "tab_day": planning.today()},
    )


@office
@require_http_methods(["GET", "POST"])
def meeting_remove(request, meeting_id):
    """« Retirer le rendez-vous » (FR-014) : confirmation, puis la semaine du rendez-vous."""
    meeting = Meeting.objects.filter(pk=meeting_id, removed_at__isnull=True).first()
    if meeting is None:
        raise Http404
    if request.method == "POST":
        try:
            meetings.remove_meeting(meeting.pk, actor=request.user)
        except Meeting.DoesNotExist as error:
            raise Http404 from error
        messages.success(request, "Rendez-vous retiré.")
        return redirect(_week_url(meeting))
    return render(
        request,
        "interventions/meetings/remove.html",
        {"meeting": meeting, "span": meeting.span()},
    )


@office
@require_POST
def meeting_handed(request, meeting_id):
    """« Rendue » ou « Pas encore rendue » pour une offre (FR-013)."""
    version = request.POST.get("version", "")
    handed = request.POST.get("rendue", "")
    if handed not in ("0", "1") or not (version.isascii() and version.isdigit()):
        return redirect("planning:meeting", meeting_id=meeting_id)
    try:
        meetings.set_handed(
            meeting_id, actor=request.user, handed=handed == "1", version=int(version)
        )
    except Meeting.DoesNotExist as error:
        raise Http404 from error
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Offre rendue." if handed == "1" else "Offre pas encore rendue.")
    return redirect("planning:meeting", meeting_id=meeting_id)
