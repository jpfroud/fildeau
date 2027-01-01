"""Écrans des employés, des congés et des jours fériés (lot F4, contracts/routes.md).

Bureau (Direction et Bureau) : liste, fiches, congés et absences, en lecture pour le Bureau,
qui voit les employés actifs (404 sur la page d'un compte désactivé, revue R10) et, depuis D-868,
les employés archivés, dont il range encore la dernière fiche de salaire.
Direction : modifications, photo, décisions, réglages, documents d'un employé (lot L6 : elle
seule et la personne les voient). Fiches de salaire (D-864) : le bureau les range. Chaque
employé : « Mes congés », « Mes documents » et « Mes fiches de salaire ».
Les règles et le journal sont dans les services ; une erreur de saisie répond 200 avec le
message sous son champ.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts import open_work
from apps.accounts.models import USERNAME_TAKEN, lock_departures, provisional_change
from apps.core.audit import record
from apps.core.dates import in_range
from apps.core.policies import access_policy
from apps.core.seen import locked, locked_row
from apps.core.templatetags.texts import de
from apps.interventions import colors, planned
from apps.interventions.absences import with_reasons
from apps.interventions.appointments import Appointment
from apps.interventions.models import Absence, AppointmentSlot, PlanningColor, WorkerColor

from . import (
    balance,
    departures,
    documents,
    getting_started,
    holidays,
    hours,
    leave,
    photos,
    presence,
    purge,
    readiness,
    schedules,
)
from .employees import FIELDS, employee_of, save_employee
from .forms import (
    PART_TIME_RIGHT,
    ClosureForm,
    DepartureForm,
    DocumentForm,
    EmployeeForm,
    EntitlementForm,
    EntitlementLineForm,
    HolidaySettingsForm,
    LeaveForForm,
    LeaveForm,
    NewEmployeeForm,
    PayslipForm,
    RefuseForm,
    RetentionForm,
    WorkScheduleForm,
    year_from,
)
from .models import (
    Closure,
    LeaveEntitlement,
    LeaveKind,
    LeaveRequest,
    LeaveStatus,
    StaffSettings,
    WorkSchedule,
    month_name,
)
from .search import employees_for, searched

office = access_policy("office")
direction_only = access_policy("direction")
connected = access_policy("authenticated")

User = get_user_model()
# Absences par page sur la fiche d'un employé : les plus récentes d'abord, toutes à portée (D-429).
ABSENCES_SHOWN = 100


@dataclass(frozen=True)
class Row:
    """Une ligne de la liste « Employés » : compte, fiche, état du jour, photo."""

    user: object
    employee: object
    state: presence.Presence
    # « Jamais connecté » ou « Alertes pas activées » (constat P50-2) ; vide sinon.
    note: str = ""

    @property
    def leaving(self) -> str:
        """« départ le 31.12.2026 », tant que la personne est là."""
        return "" if self.user.is_archived else self.user.departure

    @property
    def photo_url(self) -> str:
        return photos.url(self.employee)

    @property
    def subtitle(self) -> str:
        """Fonction, sinon le rôle (FR-002)."""
        return self.employee.job_title or self.user.get_role_display()


def _is_direction(request) -> bool:
    return request.user.allows("direction")


def _staff_user(pk, *, employee=True):
    """Compte du personnel, jamais un sous-traitant (lot F11, R6) : 404 sinon."""
    users = User.objects.staff()
    return get_object_or_404(users.select_related("employee") if employee else users, pk=pk)


def _employee_user(request, pk):
    """Compte d'une fiche ; le Bureau reçoit 404 pour un compte désactivé (revue R10), sauf celui
    d'un employé archivé, avec sa date de sortie (D-868)."""
    user = _staff_user(pk)
    if not _shown_to(request.user, user):
        raise Http404
    return user


def _shown_to(viewer, user) -> bool:
    """La règle de ``shown_to_office``, pour un compte déjà lu."""
    return user.is_active or user.last_day is not None or viewer.allows("direction")


def _today() -> date:
    return timezone.localdate()


def _active_staff():
    """Le personnel actif, dans l'ordre des noms (jamais un sous-traitant)."""
    people = User.objects.staff().reachable().select_related("employee")
    return people.order_by("last_name", "first_name", "username")


# Liste et fiche ------------------------------------------------------------------------------


@office
@require_GET
def employee_list(request):
    """« Employés » (maquette s1-16) : recherche, ajout, une ligne par employé, tuiles."""
    direction = _is_direction(request)
    # Le Bureau voit les employés actifs (revue R2) et les anciens employés (D-868) ; la Direction
    # voit aussi les comptes seulement désactivés.
    # Même règle que le groupe « Employés » de la recherche globale (lot F8, R5).
    search = (request.GET.get("q") or "").strip()[:100]
    users = list(searched(employees_for(request.user), search, direction=direction))
    # L'état du moment (B-G12) : « En intervention jusqu'à 11:30 », « Libre jusqu'à 14:00 »…
    states = presence.presences(users, _today(), at=timezone.localtime())
    # Rangées de la maquette (D-201) : identifiant, connexion et double authentification sont
    # dans « Compte et accès ».
    notes = readiness.notes(users)
    rows = [Row(user, employee_of(user), states[user.pk], notes.get(user.pk, "")) for user in users]
    return render(
        request,
        "staff/employee_list.html",
        {
            "rows": [row for row in rows if not row.user.is_archived],
            "former": [row for row in rows if row.user.is_archived],
            "search": search,
            "direction": direction,
        },
    )


