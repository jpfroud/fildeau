"""Pages du bureau : semaine de tous, fiche des heures d'une personne, validation et
réouverture d'une semaine (lot F6, spec 015, US2, FR-010 à FR-017, contracts/routes.md).

Le Bureau lit tout ; seule la Direction valide et rouvre (contrôlé ici et dans le service).
La semaine passée s'affiche par défaut : c'est celle qui se valide.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Case, IntegerField, Value, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.submissions import ALREADY, AlreadyRecordedError, recorded_once
from apps.core.templatetags.texts import de
from apps.interventions import agenda, planning
from apps.staff import photos
from apps.staff.models import Employee

from . import corrections, days, overtime, pages, weeks
from .forms import AnswerForm, OvertimeForm
from .models import CorrectionRequest, Overtime, RequestStatus

# Liens qui règlent un refus (US2, scénario 8) : horaires et canton dans « Réglages ».
REFUSAL_LINKS = {
    weeks.HOURS: ("working_hours", "Saisir les horaires de l'entreprise"),
    weeks.CANTON: ("staff:holidays", "Choisir le canton"),
}


def _now():
    return timezone.localtime()


def _shown_week(request, now) -> date:
    """La semaine demandée (``?semaine=``), sinon la semaine passée (FR-010)."""
    return planning.week_from(request.GET.get("semaine"), today=now.date() - timedelta(days=7))


def _posted_week(request) -> date | None:
    """Le lundi de la semaine envoyée (champ ``semaine``) ; None s'il est faux."""
    return _week_of(request.POST.get("semaine", ""))


def _week_of(value: str) -> date | None:
    try:
        day = date.fromisoformat(value)
    except TypeError, ValueError:
        return None
    if day.year not in planning.YEARS:
        return None
    return planning.monday_of(day)


def _person(pk: int):
    """Une personne suivie ou qui l'a été, sinon 404 (contracts/routes.md)."""
    person = get_object_or_404(get_user_model(), pk=pk)
    if not days.ever_tracked(person):
        raise Http404("Cette personne n'a pas d'heures.")
    return person


def _week_url(name: str, monday: date, *args) -> str:
    return f"{reverse(name, args=args)}?semaine={monday:%Y-%m-%d}"


@dataclass(frozen=True)
class RefusalView:
    """Un refus et le lien qui le règle."""

    text: str
    url: str = ""
    link: str = ""


def refusal_view(refusal: weeks.Refusal | None) -> RefusalView | None:
    if refusal is None:
        return None
    if refusal.code == weeks.TIMER:
        return RefusalView(
            refusal.text,
            reverse("interventions:detail", args=[refusal.number]),
            f"Ouvrir l'intervention n° {refusal.number}",
        )
    if refusal.code == weeks.ACCOUNT:
        return RefusalView(refusal.text)
    name, link = REFUSAL_LINKS.get(refusal.code, ("", ""))
    return RefusalView(refusal.text, reverse(name) if name else "", link)


def _photos(people) -> dict[int, str]:
    employees = Employee.objects.filter(user_id__in=[person.pk for person in people])
    return {employee.user_id: photos.url(employee) for employee in employees}


@access_policy("office")
@require_GET
def week(request):
    """Semaine de tous (s1-16) : les jours, les totaux et l'état de chaque personne suivie."""
    now = _now()
    monday = _shown_week(request, now)
    found = weeks.week_rows(monday, now=now)
    photo_urls = _photos([row.person for row in found.rows])
    return render(
        request,
        "timesheets/week.html",
        {
            "week": found,
            "dates": planning.week_title(monday).removeprefix(planning.TITLE_LEAD),
            "previous": monday - timedelta(days=7),
            "next": monday + timedelta(days=7),
            "rows": [
                (row, photo_urls.get(row.person.pk, ""), refusal_view(row.refusal))
                for row in found.rows
            ],
            "common": [refusal_view(refusal) for refusal in found.common],
            "can_validate": request.user.allows("direction") and not found.common,
            "waiting": CorrectionRequest.objects.filter(status=RequestStatus.PENDING).count(),
        },
    )


