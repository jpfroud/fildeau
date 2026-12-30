"""Écrans du bureau : « Nouvelle demande », « Demandes », fiche et correction (US2).

Réservés au Bureau et à la Direction (FR-005) ; chaque lecture passe par
``interventions_visible_to`` (droits par objet).
"""

import re
from dataclasses import dataclass
from datetime import time

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import back
from apps.core.models import AuditEntry
from apps.core.policies import access_policy
from apps.directory.models import COMMON_PLACES, Building, Location, Person, Requester
from apps.directory.search import current_places
from apps.directory.services import current_occupants, record_occupant

from . import (
    attachments,
    creation,
    day_hours,
    extensions,
    fieldwork,
    occupants,
    overdue,
    planning,
    planning_person,
    services,
    tracking,
    visits,
)
from .access import interventions_visible_to, worker_note
from .counted import billable
from .forms import AttachmentForm, LaterWorkOrderForm, RequestForm, RequestUpdateForm
from .forms_planning import NewAppointmentForm, prefill
from .models import Assignment, ContactRole, Status, duration_label
from .planning import name_order
from .services import PLANNABLE

office = access_policy("office")

PAGE_SIZE = 50
URGENT_FIRST = tracking.URGENT_FIRST  # avec les listes depuis le lot F15


def visible_intervention(request, number):
    queryset = interventions_visible_to(request.user).select_related(
        "requester",
        "invoice_recipient",
        "location__building__managing_agency",
        "location__building__concierge",
        "onsite_contact",
        "created_by",
    )
    queryset = queryset.prefetch_related("more_contacts__person")
    return get_object_or_404(queryset, number=number)


TO_PLAN = "Retour à « À planifier »"


# Sous « Description », toujours : ni prix ni nom de régie à cet endroit (recette, R04-2, D-743).
DESCRIPTION_READ = "Le technicien lit ce texte."


def request_form_page(request, form, *, template="interventions/request_form.html", **context):
    """Formulaire d'une demande (FR-021) ; aussi celui d'un bon reçu, prérempli (spec 009, R3).

    Le gabarit d'un bon étend celui des demandes par deux blocs neutres (``form_intro``,
    ``work_order_field``) : ce gabarit-ci ne connaît pas l'app des bons.
    """
    form.fields["description"].help_text = DESCRIPTION_READ
    context |= {"form": form, "pickers": form.pickers(), "common_places": COMMON_PLACES}
    return render(request, template, context)


def with_workers(queryset):
    """Intervenants affectés, dans l'ordre alphabétique, lus en une requête."""
    workers = Assignment.objects.select_related("worker").order_by(
        "worker__last_name", "worker__first_name", "worker__username"
    )
    return queryset.prefetch_related(Prefetch("assignments", queryset=workers))


@office
@require_GET
@back.remembered("Retour à « À planifier »")
def intervention_list(request):
    """Onglet « À planifier » de « Bons régie / Demandes » (décision 27, D-144) : les
    interventions pas encore planifiées, urgentes d'abord, puis les entretiens en retard (D-780),
    puis les plus anciennes (FR-030, D-021, US3-1) ; les autres sont dans « Suivi ». Le contact
    sur place et ses intervenants sont lus avec la liste."""
    interventions = with_workers(
        interventions_visible_to(request.user)
        .filter(status=Status.A_PLANIFIER)
        .select_related("requester", "location__building", "onsite_contact")
        .prefetch_related("more_contacts__person")
        .order_by(URGENT_FIRST, overdue.late_visits_first(), "created_at", "pk")
    )
    interventions, text = tracking.searched(interventions, request.GET)
    page = Paginator(interventions, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "page": page,
        # Urgence ouverte à côté de l'état (N-G10) : lue une fois pour la page.
        "urgent_states": extensions.urgent_states(page.object_list),
        **tracking.search_context(text),
    }
    return render(request, "interventions/list.html", context)


