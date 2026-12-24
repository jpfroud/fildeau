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
from django.utils.html import format_html
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import back
from apps.core.policies import access_policy
from apps.core.seen import sentences
from apps.core.submissions import AlreadyRecordedError, already, recorded_once
from apps.directory.pickers import parse_id

from . import agenda, meetings, planning
from .appointments import AppointmentSlot
from .forms_meetings import MeetingForm, initial_of
from .models import Meeting, MeetingKind
from .planning_person import VIEWS

office = access_policy("office")
signed_in = access_policy("authenticated")
TO_PLANNING = "Retour au planning"


def _initial(request, today) -> dict:
    """``?jour=`` remplit le premier jour, ``?personne=`` coche la personne, ``?sorte=offre``
    choisit l'offre ; une valeur invalide est ignorée (contracts/routes.md)."""
    initial = {}
    if request.GET.get("jour"):
        initial["start_date"] = agenda.day_from(request.GET["jour"], today=today)
    person = parse_id(request.GET.get("personne"))  # « 9 » × 5000 ne se convertit pas (D-558)
    if person is not None and meetings.proposed_people().filter(pk=person).exists():
        initial["people"] = [person]
    # Case vide du planning (relecture de f4 n° 12) : le moment de la case choisie.
    if request.GET.get("moment") in (AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI):
        initial["slot"] = request.GET["moment"]
    if request.GET.get("sorte") == MeetingKind.OFFRE:
        initial["kind"] = MeetingKind.OFFRE
    return initial


def _saved(request, saved: meetings.Saved, text: str, target: str):
    """Le message, les alertes, puis la page : la fiche après « Modifier » ; le planning d'où l'on
    vient après « Nouveau rendez-vous », avec un lien vers la fiche (recette R25-4, D-830)."""
    sheet = reverse("planning:meeting", args=[saved.meeting.pk])
    if target != sheet:
        text = format_html('{} <a href="{}">Voir la fiche</a>', text, sheet)
    messages.success(request, text)
    for alert in saved.alerts:
        messages.warning(request, alert)
    return redirect(target)


def _already_removed(request, meeting_id):
    """Un collègue vient de le retirer (recette R26-8) : c'est dit, au planning de sa semaine ; un
    numéro inconnu reste une page introuvable."""
    meeting = Meeting.objects.filter(pk=meeting_id, removed_at__isnull=False).first()
    if meeting is None:
        raise Http404
    messages.info(request, "Ce rendez-vous a déjà été retiré.")
    return redirect(_week_url(meeting))


@office
@require_http_methods(["GET", "POST"])
def meeting_new(request):
    """« Nouveau rendez-vous » (FR-001, FR-002)."""
    today = planning.today()
    if request.method == "POST":
        form = MeetingForm(request.POST)
        if form.is_valid():
            try:
                with recorded_once(request, form):
                    saved = meetings.create_meeting(
                        actor=request.user, people=form.cleaned_data["people"], **form.values()
                    )
            except AlreadyRecordedError:
                # Renvoyé après une réponse perdue ou parti deux fois : rien de plus (D-562).
                messages.info(request, already("vérifiez le rendez-vous au planning"))
                return redirect(_week_url_of(form.cleaned_data["start_date"]))
            except ValidationError as error:
                form.add_error(None, error)
            else:
                target = back.came_from(request, *VIEWS) or _week_url(saved.meeting)
                return _saved(request, saved, "Rendez-vous enregistré.", target)
    else:
        form = MeetingForm(initial=_initial(request, today))
    # « Annuler » et « ‹ » ramènent au planning d'où l'on vient (recette R25-4), sinon à la semaine
    # du jour choisi (C-F9, D-409 ; relecture de f4).
    week = _week_url_of(form.initial.get("start_date") or today)
    cancel_url, cancel_label = back.back_to(request, week, TO_PLANNING)
    return render(
        request,
        "interventions/meetings/form.html",
        {
            "form": form,
            "meeting": None,
            "tab_day": today,
            "cancel_url": cancel_url,
            "cancel_label": cancel_label,
        },
    )


def _week_url(meeting) -> str:
    """La semaine du rendez-vous au planning du bureau."""
    return _week_url_of(meeting.start_date)