@office
@require_GET
def employee_detail(request, pk):
    """Fiche d'un employé (s1-14 en plus simple) : en-tête, une tuile par page, puis les cartes
    « Congés / Vacances », « Demandes en attente » et « Heures – <mois> » (lot F6) de la colonne
    de droite de la maquette."""
    user = _employee_user(request, pk)
    employee = employee_of(user)
    today = _today()
    pending = LeaveRequest.objects.filter(employee=user, status=LeaveStatus.PENDING)
    right = balance.balance(user.pk, today.year)
    return render(
        request,
        "staff/employee_detail.html",
        {
            "person": user,
            "employee": employee,
            "photo_url": photos.url(employee),
            "state": presence.presence(user, today, at=timezone.localtime()),
            "note": readiness.notes([user]).get(user.pk, ""),
            "direction": _is_direction(request),
            # Départ (D-868) : jamais le sien.
            "can_archive": _is_direction(request) and user.pk != request.user.pk,
            "leaves_open_work": (
                _is_direction(request) and user.last_day is not None and bool(open_work.of(user))
            ),
            "balance": right,
            "to_complete": _to_complete(user, employee, right) if _is_direction(request) else [],
            "pending_rows": _rows(
                pending.select_related("employee").order_by("start_date", "pk"), office=True
            ),
            "today": today,
            # Lot F6 (s1-14, FR-036) : carte « Heures – <mois> » et adresse de la fiche des
            # heures, rendues par l'app des heures (aucune sans elle).
            "hours_card": hours.month_card(user, timezone.now()),
        },
    )


def _to_complete(user, employee, right: balance.Balance) -> list[tuple[str, str]]:
    """Ce qui manque à la fiche d'un employé (constat R45-2, D-843) : ses jours de travail à temps
    partiel, son droit aux vacances, sa photo ; chaque ligne part une fois faite."""
    if not user.still_here():
        return []
    found = []
    part_time = employee.activity_rate < 100
    if part_time and not WorkSchedule.objects.filter(employee=user).exists():
        found.append(("Jours de travail", reverse("staff:schedule", args=[user.pk])))
    if right.entitlement is None:
        url = reverse("staff:employee_leave", args=[user.pk])
        found.append((f"Droit aux vacances {right.year}", f"{url}?annee={right.year}#droit"))
    if not employee.photo:
        found.append(("Photo", reverse("staff:edit", args=[user.pk]) + "#id_photo"))
    return found


def _color_of(user) -> str:
    return WorkerColor.objects.filter(worker=user).values_list("color", flat=True).first() or ""


@direction_only
@require_http_methods(["GET", "POST"])
def employee_new(request):
    """« Ajouter un employé » (E-G11, D-427) : la personne et sa connexion, d'une page ; sa fiche
    est remplie avec son compte."""
    form = NewEmployeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                account = form.save()
        except IntegrityError:
            # Créé au même moment par un autre envoi, ou par un double appui (D-892).
            if not User.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", USERNAME_TAKEN)
            return render(request, "staff/employee_new.html", {"form": form})
        record(
            "account.create",
            actor=request.user,
            object_type="account",
            object_id=account.pk,
            new_value=f"{account.username} ({account.get_role_display()})",
        )
        save_employee(account, form.cleaned_data, actor=request.user)
        messages.success(
            request,
            f"Compte « {account.username} » créé. Communiquez le mot de passe provisoire de vive "
            f"voix : {provisional_change(account.provisional_since)}.",
        )
        if form.is_part_time:
            return redirect("staff:schedule", pk=account.pk)
        return redirect("staff:detail", pk=account.pk)
    return render(request, "staff/employee_new.html", {"form": form})


@direction_only
@require_http_methods(["GET", "POST"])
def employee_edit(request, pk):
    """Fiche, couleur de planning et photo d'un employé, en un enregistrement (Direction, FR-005,
    FR-006, D-427). La photo est contrôlée et réduite avant toute écriture, l'ancienne effacée.
    Verrouillée pour un envoi, la fiche lue ensuite : une correction n'efface plus celle d'une
    autre Direction (recette R49-4, D-661)."""
    user = locked(request, User.objects.staff(), pk=pk)
    employee, color = employee_of(user), _color_of(user)
    form = EmployeeForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        initial={name: getattr(employee, name) for name in FIELDS},
        person=user,
        color=color,
        has_photo=bool(employee.photo),
    )
    reduced = None
    if form.is_valid() and form.cleaned_data["photo"]:
        try:
            reduced = photos.reduce(form.cleaned_data["photo"])
        except ValidationError as error:
            form.add_error("photo", error)
    if not form.is_valid():
        return render(
            request,
            "staff/employee_edit.html",
            {"person": user, "photo_url": photos.url(employee), "form": form},
        )
    changed = save_employee(user, form.cleaned_data, actor=request.user)
    new_color = form.cleaned_data.get("color") or ""
    if user.is_field_worker and new_color and new_color != color:
        others = colors.choose_color(user, new_color, actor=request.user)
        changed.append("color")
        if others:
            names = ", ".join(other.display_name for other in others)
            label = PlanningColor(new_color).label
            messages.warning(
                request,
                f"La couleur « {label} » est aussi celle de {names} : les initiales les "
                "distinguent au planning.",
            )
    if reduced is not None:
        photos.set_photo(user, reduced, actor=request.user)
        changed.append("photo")
    elif form.cleaned_data.get("remove_photo") and photos.remove_photo(user, actor=request.user):
        changed.append("photo")
    messages.success(request, "Fiche enregistrée." if changed else "Aucune modification.")
    return redirect("staff:detail", pk=user.pk)


# Départ (D-868) --------------------------------------------------------------------------------


def _proposed_day(person) -> date:
    """La date notée ; sinon le dernier jour d'un compte déjà désactivé, ou aujourd'hui."""
    if person.last_day is not None:
        return person.last_day
    since = employee_of(person).inactive_since if not person.is_active else None
    return since - timedelta(days=1) if since else _today()