# Depuis la fiche d'une régie, d'un immeuble, d'un logement (C-G7, D-597) ou d'une personne
# (R09-6) : la page de saisie reçoit la régie, l'adresse ou le contact. Seul un objet trouvé est
# repris, comme pour le rendez-vous (TM-097) ; le formulaire contrôle chaque choix à l'envoi.
SHEET_REQUESTER, SHEET_BUILDING, SHEET_PLACE = "demandeur", "immeuble", "logement"
SHEET_CONTACT = "contact"  # « personne » est déjà l'intervenant choisi au planning (FR-013)


def _sheet_id(query, name: str) -> int | None:
    value = query.get(name, "")
    return int(value) if re.fullmatch(r"[0-9]{1,9}", value) else None


def from_sheet(query) -> dict:
    """Régie, immeuble, logement et son immeuble, ou contact, d'après l'adresse de la page."""
    initial: dict = {}
    pk = _sheet_id(query, SHEET_REQUESTER)
    if pk and Requester.objects.filter(pk=pk).exists():
        initial["requester_id"] = pk
    if pk := _sheet_id(query, SHEET_PLACE):
        building = Location.objects.filter(pk=pk).values_list("building_id", flat=True).first()
        if building:
            initial |= {"location_id": pk, "building_id": building}
            # L'occupant du jour vient avec son logement, comme par l'adresse (constat R09-7).
            if living := current_occupants([pk]).get(pk):
                initial["contact_id"] = living.person_id
    elif (pk := _sheet_id(query, SHEET_BUILDING)) and Building.objects.filter(pk=pk).exists():
        initial["building_id"] = pk
    elif pk := _sheet_id(query, SHEET_CONTACT):
        initial |= _from_contact(pk)
    return initial


def _from_contact(pk: int) -> dict:
    """La personne, contact sur place : dans le logement qu'elle habite, ou dans l'immeuble dont
    elle est le concierge s'il n'y en a qu'un."""
    person = Person.objects.filter(pk=pk).first()
    if person is None:
        return {}
    if home := current_places([person]).get(pk):
        return {"contact_id": pk, "location_id": home.pk, "building_id": home.building_id}
    buildings = list(person.concierge_of.values_list("pk", flat=True)[:2])
    if not buildings:
        return {"contact_id": pk}
    only = {"building_id": buildings[0]} if len(buildings) == 1 else {}
    return {"contact_id": pk, "contact_role": ContactRole.CONCIERGE, **only}


@office
@require_http_methods(["GET", "POST"])
def create(request):
    """Nouvelle intervention, avec son rendez-vous si on le donne (spéc. 023) : un seul envoi,
    toujours par ``creation.create_and_plan`` (revue technique R3)."""
    sheet = from_sheet(request.GET) if request.method == "GET" else {}
    form = RequestForm(request.POST or None, initial=RequestForm.INITIAL | sheet)
    files = AttachmentForm(request.POST or None, request.FILES or None, formats_above=True)
    # Depuis le planning, l'adresse préremplit la partie « Rendez-vous » (FR-013, lot L4b).
    initial = prefill(request.GET) if request.method == "GET" else {}
    meeting = NewAppointmentForm(request.POST or None, initial=initial)
    # Les trois formulaires sont contrôlés : toutes les erreurs s'affichent en une fois.
    if request.method == "POST" and all([form.is_valid(), files.is_valid(), meeting.is_valid()]):
        chosen = meeting.cleaned_data
        try:
            created = creation.create_and_plan(
                form.cleaned_data,
                actor=request.user,
                token=chosen["token"],
                appointment=chosen["appointment"],
                workers=meeting.chosen_workers(),
                counted=chosen["counted"],
                done=chosen["already_done"],
            )
        except creation.FormUsedError as error:
            form.add_error(None, error)
        except ValidationError as error:
            meeting.add_error(None, error)
        else:
            # Un envoi rejoué ouvre la première intervention, sans rajouter ses fichiers.
            added = (
                []
                if created.replayed
                else attachments.add_all(
                    created.intervention,
                    files.cleaned_data["files"],
                    actor=request.user,
                    shown=files.cleaned_data["shown"],
                    has_prices=files.cleaned_data["has_prices"],
                )
            )
            # Notée depuis le planning : on y revient, à la même semaine ou au même jour, avec un
            # lien vers la fiche (recette R25-4, D-830) ; « déjà fait » garde sa fiche.
            planning_url = back.came_from(request, *planning_person.VIEWS)
            to_planning = bool(planning_url) and created.outcome != creation.DONE
            _report_created(request, created, len(added), linked=to_planning)
            if to_planning:
                return redirect(planning_url)
            target = reverse("interventions:detail", kwargs={"number": created.intervention.number})
            # Travail déjà fait : ses heures ne sont pas créées (D-461) ; la fiche propose de les
            # ajouter (cahier de recette, V3).
            if created.outcome == creation.DONE:
                target += "?fait=1"
            return redirect(target)
    back_url, back_label = back.back_to(request, reverse("interventions:list"), TO_PLAN)
    return request_form_page(
        request,
        form,
        attachment_form=files,
        appointment_form=meeting,
        title="Nouvelle intervention",
        back_url=back_url,
        back_label=back_label,
    )


