"""Pages du bureau : semaine de tous, fiche des heures d'une personne, validation et
réouverture d'une semaine (lot F6, spec 015, US2, FR-010 à FR-017, contracts/routes.md).

Le Bureau lit tout ; seule la Direction valide et rouvre (contrôlé ici et dans le service).
La semaine passée s'affiche par défaut : c'est celle qui se valide.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urlencode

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
from apps.interventions import agenda, fieldwork, planning
from apps.interventions import corrections as office_hours
from apps.interventions.access import interventions_visible_to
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


# Réglages qui manquent (constat R41-2, D-841) : une phrase chacun, avec son lien pour la
# Direction ; le refus de valider, qui redirait la même chose, ne s'écrit plus à côté.
SETTINGS = {
    days.HOURS_MISSING: (
        weeks.HOURS,
        "Horaires de l'entreprise non saisis : la journée de base n'est pas comptée et aucune "
        "semaine ne se valide.",
    ),
    days.HOLIDAYS_UNKNOWN: (
        weeks.CANTON,
        "Canton non choisi : les jours fériés ne sont pas déduits et aucune semaine ne se valide.",
    ),
}
IN_NOTICES = (weeks.HOURS, weeks.CANTON)


def _setting_notices(notices, *, direction: bool) -> list[RefusalView]:
    found = []
    for notice in notices:
        code, text = SETTINGS[notice]
        name, link = REFUSAL_LINKS[code]
        found.append(RefusalView(text, reverse(name), link) if direction else RefusalView(text))
    return found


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
            "common": [
                refusal_view(refusal) for refusal in found.common if refusal.code not in IN_NOTICES
            ],
            "settings": _setting_notices(found.notices, direction=request.user.allows("direction")),
            "late": weeks.late_weeks(found.today, shown=monday),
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
    month = agenda.month_from(request.GET.get("mois"), today=pages.month_shown(monday, now.date()))
    found = pages.person_week(person, monday, viewer=request.user, now=now, month=month)
    refusal = None
    if found.validation is None and found.state.due:
        common = weeks.common_refusals(
            monday,
            found.today,
            hours_set=found.hours_set,
            holidays_known=found.holidays_known,
            employment=days.employment(person),
        )
        refusal = common[0] if common else weeks.person_refusals([person], monday).get(person.pk)
    timer = None
    if refusal is None or refusal.code != weeks.TIMER:
        timer = pages.running_timer(person, viewer=request.user, now=now)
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
            # Un réglage manquant se dit déjà en haut, avec son lien ; un chronomètre de cette
            # semaine se dit dans le refus de valider, avec le sien.
            "refusal_told": refusal is not None and refusal.code in IN_NOTICES,
            "settings": _setting_notices(found.notices, direction=request.user.allows("direction")),
            "timer": timer,
            "pending": weeks.pending_requests([person.pk], monday).get(person.pk, 0),
            "direction": request.user.allows("direction"),
            "tracked": days.tracked(person),
            "closed_until": (
                days.employment(person).last
                if not person.still_here() and person.is_field_worker
                else None
            ),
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
            "overtime_add": day_url(
                reverse("timesheets:overtime_add", args=[person.pk]), monday, found.today
            ),
            # Ses demandes de correction (US5, FR-011) : en attente d'abord ; « Répondre » pour
            # la Direction ; le retrait reste à la personne.
            "requests": _person_requests(person, viewer=request.user, now=now),
        },
    )


# Demandes montrées sur la fiche des heures : les dernières, la liste complète est à part.
PERSON_REQUESTS = 10


def _person_requests(person, *, viewer, now) -> list:
    found = pending_first(CorrectionRequest.objects.filter(worker=person))
    return _request_rows(found[:PERSON_REQUESTS], viewer=viewer, now=now)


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
        if outcome.refusal.code in (weeks.ALREADY, weeks.NOT_DUE):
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
    people = [person.pk for person in weeks.people_of(monday, today=_now().date())]
    seen = _shown(request.POST, {pk: f"total-{pk}" for pk in people})
    if seen:
        # Constat R41-3 (D-848) : seulement les semaines que la confirmation montrait ; une
        # personne devenue « À valider » depuis attend d'être lue.
        people = [pk for pk in people if pk in seen]
    outcomes = weeks.validate(people, monday, actor=request.user, seen=seen)
    # Avant l'entrée ou après le départ, la semaine n'était pas proposée : rien à en dire (D-611).
    _report(
        request,
        [
            outcome
            for outcome in outcomes
            if outcome.refusal is None or outcome.refusal.code != weeks.NOT_DUE
        ],
    )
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
    seen = _shown(request.POST, {person.pk: "total"})
    _report(request, weeks.validate([person.pk], monday, actor=request.user, seen=seen))
    return redirect(_week_url("timesheets:person", monday, person.pk))


def _shown(post, names: dict[int, str]) -> dict[int, int]:
    """Total affiché de chaque personne (minutes) quand la page s'est ouverte (R41-3, D-651) ;
    une page ouverte avant la mise à jour n'en envoie pas : sa validation passe comme avant."""
    found = {}
    for pk, name in names.items():
        value = post.get(name, "")
        # « ² » passe isdigit() mais pas int() : chiffres décimaux seulement, six au plus.
        if value.isdecimal() and len(value) <= 6:
            found[pk] = int(value)
    return found