@direction_only
@require_http_methods(["GET", "POST"])
def departure(request, pk):
    """« Archiver l'employé », puis « Modifier la date » : la date de sortie, ce qui est encore à
    son nom et ce qui se passe ; rien ne change sans l'envoi de cette page."""
    if request.method == "POST":
        lock_departures(pk)
    person = _staff_user(pk)
    if person.pk == request.user.pk:
        messages.error(request, departures.OWN_ACCOUNT)
        return redirect("staff:detail", pk=pk)
    form = DepartureForm(
        request.POST if request.method == "POST" else None,
        initial={"last_day": _proposed_day(person), "cut_now": not person.still_here()},
        person=person,
    )
    if form.is_valid():
        data = form.cleaned_data
        try:
            changed = departures.archive(
                person, data["last_day"], cut_now=data["cut_now"], actor=request.user
            )
        except ValidationError as error:
            form.add_error("last_day", error)
        else:
            if changed:
                messages.success(request, departures.told(_staff_user(pk)))
            else:
                messages.info(request, "Aucune modification.")
            return redirect("staff:detail", pk=pk)
    years = holidays.current_settings().retention_years
    return render(
        request,
        "staff/employee_departure.html",
        {
            "person": person,
            "form": form,
            "open_work": open_work.of(person),
            "has_photo": bool(employee_of(person).photo),
            "retention_years": years,
        },
    )


@direction_only
@require_http_methods(["GET", "POST"])
def reinstate(request, pk):
    """« Réintégrer », ou « Annuler le départ » avant la date : après confirmation."""
    person = _staff_user(pk)
    if person.last_day is None:
        messages.info(request, "Cet employé n'est pas archivé.")
        return redirect("staff:detail", pk=pk)
    if request.method == "POST":
        try:
            departures.reinstate(person, seen=request.POST.get("last_day", ""), actor=request.user)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request,
                f"Départ annulé : {person.display_name} est de nouveau dans l'équipe, et son "
                "compte est ouvert.",
            )
        return redirect("staff:detail", pk=pk)
    return render(request, "staff/employee_reinstate.html", {"person": person})


@direction_only
@require_POST
def photo_moved(request, pk):
    """Une page « Modifier la fiche » ouverte avant la mise à jour envoyait la photo à part : elle
    revient à la fiche, où la photo se choisit et se retire avec le reste (D-427, D-071)."""
    user = _staff_user(pk)
    messages.info(
        request,
        "Aucune modification : la photo se choisit et se retire maintenant ici, avec « Enregistrer "
        "la fiche ».",
    )
    return redirect("staff:edit", pk=user.pk)