def _and_list(names: list[str]) -> str:
    """« A », « A et B », « A, B et C »."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]


def _report_created(request, created, attached: int, *, linked: bool = False) -> None:
    """Ce qui a été fait (FR-014), puis une alerte par chevauchement et par absence ; ``linked`` :
    le numéro mène à la fiche (retour au planning)."""
    job = created.intervention
    name = job.number
    if linked:
        sheet = reverse("interventions:detail", kwargs={"number": job.number})
        name = format_html('<a href="{}">{}</a>', sheet, job.number)
    files = ""
    if attached and created.outcome != creation.SAVED:
        plural = "s" if attached > 1 else ""
        files = f" {attached} pièce{plural} jointe{plural} ajoutée{plural}."
    if created.outcome == creation.PLANNED:
        workers = sorted(
            (a.worker for a in job.assignments.select_related("worker")), key=name_order
        )
        names = _and_list([worker.display_name for worker in workers])
        messages.success(
            request,
            format_html(
                "Intervention {} enregistrée et planifiée : {}, avec {}.{}",
                name,
                job.appointment.label(),
                names,
                files,
            ),
        )
    elif created.outcome == creation.TO_PLAN:
        missing = "un intervenant" if job.appointment else "la date"
        messages.info(
            request,
            format_html(
                "Intervention {} enregistrée : elle reste à planifier, il manque {}.{}",
                name,
                missing,
                files,
            ),
        )
    elif created.outcome == creation.DONE:
        messages.success(
            request,
            f"Intervention {job.number} enregistrée et terminée : elle est dans "
            f"« À facturer ».{files}",
        )
    else:
        messages.success(
            request,
            format_html("Intervention {} enregistrée{}.", name, with_attachments(attached)),
        )
    for conflict in created.conflicts:
        messages.warning(request, conflict.message())
    for alert in created.absences:
        messages.warning(request, alert)


def _filed(request, intervention) -> dict:
    """Fichiers rangés par les apps du dessus et leurs gestes (``extensions.file_tiles``)."""
    tiles = extensions.file_tiles(request, intervention)
    return {
        "filed_shown": bool(tiles),
        "filed_tiles": [tile for tile in tiles if not tile.is_action],
        "filed_actions": [tile for tile in tiles if tile.is_action],
    }


def with_attachments(count: int) -> str:
    if count == 0:
        return ""
    return f", avec {count} pièce{'s' if count > 1 else ''} jointe{'s' if count > 1 else ''}"


def _hours_prompt(request, intervention):
    """Après « Travail déjà fait » (D-461), aucune heure n'est créée au nom des intervenants :
    la fiche le dit et propose de les ajouter, tant qu'aucune n'est saisie (cahier de recette,
    V3). ``?fait=1`` vient de l'enregistrement."""
    if request.GET.get("fait") != "1" or intervention.status != Status.TERMINEE:
        return None
    if intervention.time_entries.filter(removed_at__isnull=True).exists():
        return None
    workers = sorted(
        (a.worker for a in intervention.assignments.select_related("worker")), key=name_order
    )
    if not workers:
        return None
    names = _and_list([worker.display_name for worker in workers])
    return {"names": names, "several": len(workers) > 1}