@access_policy("direction")
@require_POST
def reopen(request, pk):
    """Rouvre la semaine validée d'une personne (au journal) ; depuis une demande de correction,
    on y revient (E-G3)."""
    person = _person(pk)
    monday = _posted_week(request)
    if monday is None:
        messages.error(request, "Semaine introuvable : rien n'est rouvert.")
        return redirect("timesheets:person", person.pk)
    refusal = weeks.reopen(person.pk, monday, actor=request.user)
    if refusal is None:
        messages.success(
            request,
            f"Semaine {de(person.display_name)} rouverte : ses heures se corrigent de nouveau. La "
            "personne est prévenue.",
        )
    else:
        messages.error(request, refusal.text)
    asked = _asked_from(request.POST, person)
    return redirect(asked or _week_url("timesheets:person", monday, person.pk))


def _asked_from(data, person) -> str:
    """L'adresse de la demande de correction d'où l'on vient (``demande``), si c'est une demande
    en attente de cette personne ; "" sinon."""
    value = data.get("demande", "")
    if not (value.isascii() and value.isdigit() and len(value) < 19):
        return ""
    found = CorrectionRequest.objects.filter(
        pk=int(value), worker=person, status=RequestStatus.PENDING
    )
    return reverse("timesheets:request_answer", args=[int(value)]) if found.exists() else ""


# Heures supplémentaires notées (US4, FR-025, FR-026) ----------------------------------------


def asked_day(value, today: date) -> date:
    """Le jour demandé (``?jour=``) s'il est valable et passé, sinon aujourd'hui."""
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return today
    return day if day.year in planning.YEARS and day <= today else today


def week_day(monday: date, today: date) -> date:
    """Le jour proposé depuis la semaine regardée (constat R43-4, D-841) : aujourd'hui s'il en
    est, sinon son lundi ; aujourd'hui pour une semaine à venir."""
    return monday if monday + timedelta(days=6) < today else today


def day_url(url: str, monday: date, today: date) -> str:
    """L'adresse d'un formulaire d'heures, au jour proposé depuis cette semaine."""
    return f"{url}?jour={week_day(monday, today):%Y-%m-%d}"


def form_day(request, today: date) -> date:
    """Le jour dont la journée se lit à côté du formulaire (décision 14) : celui du champ. Le
    champ redemande ce morceau de page à chaque changement (``?day=``)."""
    if request.method == "POST":
        return asked_day(request.POST.get("day"), today)
    return asked_day(request.GET.get("day") or request.GET.get("jour"), today)