@connected
@require_GET
def photo(request, pk):
    """Photo d'une fiche : au bureau, ou à la personne elle-même ; sinon 404 (FR-006)."""
    viewer = request.user
    if viewer.pk != pk and not viewer.allows("office"):
        raise Http404
    user = _staff_user(pk)
    if viewer.pk != user.pk and not _shown_to(viewer, user):
        raise Http404
    employee = employee_of(user)
    if not employee.photo:
        raise Http404
    try:
        handle = default_storage.open(employee.photo, "rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(handle, content_type="image/jpeg", filename="photo.jpg")
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# Documents d'un employé (lot L6, FR-027 à FR-031, D-422) ------------------------------------------


@direction_only
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def employee_documents(request, pk):
    """Documents d'un employé : la liste et l'ajout, à la même adresse (Direction seule). Hors de
    la transaction de la requête, comme les autres envois de fichiers (D-065) : le service ouvre
    la sienne et efface le fichier si elle échoue."""
    user = _staff_user(pk)
    if request.method == "POST":
        form = DocumentForm(request.POST, request.FILES)
        if form.is_valid():
            data = form.cleaned_data
            try:
                documents.add(user, kind=data["kind"], uploaded=data["file"], actor=request.user)
            except ValidationError as error:
                form.add_error("file", error)
            else:
                messages.success(request, "Document ajouté.")
                return redirect("staff:documents", pk=user.pk)
    else:
        form = DocumentForm()
    return render(
        request,
        "staff/employee_documents.html",
        {
            "person": user,
            "documents": documents.of(user),
            "form": form,
            "no_health": documents.NO_HEALTH,
        },
    )


@direction_only
@require_GET
def document_file(request, pk, document_id):
    """Ouvre le document d'un employé (Direction) ; l'ouverture est au journal (FR-030)."""
    user = _staff_user(pk, employee=False)
    document = get_object_or_404(documents.of(user), pk=document_id)
    return documents.opened(document, actor=request.user)


@direction_only
@require_http_methods(["GET", "POST"])
def document_remove(request, pk, document_id):
    """Retire un document après confirmation : la ligne et le fichier sont effacés (FR-031)."""
    user = _staff_user(pk, employee=False)
    if request.method == "POST":
        if documents.remove(user, document_id, actor=request.user):
            messages.success(request, "Document retiré : son fichier est effacé.")
        else:
            messages.info(request, "Ce document était déjà retiré.")
        return redirect("staff:documents", pk=user.pk)
    document = get_object_or_404(documents.of(user), pk=document_id)
    return render(request, "staff/document_remove.html", {"person": user, "document": document})


@connected
@require_GET
def my_documents(request):
    """« Mes documents » (Profil) : les siens seulement, en lecture (FR-028)."""
    return render(request, "staff/my_documents.html", {"documents": documents.of(request.user)})


@connected
@require_GET
def my_document_file(request, document_id):
    """Ouvre un de ses documents ; celui d'un autre n'existe pas pour elle (404)."""
    document = get_object_or_404(documents.of(request.user), pk=document_id)
    return documents.opened(document, actor=request.user)


# Fiches de salaire (US11, FR-043 à FR-046, D-864) ------------------------------------------------


@office
@transaction.non_atomic_requests
@require_http_methods(["GET", "POST"])
def employee_payslips(request, pk):
    """Fiches de salaire d'un employé : la liste par mois et le dépôt (Bureau et Direction). Hors
    de la transaction de la requête, comme les documents (D-065)."""
    user = _employee_user(request, pk)
    if request.method == "POST":
        form = PayslipForm(request.POST, request.FILES)
        if form.is_valid():
            month = form.cleaned_data["month"]
            try:
                documents.add_payslip(
                    user, month=month, uploaded=form.cleaned_data["file"], actor=request.user
                )
            except ValidationError as error:
                form.add_error("file", error)
            else:
                name = month_name(month)
                messages.success(request, f"Fiche de salaire ajoutée : {name}.")
                count = documents.payslips_of(user).filter(period=month).count()
                if count > 1:
                    messages.warning(
                        request,
                        f"Il y a maintenant {count} fiches pour {name}. Si c'est une erreur, "
                        "retirez celle de trop.",
                    )
                return redirect("staff:payslips", pk=user.pk)
    else:
        form = PayslipForm()
    return render(
        request,
        "staff/employee_payslips.html",
        {"person": user, "payslips": documents.payslips_of(user), "form": form},
    )


@office
@require_GET
def payslip_file(request, pk, document_id):
    """Ouvre la fiche de salaire d'un employé (Bureau et Direction) ; au journal."""
    user = _employee_user(request, pk)
    payslip = get_object_or_404(documents.payslips_of(user), pk=document_id)
    return documents.opened(payslip, actor=request.user)


@office
@require_http_methods(["GET", "POST"])
def payslip_remove(request, pk, document_id):
    """Retire une fiche de salaire après confirmation : la ligne et le fichier sont effacés."""
    user = _employee_user(request, pk)
    if request.method == "POST":
        if documents.remove_payslip(user, document_id, actor=request.user):
            messages.success(request, "Fiche de salaire retirée : son fichier est effacé.")
        else:
            messages.info(request, "Cette fiche de salaire était déjà retirée.")
        return redirect("staff:payslips", pk=user.pk)
    payslip = get_object_or_404(documents.payslips_of(user), pk=document_id)
    return render(request, "staff/payslip_remove.html", {"person": user, "document": payslip})


@connected
@require_GET
def my_payslips(request):
    """« Mes fiches de salaire » (Profil) : les siennes seulement, en lecture."""
    return render(
        request, "staff/my_payslips.html", {"payslips": documents.payslips_of(request.user)}
    )


@connected
@require_GET
def my_payslip_file(request, document_id):
    """Ouvre une de ses fiches de salaire ; celle d'un autre n'existe pas pour elle (404)."""
    payslip = get_object_or_404(documents.payslips_of(request.user), pk=document_id)
    return documents.opened(payslip, actor=request.user)


# Congés d'un employé ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeaveRow:
    """Un congé : ses jours comptés, tant qu'il attend ce qu'il restera après (E-G2), et le
    travail déjà prévu ces jours-là, avant d'accepter et tant qu'il reste à redonner (recette
    R46-4, D-649)."""

    leave: LeaveRequest
    days: object
    after: tuple[balance.YearAfter, ...] = ()
    busy: tuple[planned.Work, ...] = ()
    # Ses jours année par année, s'il en touche deux (constat R47-2).
    by_year: tuple[tuple[int, object], ...] = ()

    @property
    def counts(self) -> bool:
        return self.leave.kind == LeaveKind.VACANCES

    @property
    def taken(self) -> str:
        """« 5 jours demandés » tant que rien n'est pris, « 5 jours pris sur le solde » une fois
        accepté ; à cheval : « 4 jours en 2026, 5 jours en 2027 » (R46-5, R47-2, D-842)."""
        if not self.counts:
            return "pas pris sur le solde"
        accepted = self.leave.status == LeaveStatus.ACCEPTED
        plural = "s" if self.days >= 2 else ""
        what = "pris sur le solde" if accepted else f"demandé{plural}"
        if len(self.by_year) > 1:
            parts = ", ".join(
                f"{balance.days_label(days)} en {year}" for year, days in self.by_year
            )
            return f"{parts}, {what}"
        return f"{balance.days_label(self.days)} {what}"


def _rows(requests, *, office: bool = False) -> list[LeaveRow]:
    """Demandes et leurs jours comptés ; pour des vacances en attente, le solde avant et après
    (D-426). Jours fermés, jours de travail, droits et congés lus une fois pour toute la liste."""
    requests = list(requests)
    if not requests:
        return []
    first = min(item.start_date for item in requests)
    last = max(item.end_date for item in requests)
    closed = holidays.closed_days(first, last).days
    worked = schedules.half_days({item.employee_id for item in requests}, first, last)
    waiting = {
        item.pk: item
        for item in requests
        if item.status == LeaveStatus.PENDING and item.kind == LeaveKind.VACANCES
    }
    years = [
        year for item in waiting.values() for year in (item.start_date.year, item.end_date.year)
    ]
    found = balance.balances_by_year({item.employee_id for item in waiting.values()}, years)
    # Le travail prévu mène à des pages du bureau : jamais sur « Mes congés » (R46-4).
    busy = _busy(requests) if office else {}
    return [
        LeaveRow(
            item,
            balance.counted_days(
                item.start_date, item.end_date, item.period, closed, worked.works(item.employee_id)
            ),
            tuple(_after(found, item, closed, worked)) if item.pk in waiting else (),
            busy.get(item.pk, ()),
            _by_year(item, closed, worked.works(item.employee_id)),
        )
        for item in requests
    ]


def _by_year(item, closed, works) -> tuple[tuple[int, object], ...]:
    if item.start_date.year == item.end_date.year:
        return ()
    years = range(item.start_date.year, item.end_date.year + 1)
    counted = (
        (
            year,
            balance.counted_days(
                item.start_date, item.end_date, item.period, closed, works, year=year
            ),
        )
        for year in years
    )
    return tuple((year, days) for year, days in counted if days)


def _busy(requests) -> dict[int, tuple[planned.Work, ...]]:
    """Travail déjà prévu pendant chaque demande en attente et chaque congé accepté pas encore
    fini (recette R46-4, D-649) : interventions, rendez-vous et étapes de chantier, lus une fois
    pour toute la liste, à la demi-journée près."""
    today = _today()
    shown = [
        item
        for item in requests
        if item.status == LeaveStatus.PENDING
        or (item.status == LeaveStatus.ACCEPTED and item.end_date >= today)
    ]
    if not shown:
        return {}
    found = planned.planned_work(
        {item.employee_id for item in shown},
        min(item.start_date for item in shown),
        max(item.end_date for item in shown),
    )
    busy = {}
    for item in shown:
        span = Appointment(item.start_date, item.end_date, item.period)
        works = sorted(
            (work for entry in found.get(item.employee_id, ()) if (work := entry.during(span))),
            key=lambda work: work.days[0],
        )
        if works:
            busy[item.pk] = tuple(works)
    return busy


def _after(found, item, closed, worked) -> list[balance.YearAfter]:
    return balance.years_after(
        found,
        item.employee_id,
        item.start_date,
        item.end_date,
        item.period,
        closed,
        worked.works(item.employee_id),
    )


@dataclass(frozen=True)
class LeaveAid:
    """Solde à côté d'un formulaire de congé (décision 14, D-426) : la personne, une ligne par
    année, et les jours choisis dès qu'ils se lisent."""

    person: object = None
    lines: tuple[balance.YearAfter, ...] = ()
    chosen: LeaveRow | None = None


def _leave_aid(person, data) -> LeaveAid:
    """Cette année, la suivante et celles des jours choisis (``data`` : la saisie en cours, même
    incomplète) ; rien n'est enregistré."""
    if person is None:
        return LeaveAid()
    form = LeaveForm(data, own=False)
    form.is_valid()
    values = form.cleaned_data
    this_year = _today().year
    years = {this_year, this_year + 1}
    start, end = values.get("start_date"), values.get("end_date")
    chosen = None
    if start and end and in_range(start) and in_range(end):
        years |= {start.year, end.year}
        chosen = LeaveRequest(
            employee_id=person.pk,
            kind=values.get("kind") or LeaveKind.VACANCES,
            start_date=start,
            end_date=end,
            period=values.get("period") or AppointmentSlot.JOURNEE,
        )
    found = balance.balances_by_year([person.pk], years)
    row, taken = None, {}
    if chosen is not None:
        closed = holidays.closed_days(start, end).days
        worked = schedules.half_days([person.pk], start, end)
        days = balance.counted_days(start, end, chosen.period, closed, worked.works(person.pk))
        row = LeaveRow(chosen, days)
        if row.counts:
            taken = {line.year: line for line in _after(found, chosen, closed, worked)}
    lines = [taken.get(year) or balance.YearAfter(found[person.pk, year]) for year in sorted(years)]
    return LeaveAid(person, tuple(lines), row)


def _entitlement_values(row: LeaveEntitlement | None) -> dict:
    """Droit, report et jours d'avant Fildeau d'un formulaire, sans zéro inutile (« 25 », pas
    « 25,0 »)."""
    if row is None:
        return {}
    return {
        "days": balance.plain(row.days),
        "carryover": balance.plain(row.carryover),
        "taken_before": balance.plain(row.taken_before),
    }


def _entitlement_form(user, year: int, data=None) -> EntitlementForm:
    row = LeaveEntitlement.objects.filter(employee=user, year=year).first()
    initial = {"year": year, "carryover": 0, "taken_before": 0, **_entitlement_values(row)}
    form = EntitlementForm(data, initial=initial)
    form.latest_url = f"{reverse('staff:employee_leave', args=[user.pk])}?annee={year}"
    return form


def _employee_leave_page(request, user, year: int, *, form=None, status=200):
    requests = (
        LeaveRequest.objects.filter(employee=user)
        .filter(
            Q(status=LeaveStatus.PENDING) | Q(start_date__year__lte=year, end_date__year__gte=year)
        )
        .select_related("employee")
        .order_by("-start_date", "-pk")
    )
    direction = _is_direction(request)
    return render(
        request,
        "staff/employee_leave.html",
        {
            "person": user,
            "year": year,
            "balance": balance.balance(user.pk, year),
            "rows": _rows(requests, office=True),
            "direction": direction,
            "entitlement_form": form or (_entitlement_form(user, year) if direction else None),
            "part_time": PART_TIME_RIGHT,
            "today": _today(),
        },
        status=status,
    )


@office
@require_GET
def employee_leave(request, pk):
    """Solde, demandes et congés d'un employé ; décisions et droit annuel pour la Direction."""
    user = _employee_user(request, pk)
    return _employee_leave_page(request, user, year_from(request.GET.get("annee")))


@direction_only
@require_POST
def entitlement(request, pk):
    """Droit annuel et report d'une année (FR-017), au journal."""
    user = locked(request, User.objects.staff(), pk=pk)
    # Comparé au droit enregistré : celui d'une autre Direction n'est pas effacé (R46-13).
    year = year_from(request.POST.get("year"))
    form = _entitlement_form(user, year, request.POST)
    if not form.is_valid():
        return _employee_leave_page(request, user, year, form=form)
    data = form.cleaned_data
    if leave.save_entitlement(
        user,
        data["year"],
        data["days"],
        data["carryover"],
        data["taken_before"] or 0,
        actor=request.user,
    ):
        messages.success(request, f"Droit annuel {data['year']} enregistré.")
    else:
        messages.info(request, "Aucune modification.")
    return redirect(f"{reverse('staff:employee_leave', args=[user.pk])}?annee={data['year']}")


# Le travail prévu se lit sous le congé, avec ses liens, tant qu'il n'est pas déplacé (R28-13).
TO_MOVE = "Du travail est déjà prévu ces jours-là : il est à déplacer, la liste est sous le congé."


def _add_leave(request, user, form):
    """Congé accepté tout de suite par la Direction ; ``None`` si le service le refuse (le motif
    est alors dans le formulaire)."""
    try:
        outcome = leave.add_leave(user, form.cleaned_data, actor=request.user)
    except ValidationError as error:
        for message in error.messages:
            form.add_error(None, message)
        return None
    messages.success(request, f"{_said(outcome.leave, 'enregistré et accepté')}.")
    if outcome.alerts:
        messages.warning(request, TO_MOVE)
    return outcome


def _year_url(name: str, day: date, *args) -> str:
    """La page des congés à l'année du congé (E-G8) : ce qui vient d'être saisi s'y lit."""
    return f"{reverse(name, args=args)}?annee={day.year}"


@direction_only
@require_http_methods(["GET", "POST"])
def leave_add(request, pk):
    """Saisie directe d'un congé accepté (FR-009) : absence au planning pour un intervenant."""
    user = _staff_user(pk, employee=False)
    form = LeaveForm(request.POST or None, own=False)
    if request.method == "POST" and form.is_valid():
        added = _add_leave(request, user, form)
        if added is not None:
            return redirect(_year_url("staff:employee_leave", added.leave.start_date, user.pk))
    consequence = "Le congé est accepté tout de suite"
    if user.is_field_worker:
        consequence += " et s'inscrit au planning"
    context = {
        "person": user,
        "form": form,
        "aid": _leave_aid(user, request.POST or request.GET),
        "cancel_url": reverse("staff:employee_leave", args=[user.pk]),
        "consequence": f"{consequence}.",
    }
    return render(request, "staff/leave_add.html", context)


@direction_only
@require_http_methods(["GET", "POST"])
def leave_new(request):
    """« Saisir un congé » depuis « Congés / Vacances » (E-G8, D-426) : la personne se choisit
    d'abord, son solde se lit à côté."""
    people = _active_staff()
    data = request.POST or request.GET
    chosen = data.get("employee", "")
    person = (
        people.filter(pk=chosen).first()
        if chosen.isascii() and chosen.isdigit() and len(chosen) < 19
        else None
    )
    form = LeaveForForm(request.POST or None, people=people, initial={"employee": person})
    if request.method == "POST" and form.is_valid():
        added = _add_leave(request, form.cleaned_data["employee"], form)
        if added is not None and added.alerts:  # sa page montre le travail à déplacer
            return redirect(
                _year_url("staff:employee_leave", added.leave.start_date, added.leave.employee_id)
            )
        if added is not None:
            return redirect(_year_url("staff:leave", added.leave.start_date))
    context = {
        "form": form,
        "aid": _leave_aid(person, data),
        "cancel_url": reverse("staff:leave"),
        "consequence": "Le congé est accepté tout de suite ; celui d'un intervenant s'inscrit au "
        "planning.",
    }
    return render(request, "staff/leave_add.html", context)


@office
@require_GET
def employee_absences(request, pk):
    """Absences de l'employé au planning, aussi anciennes soient-elles ; « Ajouter » et « Retirer »
    y reviennent (E-G7, D-429)."""
    user = _employee_user(request, pk)
    found = Absence.objects.filter(worker=user, removed_at__isnull=True).select_related("worker")
    page = Paginator(found.order_by("-start_date", "-pk"), ABSENCES_SHOWN).get_page(
        request.GET.get("page")
    )
    listed = with_reasons(page.object_list)
    planned.mark_busy(listed, today=_today())
    context = {
        "person": user,
        "absences": listed,
        "page": page,
        "direction": _is_direction(request),
    }
    return render(request, "staff/employee_absences.html", context)


# Congés / Vacances (bureau) ---------------------------------------------------------------------


# Pages d'un employé où se prend une décision (champ caché « back » des formulaires).
BACK_PAGES = {"employee": "staff:employee_leave", "detail": "staff:detail"}


def _back(request, item: LeaveRequest):
    """Retour après une décision : la fiche de l'employé, sa page des congés à l'année du congé
    (E-G8), sinon « Congés / Vacances »."""
    page = BACK_PAGES.get(request.POST.get("back", ""))
    if page == "staff:employee_leave":
        return redirect(_year_url(page, item.start_date, item.employee_id))
    return redirect(page, pk=item.employee_id) if page else redirect("staff:leave")


def _leave_to_decide(leave_id) -> LeaveRequest:
    """Le congé dont la Direction décide, pour le nommer dans la réponse ; 404 s'il n'existe pas.
    Le service relit la ligne sous verrou : ces valeurs ne servent qu'aux mots et au retour."""
    return get_object_or_404(LeaveRequest.objects.select_related("employee"), pk=leave_id)


def _said(item: LeaveRequest, what: str) -> str:
    """« Congé de Camille Exemple accepté, du 21.12.2026 au 25.12.2026 » : après une décision, la
    demande n'est plus dans la liste, la réponse la nomme."""
    return f"Congé {de(item.employee.display_name)} {what}, {leave.when(item)}"


@office
@require_GET
def leave_overview(request):
    """Demandes à décider, congés à venir et soldes de l'année (FR-009, D-187) ;
    ``?conges=annee`` : tous les congés acceptés de l'année au lieu des deux prochains mois."""
    direction = _is_direction(request)
    today = _today()
    year = year_from(request.GET.get("annee"), today=today)
    whole_year = request.GET.get("conges") == "annee"
    pending = leave.pending()
    upcoming = leave.of_year(year) if whole_year else leave.upcoming(today)
    if not direction:
        pending = pending.filter(employee__in=User.objects.shown_to_office())
        upcoming = upcoming.filter(employee__in=User.objects.shown_to_office())
    people = list(_active_staff())
    closed = balance.year_closed_days(year)
    balances = balance.balances([person.pk for person in people], year, closed=closed)
    return render(
        request,
        "staff/leave_overview.html",
        {
            "direction": direction,
            "year": year,
            "whole_year": whole_year,
            "pending": _rows(pending, office=True),
            "upcoming": _rows(upcoming, office=True),
            "balances": [(person, balances[person.pk]) for person in people],
            "holidays_known": closed.known,
            "today": today,
        },
    )


@dataclass(frozen=True)
class EntitlementLine:
    """Une personne dans « Droits annuels » : sa saisie et ce qu'il lui restait l'an d'avant."""

    person: object
    form: EntitlementLineForm
    previous: balance.Balance


@direction_only
@require_http_methods(["GET", "POST"])
def entitlements(request):
    """« Droits annuels » (E-G8, D-426) : le droit et le report de chaque employé actif, un seul
    « Enregistrer ». Une ligne fausse, et rien n'est enregistré ; chaque changement est au
    journal, comme sur la page d'une personne."""
    posted = request.method == "POST"
    year = year_from(request.POST.get("year") if posted else request.GET.get("annee"))
    people = list(_active_staff())
    ids = [person.pk for person in people]
    if posted:
        # Un second envoi au même instant attend le premier, puis s'y compare (R46-13, D-661).
        list(User.objects.filter(pk__in=ids).order_by("pk").select_for_update())
    rights = {
        row.employee_id: row
        for row in LeaveEntitlement.objects.filter(year=year, employee_id__in=ids)
    }
    previous = balance.balances(ids, year - 1)
    lines = []
    for person in people:
        form = EntitlementLineForm(
            request.POST if posted else None,
            prefix=f"e{person.pk}",
            initial=_entitlement_values(rights.get(person.pk)),
        )
        form.latest_url = f"{reverse('staff:entitlements')}?annee={year}"
        lines.append(EntitlementLine(person, form, previous[person.pk]))
    invalid = [line for line in lines if posted and not line.form.is_valid()]
    if posted and not invalid:
        changed = [
            leave.save_entitlement(
                line.person,
                year,
                line.form.cleaned_data["days"],
                line.form.cleaned_data["carryover"] or 0,
                line.form.cleaned_data["taken_before"] or 0,
                actor=request.user,
            )
            for line in lines
            if line.form.has_changed()
        ]
        count = sum(changed)
        if count:
            people_word = "personnes" if count > 1 else "personne"
            messages.success(request, f"Droits {year} enregistrés pour {count} {people_word}.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect(f"{reverse('staff:leave')}?annee={year}#soldes")
    context = {
        "year": year,
        "previous_year": year - 1,
        "lines": lines,
        "invalid": len(invalid),
        "part_time": PART_TIME_RIGHT,
    }
    return render(request, "staff/entitlements.html", context)


@direction_only
@require_POST
def leave_accept(request, leave_id):
    item = _leave_to_decide(leave_id)
    try:
        outcome = leave.accept(leave_id, actor=request.user)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, f"{_said(item, 'accepté')}.")
        if outcome.alerts:
            messages.warning(request, TO_MOVE)
            return redirect(_year_url("staff:employee_leave", item.start_date, item.employee_id))
    return _back(request, item)


@direction_only
@require_POST
def leave_refuse(request, leave_id):
    item = _leave_to_decide(leave_id)
    form = RefuseForm(request.POST)
    note = form.cleaned_data["note"] if form.is_valid() else ""
    try:
        leave.refuse(leave_id, actor=request.user, note=note)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, f"{_said(item, 'refusé')}.")
    return _back(request, item)