@access_policy("office")
@require_GET
def person(request, pk):
    """Fiche des heures d'une personne : sa semaine (passée par défaut), le mois choisi, l'état,
    l'historique de la semaine et, pour la Direction, « Valider » ou « Rouvrir »."""
    person = _person(pk)
    now = _now()
    monday = _shown_week(request, now)
    month = agenda.month_from(request.GET.get("mois"), today=now.date())
    found = pages.person_week(person, monday, now=now, month=month)
    refusal = None
    if found.validation is None:
        common = weeks.common_refusals(
            monday, found.today, hours_set=found.hours_set, holidays_known=found.holidays_known
        )
        refusal = common[0] if common else weeks.person_refusals([person], monday).get(person.pk)
    return render(
        request,
        "timesheets/person.html",
        {
            "person": person,
            "week": found,
            "week_url": reverse("timesheets:person", args=[person.pk]),
            "back_url": _week_url("timesheets:week", monday),
            "history": weeks.history(person, monday),
            "differs": weeks.differing_days([day.count for day in found.days]),
            "refusal": refusal_view(refusal),
            "pending": weeks.pending_requests([person.pk], monday).get(person.pk, 0),
            "direction": request.user.allows("direction"),
            "tracked": days.tracked(person),
            # B-G10 (D-394) : « Avant l'entrée » sans date d'entrée se lit avec cet avis.
            "start_missing": days.tracked(person) and days.start_missing(person),
            "joined": timezone.localdate(person.date_joined),
            # Jours de travail (US6) : la Direction les règle depuis la fiche des heures.
            "schedule_url": (
                reverse("staff:schedule", args=[person.pk])
                if request.user.allows("direction")
                else ""
            ),
            # Heures supplémentaires notées (US4) : le bureau les retire toutes.
            "overtime": pages.overtime_rows(
                person,
                monday,
                validated=found.validation is not None,
                remove_url=lambda entry: reverse("timesheets:overtime_remove", args=[entry.pk]),
            ),
            "overtime_add": reverse("timesheets:overtime_add", args=[person.pk]),
            # Ses demandes de correction (US5, FR-011) : en attente d'abord ; « Répondre » pour
            # la Direction ; le retrait reste à la personne.
            "requests": _person_requests(person, direction=request.user.allows("direction")),
        },
    )


# Demandes montrées sur la fiche des heures : les dernières, la liste complète est à part.
PERSON_REQUESTS = 10


def _person_requests(person, *, direction: bool) -> list:
    found = _pending_first(CorrectionRequest.objects.filter(worker=person))
    return _request_rows(found[:PERSON_REQUESTS], direction=direction)


def _report(request, outcomes) -> None:
    """Message récapitulatif : validées, puis chaque refus avec sa raison."""
    validated = [outcome.person.display_name for outcome in outcomes if outcome.validated]
    if validated:
        count = len(validated)
        label = "semaine validée" if count == 1 else "semaines validées"
        messages.success(request, f"{count} {label} : {', '.join(validated)}.")
    for outcome in outcomes:
        if outcome.refusal is None:
            continue
        if outcome.refusal.code == weeks.ALREADY:
            messages.info(request, outcome.refusal.text)
        else:
            messages.error(request, f"{outcome.person.display_name} : {outcome.refusal.text}")
    if not outcomes:
        messages.info(request, "Personne n'a d'heures à valider cette semaine.")


@access_policy("direction")
@require_http_methods(["GET", "POST"])
def validate_all(request):
    """« Valider la semaine pour tous » : chaque personne suivie pas encore validée. Une page
    demande d'abord confirmation (D-377) et nomme les personnes à 0 h ou avec une demande de
    correction en attente : ensuite, chaque semaine se rouvre une par une."""
    if request.method != "POST":
        return _confirm_all(request)
    monday = _posted_week(request)
    if monday is None:
        messages.error(request, "Semaine introuvable : rien n'est validé.")
        return redirect("timesheets:week")
    people = [person.pk for person in weeks.tracked_people()]
    outcomes = weeks.validate(people, monday, actor=request.user)
    _report(request, outcomes)
    return redirect(_week_url("timesheets:week", monday))


def _confirm_all(request):
    monday = _week_of(request.GET.get("semaine", ""))
    if monday is None:
        messages.error(request, "Semaine introuvable : rien n'est validé.")
        return redirect("timesheets:week")
    found = weeks.week_rows(monday, now=_now())
    if not found.to_validate:
        messages.info(request, "Personne n'a d'heures à valider cette semaine.")
        return redirect(_week_url("timesheets:week", monday))
    return render(
        request,
        "timesheets/validate_all.html",
        {
            "monday": monday,
            "dates": planning.week_title(monday).removeprefix(planning.TITLE_LEAD),
            "week": found,
        },
    )


@access_policy("direction")
@require_POST
def validate(request, pk):
    """Valide la semaine d'une personne ; refus avec la raison."""
    person = _person(pk)
    monday = _posted_week(request)
    if monday is None:
        messages.error(request, "Semaine introuvable : rien n'est validé.")
        return redirect("timesheets:person", person.pk)
    _report(request, weeks.validate([person.pk], monday, actor=request.user))
    return redirect(_week_url("timesheets:person", monday, person.pk))


@access_policy("direction")
@require_POST
def reopen(request, pk):
    """Rouvre la semaine validée d'une personne (au journal)."""
    person = _person(pk)
    monday = _posted_week(request)
    if monday is None:
        messages.error(request, "Semaine introuvable : rien n'est rouvert.")
        return redirect("timesheets:person", person.pk)
    refusal = weeks.reopen(person.pk, monday, actor=request.user)
    if refusal is None:
        messages.success(
            request,
            f"Semaine {de(person.display_name)} rouverte : ses heures se corrigent de nouveau.",
        )
    else:
        messages.error(request, refusal.text)
    return redirect(_week_url("timesheets:person", monday, person.pk))