def overtime_page(request, person, *, action: str, back_url: str, title: str, done):
    """Formulaire des heures supplémentaires, commun au bureau et à « Mes heures » ; ``done``
    donne l'adresse du retour d'après le lundi de la semaine notée. Un double envoi ne note
    qu'une fois (jeton d'envoi, D-562)."""
    now = _now()
    today = now.date()
    own = person.pk == request.user.pk
    day = form_day(request, today)
    # Le chantier déjà choisi reste, s'il est encore proposé pour le nouveau jour.
    form = OvertimeForm(
        request.POST or None,
        sites=overtime.site_choices(person, day),
        own=own,
        initial={"day": day, "worksite": request.GET.get("worksite")},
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
        "own": own,
        "counted": pages.day_view(person, day, viewer=request.user, now=now),
    }
    return render(request, "timesheets/overtime_form.html", context)


def back_week(name: str, request, *args) -> str:
    """Retour ou « Annuler » d'un formulaire d'heures : la semaine du jour choisi."""
    day = form_day(request, _now().date())
    return _week_url(name, planning.monday_of(day), *args)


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
    """Le bureau note des heures supplémentaires pour une personne suivie (FR-026) ; depuis une
    demande de correction, la Direction y revient (E-G3)."""
    person = _person(pk)
    asked = _asked_from(request.GET, person) if request.user.allows("direction") else ""
    action = reverse("timesheets:overtime_add", args=[person.pk])
    return overtime_page(
        request,
        person,
        action=f"{action}?{urlencode({'demande': request.GET['demande']})}" if asked else action,
        back_url=asked or back_week("timesheets:person", request, person.pk),
        title=f"Heures supplémentaires {de(person.display_name)}",
        done=lambda monday: asked or _week_url("timesheets:person", monday, person.pk),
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


def pending_first(found):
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


def _request_rows(items, *, viewer, now) -> list:
    """Rangées du bureau : la journée concernée tant que la demande attend, « Voir la semaine »,
    et « Répondre » pour la Direction."""
    items = list(items)
    direction = viewer.allows("direction")
    counted = pages.request_days(items, viewer=viewer, now=now)
    return [
        pages.request_row(
            item,
            week_url=_request_week_url(item),
            answer_url=reverse("timesheets:request_answer", args=[item.pk]) if direction else "",
            counted=counted.get((item.worker_id, item.day)) if item.is_pending else None,
        )
        for item in items
    ]


@access_policy("office")
@require_GET
def requests(request):
    """Les demandes de correction : en attente d'abord, puis traitées et retirées (50 par
    page). Le Bureau les lit ; seule la Direction y répond."""
    found = pending_first(CorrectionRequest.objects.all())
    page = Paginator(found, REQUESTS_PER_PAGE).get_page(request.GET.get("page"))
    rows = _request_rows(page, viewer=request.user, now=_now())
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
    # La journée concernée et les gestes qui la corrigent, à côté de la réponse (E-G3, D-429).
    now = _now()
    counted = pages.request_days([item], viewer=request.user, now=now)[item.worker_id, item.day]
    monday = planning.monday_of(item.day)
    note_url = reverse("timesheets:overtime_add", args=[item.worker_id])
    context = {
        "form": form,
        "person": item.worker,
        "row": pages.request_row(item, week_url=_request_week_url(item)),
        "counted": counted,
        "monday": monday,
        "validated": counted.count.validated,
        "timer": pages.running_timer(item.worker, viewer=request.user, now=now),
        "note_url": f"{note_url}?{urlencode({'jour': item.day.isoformat(), 'demande': item.pk})}",
    }
    return render(request, "timesheets/answer_form.html", context)


@access_policy("direction")
@require_POST
def request_timer_stop(request, pk):
    """Arrête sans heures le chronomètre oublié, depuis la réponse à une demande de correction
    (constat T2c-1, D-846), puis y revient."""
    item = get_object_or_404(CorrectionRequest.objects.select_related("worker"), pk=pk)
    timer = pages.running_timer(item.worker, viewer=request.user, now=_now())
    intervention = (
        interventions_visible_to(request.user).filter(number=timer.number).first()
        if timer
        else None
    )
    if intervention and office_hours.stop_timer(
        intervention, actor=request.user, timer=request.POST.get("timer", "")
    ):
        messages.success(request, "Chronomètre arrêté : aucune heure n'est enregistrée.")
    else:
        messages.info(request, fieldwork.TIMER_NOT_RUNNING)
    return redirect("timesheets:request_answer", item.pk)