@direction_only
@require_POST
def leave_withdraw(request, leave_id):
    item = _leave_to_decide(leave_id)
    form = RefuseForm(request.POST)  # le même motif facultatif (constat R46-6, D-641)
    note = form.cleaned_data["note"] if form.is_valid() else ""
    try:
        leave.withdraw(leave_id, actor=request.user, note=note)
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, f"{_said(item, 'retiré')} : il a quitté le planning.")
    return _back(request, item)


# Mes congés -----------------------------------------------------------------------------------


@connected
@require_GET
def my_leave(request):
    """« Mes congés » : solde de l'année et demandes de la personne seule (FR-008)."""
    year = year_from(request.GET.get("annee"))
    requests = (
        LeaveRequest.objects.filter(employee=request.user)
        .filter(
            Q(status=LeaveStatus.PENDING) | Q(start_date__year__lte=year, end_date__year__gte=year)
        )
        .order_by("-start_date", "-pk")
    )
    return render(
        request,
        "staff/my_leave.html",
        {
            "year": year,
            "balance": balance.balance(request.user.pk, year),
            # Le travail à déplacer mène à des pages du bureau : seulement pour qui les ouvre.
            "rows": _rows(requests, office=request.user.allows("office")),
            # Absences notées par le bureau (constat R46-7) : les siennes seulement ; celle d'un
            # congé accepté est déjà dans la liste.
            "absences": _noted_absences(request.user, year),
            "today": _today(),
        },
    )