def _nobody_to_call(request, intervention) -> bool:
    """Ni contact sur place ni concierge : le technicien ne saura pas chez qui il va (R05-6, D-735).
    Dit sur la fiche tant que le travail reste à faire, et une fois, à l'enregistrement, pour un
    travail déjà fait ; jamais pour un entretien, créé par son échéance."""
    if intervention.contacts or intervention.location.building.concierge_id:
        return False
    if intervention.is_maintenance:
        return False
    just_done = request.GET.get("fait") == "1" and intervention.status == Status.TERMINEE
    return intervention.status in PLANNABLE or just_done


def _taken_over(intervention) -> AuditEntry | None:
    """L'entrée « Importée » d'une intervention reprise d'Excel (R56-14, D-823) : « Reçue le … à
    00:00 » serait une heure que personne n'a notée. Une demande reçue à une autre heure que minuit
    ne lit rien : l'import date la sienne du début du jour (D-476)."""
    if timezone.localtime(intervention.created_at).time() != time.min:
        return None
    return AuditEntry.objects.filter(
        action="intervention.import",
        object_type="intervention",
        object_id=str(intervention.pk),
    ).first()


def detail_page(request, intervention, *, add_form=None, moved_form=None):
    """Fiche d'une demande, avec ses pièces jointes et le formulaire d'ajout."""
    boxes = extensions.detail_boxes(request, intervention)
    context = {
        "intervention": intervention,
        "taken_over": _taken_over(intervention),
        # Un appel ne remplace jamais l'occupant (D-024) : le bureau répond ici (D-782).
        **occupants.question(intervention, moved_form),
        "nobody_to_call": _nobody_to_call(request, intervention),
        "attachments": intervention.attachments.select_related("uploaded_by", "removed_by"),
        "add_form": add_form or LaterWorkOrderForm(),
        "workers": [
            (assignment.worker, worker_note(assignment.worker))
            for assignment in intervention.assignments.select_related("worker").order_by(
                "worker__last_name", "worker__first_name", "worker__username"
            )
        ],
        "plannable": intervention.status in PLANNABLE,
        # Intervenant absent pendant le rendez-vous (recette R46-3, D-626) : dit sous son nom.
        "away_workers": planning.away_from(intervention),
        "hours_prompt": _hours_prompt(request, intervention),
        # Commande arrivée par un e-mail sans pièce jointe (R06-7, D-778) : aucun bon à attendre.
        "email_order": extensions.email_order(intervention),
        # Spec 004 : encadré « Urgence » (état, renvoi, retrait, « Envoyer en urgence »).
        "detail_boxes": boxes,
        # Urgente pas encore planifiée : la carte « Urgence » en tête, « Planifier » en second
        # (constat R16-3).
        "urgent_first": bool(boxes)
        and intervention.is_urgent
        and intervention.status == Status.A_PLANIFIER,
        # Documents rangés (lot F8) sous « Pièces jointes », avec « Ajouter un document ».
        **_filed(request, intervention),
        "label_choices": list(attachments.LABELS.items()),
        **fieldwork_summary(intervention),
        **visits_section(intervention),
    }
    # « ‹ » : la page d'où l'on vient, filtres compris (N-G10).
    context["back_url"], context["back_label"] = back.back_to(
        request, reverse("interventions:list"), TO_PLAN
    )
    return render(request, "interventions/detail.html", context)


@dataclass(frozen=True)
class VisitRow:
    """Un passage sur la fiche du bureau : le passage, son récapitulatif relu, sa marque."""

    visit: object
    summary: object  # ``visits.Summary``, ou None pour une version inconnue (R8)
    correction: object  # ``visits.Correction``, ou None