def _week_url_of(day) -> str:
    return f"{reverse('planning:week')}?semaine={planning.monday_of(day):%Y-%m-%d}"


def _gone(request):
    context = {"to_planning": request.user.allows("office")}
    return render(request, "interventions/meetings/gone.html", context, status=404)


@office
@require_GET
def meeting_people(request):
    """Les personnes avec la journée de chacune pour le premier jour choisi (recette R26-16) ; ce
    rendez-vous (``rendez_vous``) n'y compte pas comme un autre. N'écrit jamais rien."""
    known = parse_id(request.GET.get("rendez_vous"))
    meeting = Meeting.objects.filter(pk=known, removed_at__isnull=True).first() if known else None
    form = MeetingForm(request.GET, meeting=meeting)
    return render(
        request, "interventions/meetings/_people.html", {"form": form, "meeting": meeting}
    )


@signed_in
@require_GET
def meeting_detail(request, meeting_id):
    """Fiche d'un rendez-vous (FR-011) ; les gestes du bureau seulement pour lui."""
    try:
        meeting = meetings.openable(request.user, meeting_id)
    except Meeting.DoesNotExist:
        return _gone(request)
    can_edit = request.user.allows("office")
    back_url, back_label = reverse("home"), "Retour à l'accueil"
    if can_edit:
        back_url, back_label = back.back_to(request, _week_url(meeting), TO_PLANNING)
    context = {
        "meeting": meeting,
        "span": meeting.span(),
        "can_edit": can_edit,
        "back_url": back_url,
        "back_label": back_label,
    }
    return render(request, "interventions/meetings/detail.html", context)


@office
@require_http_methods(["GET", "POST"])
def meeting_edit(request, meeting_id):
    """« Modifier » (FR-014) ; une version dépassée est refusée, rien n'est écrit (FR-015)."""
    meeting = Meeting.objects.filter(pk=meeting_id, removed_at__isnull=True).first()
    if meeting is None:
        return _already_removed(request, meeting_id)
    sheet = reverse("planning:meeting", args=[meeting.pk])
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
                return _already_removed(request, meeting_id)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return _saved(request, saved, "Rendez-vous modifié.", sheet)
    else:
        form = MeetingForm(initial=initial_of(meeting), meeting=meeting)
    return render(
        request,
        "interventions/meetings/form.html",
        {
            "form": form,
            "meeting": meeting,
            "tab_day": planning.today(),
            "cancel_url": sheet,
            "cancel_label": "Retour au rendez-vous",
        },
    )


@office
@require_http_methods(["GET", "POST"])
def meeting_remove(request, meeting_id):
    """« Retirer le rendez-vous » (FR-014) : confirmation, puis la semaine du rendez-vous."""
    meeting = Meeting.objects.filter(pk=meeting_id, removed_at__isnull=True).first()
    if meeting is None:
        return _already_removed(request, meeting_id)
    if request.method == "POST":
        try:
            meetings.remove_meeting(
                meeting.pk, actor=request.user, version=parse_id(request.POST.get("version"))
            )
        except Meeting.DoesNotExist:
            return _already_removed(request, meeting_id)
        except ValidationError as error:
            for text in error.messages:
                messages.error(request, text)
            return redirect("planning:meeting", meeting_id=meeting.pk)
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
    """« Marquer comme rendue » ou « Remettre à rendre » une offre (FR-013, recette R26-11)."""
    version = request.POST.get("version", "")
    handed = request.POST.get("rendue", "")
    known = parse_id(version)  # chiffres ASCII, longueur bornée : jamais 500 (relecture de f4)
    if handed not in ("0", "1") or known is None:
        return redirect("planning:meeting", meeting_id=meeting_id)
    try:
        meetings.set_handed(meeting_id, actor=request.user, handed=handed == "1", version=known)
    except Meeting.DoesNotExist:
        return _already_removed(request, meeting_id)
    except ValidationError as error:
        messages.error(request, sentences(error.messages))
    else:
        messages.success(
            request, "Offre marquée comme rendue." if handed == "1" else "Offre remise à rendre."
        )
    return redirect("planning:meeting", meeting_id=meeting_id)