def _noted_absences(user, year: int) -> list[Absence]:
    found = Absence.objects.filter(
        worker=user, removed_at__isnull=True, start_date__year__lte=year, end_date__year__gte=year
    ).select_related("worker")
    rows = with_reasons(found.order_by("-start_date", "-pk"))
    return [row for row in rows if not row.from_leave]


@connected
@require_http_methods(["GET", "POST"])
def my_leave_new(request):
    """Nouvelle demande pour soi (FR-007) : en attente de la Direction. La Direction saisit son
    propre congé, accepté tout de suite comme sur la fiche d'un employé (FR-009, E-F9, D-394)."""
    direct = request.user.allows("direction")
    form = LeaveForm(request.POST or None, own=True)
    if request.method == "POST" and form.is_valid():
        try:
            if direct:
                leave.check_worked(request.user, form.cleaned_data)
                outcome = leave.add_leave(request.user, form.cleaned_data, actor=request.user)
            else:
                leave.request_leave(form.cleaned_data, actor=request.user)
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
        else:
            if direct:
                messages.success(request, "Congé enregistré et accepté.")
                if outcome.alerts:
                    messages.warning(request, TO_MOVE)
            else:
                messages.success(
                    request, "Demande envoyée : elle attend la décision de la Direction."
                )
            return redirect(_year_url("staff:my_leave", form.cleaned_data["start_date"]))
    context = {
        "form": form,
        "direct": direct,
        "aid": _leave_aid(request.user, request.POST or request.GET),
        "cancel_url": reverse("staff:my_leave"),
        "consequence": "Le congé est accepté tout de suite ; des vacances sont déduites de votre "
        "solde."
        if direct
        else "La Direction accepte ou refuse la demande ; vous pouvez l'annuler tant qu'elle "
        "attend.",
    }
    return render(request, "staff/my_leave_new.html", context)