def visits_section(intervention) -> dict:
    """Passages et signatures (F1, FR-025, FR-016) : au plus trois requêtes, quel que soit le
    nombre de passages (revue T10). Les images se chargent à part (``visit_signature``)."""
    found = list(intervention.visits.select_related("recorded_by"))
    marks = visits.corrections(intervention) if found else {}
    rows = []
    for visit in found:
        try:
            summary = visits.Summary.from_json(visit.summary)
        except ValueError:
            summary = None
        rows.append(VisitRow(visit, summary, marks.get(visit.pk)))
    return {
        "visit_rows": rows,
        # Marques « Ajouté après la signature » des lignes et des photos (FR-016, D-809).
        "last_visit": found[-1] if found else None,
        "after": visits.after(found[-1] if found else None),
        "report_changed_after": visits.report_changed_after(
            found[-1] if found else None, intervention.report
        ),
    }


def fieldwork_summary(intervention) -> dict:
    """Saisies du terrain sur la fiche du bureau (US4-10) : heures et totaux, matériel.

    Les heures d'un intervenant retiré ou désactivé restent, à son nom (D-033, D-043).
    """
    entries = list(
        intervention.time_entries.filter(removed_at__isnull=True).select_related(
            "worker", "entered_by"
        )
    )
    totals: dict[int, list] = {}
    for entry in entries:
        totals.setdefault(entry.worker_id, [entry.worker, 0])[1] += entry.minutes
    return {
        "hours": entries,
        # Une ligne par jour et par personne, comme le PDF (recette R14-4, D-764).
        "hour_days": day_hours.from_entries(entries, name_order),
        # Lot F6 : heures facturables, dépassement (FR-019, FR-020) et chronomètre (FR-024).
        "billable": billable(entries, intervention.counted_minutes),
        "timer": fieldwork.running_timer(intervention),
        "hour_totals": [
            (worker, duration_label(minutes))
            for worker, minutes in sorted(totals.values(), key=lambda row: name_order(row[0]))
        ],
        "hours_total": duration_label(sum(entry.minutes for entry in entries)) if entries else "",
        "material": intervention.material_lines.filter(removed_at__isnull=True).select_related(
            "added_by"
        ),
    }


@office
@require_GET
def detail(request, number):
    return detail_page(request, visible_intervention(request, number))


@office
@require_POST
def occupant(request, number):
    """« … y habite maintenant » ou « Laisser » (R09-1, R09-3, D-782)."""
    intervention = visible_intervention(request, number)
    sheet = redirect("interventions:detail", number=intervention.number)
    noted, contact = occupants.still_noted(intervention), occupants.living_contact(intervention)
    if noted is None or request.POST.get("vu") != occupants.seen(intervention, noted):
        messages.info(request, occupants.CHANGED)
        return sheet
    if request.POST.get("reponse") == "laisser":
        occupants.leave(intervention, noted, actor=request.user)
        messages.info(request, f"Le répertoire garde {noted.person.name} dans ce logement.")
        return sheet
    form = occupants.MovedInForm(request.POST, location=intervention.location)
    if form.is_valid():
        day = form.cleaned_data["start_date"]
        try:
            record_occupant(
                location=intervention.location, person=contact, start_date=day, actor=request.user
            )
        except ValidationError as error:  # un autre occupant enregistré au même instant
            form.add_error("start_date", error)
        else:
            messages.success(
                request,
                f"Occupant enregistré : {contact.name}, depuis le {day:%d.%m.%Y}. "
                f"{noted.person.name} reste dans l'historique du logement.",
            )
            return sheet
    return detail_page(request, intervention, moved_form=form)


@office
@require_http_methods(["GET", "POST"])
def update(request, number):
    intervention = visible_intervention(request, number)
    form = RequestUpdateForm(
        request.POST or None, initial=RequestUpdateForm.initial_for(intervention)
    )
    if request.method == "POST" and form.is_valid():
        try:
            changed = services.update_request(
                intervention,
                form.cleaned_data,
                version=form.cleaned_data["version"],
                actor=request.user,
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if changed:
                messages.success(request, f"Intervention {intervention.number} enregistrée.")
            else:
                messages.info(request, "Aucune modification.")
            return redirect("interventions:detail", number=intervention.number)
    return request_form_page(
        request,
        form,
        title=f"Modifier l'intervention {intervention.number}",
        intervention=intervention,
    )