# Heures supplémentaires notées (US4, FR-025, FR-026) ----------------------------------------


def overtime_page(request, person, *, action: str, back_url: str, title: str, done):
    """Formulaire des heures supplémentaires, commun au bureau et à « Mes heures » ; ``done``
    donne l'adresse du retour d'après le lundi de la semaine notée. Un double envoi ne note
    qu'une fois (jeton d'envoi, D-562)."""
    today = timezone.localdate()
    form = OvertimeForm(
        request.POST or None,
        sites=overtime.site_choices(person, today),
        initial={"day": today},
    )
    if request.method == "POST" and form.is_valid():
        try:
            with recorded_once(request, form):
                entry = overtime.add(person, actor=request.user, **form.values())
        except AlreadyRecordedError:
            messages.info(request, ALREADY)
            return redirect(done(planning.monday_of(form.cleaned_data["day"])))
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, f"Heures supplémentaires notées : {overtime.label(entry)}.")
            return redirect(done(planning.monday_of(entry.day)))
    context = {
        "form": form,
        "person": person,
        "action": action,
        "back_url": back_url,
        "title": title,
        "own": person.pk == request.user.pk,
    }
    return render(request, "timesheets/overtime_form.html", context)


def removed_message(request, remove) -> None:
    """Message d'un retrait : fait, déjà fait, ou refusé (semaine validée)."""
    try:
        done = remove()
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        if done:
            messages.success(request, "Heures supplémentaires retirées.")
        else:
            messages.info(request, overtime.GONE)


@access_policy("office")
@require_http_methods(["GET", "POST"])
def overtime_add(request, pk):
    """Le bureau note des heures supplémentaires pour une personne suivie (FR-026)."""
    person = _person(pk)
    return overtime_page(
        request,
        person,
        action=reverse("timesheets:overtime_add", args=[person.pk]),
        back_url=reverse("timesheets:person", args=[person.pk]),
        title=f"Heures supplémentaires {de(person.display_name)}",
        done=lambda monday: _week_url("timesheets:person", monday, person.pk),
    )


@access_policy("office")
@require_POST
def overtime_remove(request, pk):
    """Le bureau retire des heures supplémentaires notées ; refusé dans une semaine validée."""
    entry = get_object_or_404(Overtime, pk=pk)
    removed_message(request, lambda: overtime.remove(entry.pk, actor=request.user))
    return redirect(_week_url("timesheets:person", planning.monday_of(entry.day), entry.worker_id))


# Demandes de correction (US5, FR-028, FR-029) -----------------------------------------------

REQUESTS_PER_PAGE = 50


def _request_week_url(item) -> str:
    return _week_url("timesheets:person", planning.monday_of(item.day), item.worker_id)


def _pending_first(found):
    """En attente d'abord, puis les plus récentes, traitées ou retirées."""
    return (
        found.select_related("worker", "answered_by")
        .annotate(
            waiting=Case(
                When(status=RequestStatus.PENDING, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("waiting", "-created_at", "-pk")
    )


def _request_rows(items, *, direction: bool) -> list:
    """Rangées du bureau : « Voir la semaine », et « Répondre » pour la Direction."""
    return [
        pages.request_row(
            item,
            week_url=_request_week_url(item),
            answer_url=reverse("timesheets:request_answer", args=[item.pk]) if direction else "",
        )
        for item in items
    ]


@access_policy("office")
@require_GET
def requests(request):
    """Les demandes de correction : en attente d'abord, puis traitées et retirées (50 par
    page). Le Bureau les lit ; seule la Direction y répond."""
    found = _pending_first(CorrectionRequest.objects.all())
    page = Paginator(found, REQUESTS_PER_PAGE).get_page(request.GET.get("page"))
    rows = _request_rows(page, direction=request.user.allows("direction"))
    context = {
        "page": page,
        "rows": rows,
        "waiting": CorrectionRequest.objects.filter(status=RequestStatus.PENDING).count(),
    }
    return render(request, "timesheets/requests.html", context)


@access_policy("direction")
@require_http_methods(["GET", "POST"])
def request_answer(request, pk):
    """La Direction répond à une demande en attente, ce qui la traite et notifie la personne."""
    item = get_object_or_404(
        CorrectionRequest.objects.select_related("worker", "answered_by"), pk=pk
    )
    if not item.is_pending:
        messages.info(request, corrections.GONE)
        return redirect("timesheets:requests")
    form = AnswerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            corrections.answer(item.pk, actor=request.user, text=form.cleaned_data["answer"])
        except ValidationError as error:
            messages.info(request, " ".join(error.messages))
        else:
            messages.success(request, f"Réponse envoyée à {item.worker.display_name}.")
        return redirect("timesheets:requests")
    context = {"form": form, "row": pages.request_row(item, week_url=_request_week_url(item))}
    return render(request, "timesheets/answer_form.html", context)