@connected
@require_POST
def my_leave_cancel(request, leave_id):
    """Annule sa demande en attente ; la demande d'un autre n'existe pas pour lui (404)."""
    try:
        leave.cancel(leave_id, actor=request.user)
    except LeaveRequest.DoesNotExist:
        raise Http404 from None
    except ValidationError as error:
        for message in error.messages:
            messages.error(request, message)
    else:
        messages.success(request, "Demande annulée.")
    return redirect("staff:my_leave")


# Jours fériés et fermetures ----------------------------------------------------------------------


def _holidays_form(data, staff_settings, year):
    """Le canton et ses jours fériés de cette année, tels qu'enregistrés ; une saisie s'y compare
    (D-661)."""
    canton, worked = staff_settings.canton, set(staff_settings.worked_holidays or ())
    shown = [holiday.code for _, holiday in holidays.year_list(canton, year)]
    observed = [code for code in shown if code not in worked]
    initial = {"canton": canton, "observed": observed}
    return HolidaySettingsForm(data, canton=canton, year=year, initial=initial)


def _holidays_page(request, *, form=None, closure_form=None, status=200):
    staff_settings = holidays.current_settings()
    year = year_from(request.GET.get("annee"))
    if form is None:
        form = _holidays_form(None, staff_settings, year)
    closures = list(
        Closure.objects.filter(end_date__gte=date(year, 1, 1)).order_by("start_date", "pk")
    )
    planned.mark_closures(closures, today=_today())
    return render(
        request,
        "staff/holidays.html",
        {
            "year": year,
            "canton": staff_settings.canton,
            "canton_name": holidays.CANTONS.get(staff_settings.canton, ("", ()))[0],
            "form": form,
            "closure_form": closure_form or ClosureForm(),
            "closures": closures,
        },
        status=status,
    )


@direction_only
@require_http_methods(["GET", "POST"])
def holidays_settings(request):
    """« Jours fériés et fermetures » (Paramètres, FR-013, FR-014)."""
    if request.method == "GET":
        return _holidays_page(request)
    year = year_from(request.GET.get("annee"))
    form = _holidays_form(request.POST, locked_row(request, StaffSettings), year)
    if not form.is_valid():
        return _holidays_page(request, form=form)
    try:
        changed = holidays.save_settings(
            canton=form.cleaned_data["canton"],
            observed=form.cleaned_data["observed"],
            shown=[code for code, _ in form.fields["observed"].choices],
            actor=request.user,
        )
    except ValidationError as error:  # un canton choisi ne s'efface pas (I-11)
        form.add_error(None, error)
        return _holidays_page(request, form=form)
    if changed == "canton":
        messages.success(request, "Canton enregistré\u00a0: vérifiez la liste de ses jours fériés.")
    elif changed:
        messages.success(request, "Jours fériés enregistrés.")
    else:
        messages.info(request, "Aucune modification.")
    return redirect(f"{reverse('staff:holidays')}?annee={year}")


@direction_only
@require_POST
def closure_add(request):
    form = ClosureForm(request.POST)
    if not form.is_valid():
        return _holidays_page(request, closure_form=form)
    data = form.cleaned_data
    holidays.add_closure(
        start_date=data["start_date"],
        end_date=data["end_date"],
        label=" ".join(data["label"].split()),
        actor=request.user,
    )
    messages.success(
        request, "Fermeture ajoutée\u00a0: ces jours sont «\u00a0Fermé\u00a0» au planning."
    )
    # Sur la liste : elle dit le travail déjà prévu ces jours-là (constat R28-1).
    return redirect(f"{reverse('staff:holidays')}?annee={data['start_date'].year}#fermetures")


@direction_only
@require_POST
def closure_remove(request, closure_id):
    if holidays.remove_closure(closure_id, actor=request.user):
        messages.success(request, "Fermeture retirée.")
    else:
        messages.info(request, "Cette fermeture était déjà retirée.")
    return redirect("staff:holidays")


# Jours de travail (lot F6, spec 015, FR-030, D-268) ---------------------------------------------


@direction_only
@require_http_methods(["GET", "POST"])
def schedule(request, pk):
    """Jours de travail d'une personne à partir d'une date ; l'historique reste, au journal.
    Verrouillé pour un envoi : une correction n'efface plus celle d'une autre Direction (R46-13)."""
    user = locked(request, User.objects.staff(), pk=pk)
    today = _today()
    form = WorkScheduleForm(
        request.POST or None,
        initial={"valid_from": today, **schedules.values_of(schedules.in_force(user, today))},
    )
    if request.method == "POST" and form.is_valid():
        valid_from = form.cleaned_data["valid_from"]
        if schedules.save_schedule(
            user, valid_from=valid_from, values=form.values(), actor=request.user
        ):
            messages.success(
                request, f"Jours de travail enregistrés à partir du {valid_from:%d.%m.%Y}."
            )
        else:
            messages.info(request, "Aucune modification.")
        return redirect("staff:schedule", pk=user.pk)
    opened = schedules.opened_fields()
    rows = [
        (row, schedules.shown_summary(schedules.values_of(row), opened))
        for row in schedules.history(user)
    ]
    return render(request, "staff/schedule.html", {"person": user, "form": form, "rows": rows})


@direction_only
@require_GET
def start_step(request, key):
    """Un point de « À faire pour démarrer » (D-721) : l'écran à remplir, et la session retient que
    l'on vient de la liste, pour y revenir après l'enregistrement."""
    step = getting_started.step_called(key)
    if step is None:
        raise Http404
    request.session[getting_started.FROM_LIST] = True
    return redirect(step.url)


@direction_only
@require_http_methods(["GET", "POST"])
def retention(request):
    """« Conservation », onglet de Paramètres (FR-019, FR-032, D-428) : la durée après laquelle
    absences, congés et documents d'un employé parti sont effacés la nuit. Une durée qui efface
    quelque chose pose d'abord la question, avec les nombres de la nuit ; elle la repose si
    ces nombres ont changé avant la réponse (D-711)."""
    saved = locked_row(request, StaffSettings).retention_years
    form = RetentionForm(request.POST or None, initial={"retention_years": saved})
    if request.method == "POST" and form.is_valid():
        years, confirmed = form.cleaned_data["retention_years"], form.cleaned_data["confirmed"]
        going = purge.coming(years)
        if years != saved and going.by_age and confirmed != going.code:
            context = {"form": form, "years": years, "going": going, "again": confirmed}
            return render(request, "staff/retention_confirm.html", context)
        if purge.save_retention(years, actor=request.user):
            messages.success(request, "Durée de conservation enregistrée.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("staff:retention")
    context = {"form": form, "tonight": purge.coming(saved), "last": purge.last_erasure()}
    return render(request, "staff/retention.html", context)
