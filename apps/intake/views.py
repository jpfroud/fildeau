"""Écrans des bons reçus : liste, dépôt, fiche, traitement et état de la relève (spec 009).

Réservés au bureau (Direction et Bureau, FR-029) ; « Paramètres », « Bons régie » à la
Direction. Chaque action passe par ``services`` : un bon déjà traité n'est jamais changé.
"""

import re
import time
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.middleware import content_security_policy
from apps.core.policies import access_policy
from apps.core.seen import locked
from apps.directory import pickers
from apps.interventions import tracking
from apps.interventions.access import interventions_visible_to
from apps.interventions.forms import RequestForm
from apps.interventions.models import Priority
from apps.interventions.views import request_form_page

from . import homes, offered, proposals, rows, second, services, titles
from .already import already, of_an_older_request
from .body import KEPT
from .candidates import candidates, nearby
from .forms import REPLACE, AttachForm, ContactForm, DismissForm, OtherDocumentsForm, UploadForm
from .models import (
    MAILBOX_DOWN,
    MAILBOX_OFF,
    MailboxProblem,
    MailboxState,
    OrderStatus,
    ReceivedOrder,
    Source,
)
from .people import same_name
from .search import ALL, searched

office = access_policy("office")
direction = access_policy("direction")

PAGE_SIZE = 50
# Budget de lecture des PDF d'un dépôt, attente du tour comprise (R2) : au-delà, les PDF
# restants sont reçus sans être lus.
UPLOAD_READING = 20.0
BANNER_AFTER = timedelta(hours=1)

TO_PROCESS, PROCESSED, DISMISSED = "a-traiter", "traites", "sans-suite"
STATES = {
    TO_PROCESS: ("À traiter", (OrderStatus.A_TRAITER,)),
    PROCESSED: ("Traités", (OrderStatus.DEMANDE, OrderStatus.RATTACHE)),
    DISMISSED: ("Sans suite", (OrderStatus.SANS_SUITE,)),
}
# Ce que le bureau peut faire, en mots simples, pour chaque panne (FR-025).
ADVICE = {
    MailboxProblem.AUTH: "Le mot de passe de la boîte a peut-être changé : la personne qui gère "
    "Fildeau l'enregistre à nouveau sur le serveur (« fildeau intake-setup »).",
    MailboxProblem.CONNECTION: "Le serveur de la boîte ne répond pas. Si cela dure, prévenez la "
    "personne qui gère Fildeau.",
    MailboxProblem.CERTIFICATE: "Le serveur de la boîte présente un certificat non valable : "
    "aucun e-mail n'est relevé tant que ce n'est pas réglé. Prévenez la personne qui gère "
    "Fildeau.",
    MailboxProblem.LIMIT: "Plus de 300 e-mails sont arrivés aujourd'hui : la relève reprend "
    "demain. Vérifiez que la boîte des bons ne reçoit pas de publicités.",
    MailboxProblem.OTHER: "Erreur inattendue pendant la relève. Si elle dure, prévenez la "
    "personne qui gère Fildeau.",
}
STOPPED = (
    "La relève ne tourne plus sur le serveur depuis plus de 20 minutes. Prévenez la personne "
    "qui gère Fildeau."
)


def _orders():
    """Les bons ; une photo reçue avec l'un d'eux n'a pas de page à elle (R03-2)."""
    return ReceivedOrder.objects.orders().select_related(
        "proposed_requester", "proposed_building", "intervention", "uploaded_by", "processed_by"
    )


def _state():
    return MailboxState.objects.filter(id=1).first()


def _banner(now):
    """Bandeau de « Bons reçus » : relève en panne depuis plus d'une heure (FR-026)."""
    state = _state()
    if state is None:
        return None
    since = state.down_since(now)
    if since is None or since > now - BANNER_AFTER:
        return None
    return {"since": since, "advice": ADVICE.get(state.problem, STOPPED)}


def _list_query(search: str, number) -> str:
    """« ?q=…&page=2 » de la liste « À traiter », vide à sa première page : la suppression d'un bon
    ramène à la même liste (D-867)."""
    kept = {"q": search} if search else {}
    if re.fullmatch(r"[1-9][0-9]{0,5}", str(number)) and str(number) != "1":
        kept["page"] = number
    return f"?{urlencode(kept)}" if kept else ""


@office
@require_GET
def inbox(request):
    """Bons à traiter, les urgents puis les plus anciens d'abord ; « Traités » et « Sans suite »
    (FR-014)."""
    state = request.GET.get("etat") or TO_PROCESS
    if state not in STATES and state != ALL:
        state = TO_PROCESS
    # La liste ne montre pas le texte de l'e-mail : il reste en base (revue technique R3).
    listed = _orders().defer("message_text")
    if state == ALL:
        # Tous les bons, les plus récents d'abord : la liste du « Voir tout » de la recherche
        # globale (lot F8), sans onglet à elle.
        orders = listed.with_duplicates().order_by("-received_at", "-pk")
    elif state == TO_PROCESS:
        orders = listed.filter(status__in=STATES[state][1]).with_duplicates()
        # « Urgent » écrit sur le bon : en tête (R01-6, D-753).
        orders = orders.order_by("-urgent", "received_at", "pk")
    else:
        orders = listed.filter(status__in=STATES[state][1]).with_duplicates()
        orders = orders.order_by("-processed_at", "-pk")
    # Même règle que le groupe « Bons reçus » de la recherche globale (lot F8, R5).
    search = (request.GET.get("q") or "").strip()[:100]
    orders = searched(orders, search)
    page = Paginator(orders, PAGE_SIZE).get_page(request.GET.get("page"))
    page.object_list = rows.prepared(list(page.object_list))
    counts = ReceivedOrder.objects.orders().aggregate(
        **{
            key.replace("-", "_"): Count("pk", filter=Q(status__in=statuses))
            for key, (_, statuses) in STATES.items()
        }
    )
    filters = [
        (key, label, counts[key.replace("-", "_")], key == state)
        for key, (label, _) in STATES.items()
    ]
    query = {"etat": state} if state != TO_PROCESS else {}
    if search:
        query["q"] = search
    context = {
        "page": page,
        "state": state,
        "filters": filters,
        "search": search,
        "query": urlencode(query),
        "delete_query": _list_query(search, page.number),
        "banner": _banner(timezone.now()),
        # A-G22 (D-394) : la boîte des bons n'est citée que si sa relève est activée.
        "box_on": MailboxState.objects.filter(id=1, enabled=True).exists(),
    }
    return render(request, "intake/inbox.html", context)


@office
@require_http_methods(["GET", "POST"])
def upload(request):
    """Dépôt d'un ou plusieurs bons, au bureau ou au téléphone (FR-001, FR-027)."""
    sent = request.method == "POST"
    form = UploadForm(request.POST if sent else None, request.FILES if sent else None)
    if sent and form.is_valid():
        deadline = time.monotonic() + UPLOAD_READING
        prepared = []
        for uploaded in form.cleaned_data["bons"]:
            try:
                prepared.append(services.prepare(uploaded, read_deadline=deadline))
            except ValidationError as error:
                form.add_error("bons", error)
        if not form.errors:
            orders = services.store(prepared, source=Source.DEPOT, actor=request.user)
            services.announce(orders, request.user)  # le reste du bureau, après la validation
            if len(orders) == 1:
                messages.success(request, "Bon déposé : il est à traiter.")
                return redirect("intake:detail", pk=orders[0].pk)
            messages.success(request, f"{len(orders)} bons déposés : ils sont à traiter.")
            return redirect("intake:inbox")
    return render(request, "intake/upload.html", {"form": form})


@office
@require_GET
def detail(request, pk):
    """Fichier, provenance, propositions, doublon et actions possibles (FR-015)."""
    return _detail_page(request, pk)


def _detail_page(request, pk, contact_form=None):
    order = get_object_or_404(_orders().with_duplicates(), pk=pk)
    proposals.recognise(order)
    duplicate = None
    if order.duplicate_of_id:
        duplicate = ReceivedOrder.objects.filter(pk=order.duplicate_of_id).first()
    joined = services.joined_attachment(order)
    context = {
        "order": order,
        "duplicate": duplicate,
        "already": already(order, interventions_visible_to(request.user)),
        "joined": joined,
        "effects": services.detach_effects(order) if joined else [],
        "offers": offered.offers(order) if order.is_open else [],
        "nearby": nearby(request.user, order),
        "together": order.from_same_email(),
        "contact_form": contact_form or ContactForm(order=order),
    }
    return render(request, "intake/detail.html", context)


@office
@require_http_methods(["GET", "POST"])
def contact(request, pk):
    """« Contact avec le client » (D-870) : enregistré quel que soit l'état du bon ; refusé, la
    fiche revient avec la saisie. L'adresse ouverte seule (page rechargée) mène à la fiche."""
    here = reverse("intake:detail", args=[pk])
    order = locked(request, _orders(), pk=pk)
    if request.method == "GET":
        return redirect(here)
    form = ContactForm(request.POST, order=order)
    form.latest_url = here
    if not form.is_valid():
        return _detail_page(request, pk, form)
    services.note_contact(order, form.cleaned_data, actor=request.user)
    messages.success(request, "Contact avec le client enregistré.")
    return redirect(here)


# Le fichier d'un bon peut s'afficher dans une page de Fildeau, et d'aucun autre site (D-594).
FILE_POLICY = content_security_policy(frame_ancestors="'self'")


@office
@require_GET
@xframe_options_sameorigin
def order_file(request, pk):
    """Fichier du bon, servi par la vue (jamais sous /media/), au bureau seulement ; montré à
    droite des champs dès 1280 px par les pages de Fildeau seules (liste t1 n° 7, D-594)."""
    order = get_object_or_404(ReceivedOrder, pk=pk)
    if not order.file:
        raise Http404
    try:
        handle = order.file.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(handle, content_type=order.content_type, filename=order.original_name)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = FILE_POLICY
    return response


def _open_order(request, pk, *, need_file: bool):
    """Bon encore à traiter, et que l'action accepte ; sinon un message et la fiche (FR-019).

    ``need_file`` : « Rattacher » demande un fichier ; « Créer l'intervention » accepte aussi
    un e-mail qui n'a que son texte (D-746, ``ReceivedOrder.can_create``)."""
    order = get_object_or_404(_orders(), pk=pk)
    if not order.is_open:
        status = order.get_status_display().lower()
        messages.info(request, services.ALREADY_PROCESSED.format(status=status))
        return order, redirect("intake:detail", pk=order.pk)
    if not (order.has_file if need_file else order.can_create):
        messages.info(request, services.no_file_message(order))
        return order, redirect("intake:detail", pk=order.pk)
    proposals.recognise(order)
    return order, None


def _processed(request, order, error: ValidationError):
    """Bon traité ou supprimé entre-temps (autre personne, autre onglet) : rien n'a été changé."""
    messages.info(request, error.messages[0])
    if error.code == services.GONE:
        return redirect("intake:inbox")
    return redirect("intake:detail", pk=order.pk)


def _already_done(request, pk, number: str = ""):
    """Bon traité par une autre personne pendant que celle-ci écrivait (R07-1, D-748) : qui l'a
    traité, l'intervention, et ce qui a été écrit ici et n'y est pas. Un second envoi de la même
    personne, sans rien de plus, ouvre simplement son intervention. ``number`` : l'intervention
    d'une seule des demandes de l'e-mail, qui reste à traiter (R04-7)."""
    order = get_object_or_404(_orders(), pk=pk)
    intervention, who = order.intervention, order.processed_by
    if number:
        found = interventions_visible_to(request.user).select_related("created_by")
        intervention = get_object_or_404(found, number=number)
        who = intervention.created_by
    written = second.not_kept(request.POST, intervention)
    if intervention and not written and who == request.user:
        return redirect("interventions:detail", number=intervention.number)
    context = {
        "order": order,
        "intervention": intervention,
        "who": who,
        "written": written,
        "files": bool(request.FILES),
    }
    return render(request, "intake/already_done.html", context, status=409)


def _deleted(request):
    """Bon supprimé pendant que la personne écrivait (D-902) : ce qu'elle a écrit est montré, pour
    le recopier dans une nouvelle intervention."""
    context = {"written": second.not_kept(request.POST, None), "files": bool(request.FILES)}
    return render(request, "intake/already_done.html", context, status=409)


def created_message(number: str, others: int, with_bon: bool = True) -> str:
    """Message de réussite ; ``others`` : documents ajoutés en plus du bon (R6)."""
    plural = "s" if others > 1 else ""
    if not with_bon:
        if others <= 0:
            return f"Intervention {number} enregistrée."
        return (
            f"Intervention {number} enregistrée, avec {others} document{plural} "
            f"en pièce{plural} jointe{plural}."
        )
    if others <= 0:
        return f"Intervention {number} enregistrée, avec le bon en pièce jointe."
    return (
        f"Intervention {number} enregistrée, avec le bon et {others} autre{plural} "
        f"document{plural} en pièces jointes."
    )


def initial_for(order: ReceivedOrder) -> dict:
    """Formulaire de la V1 prérempli : demandeur connu, ou nouveau s'il est écrit sur le bon
    (R01-7, R04-6) ; immeuble connu ou adresse lue, référence ; titre ; contact sur place, son
    rôle (« Occupant » s'il n'est pas lu), son téléphone, l'étage et la description (spéc. 026,
    data-model.md « Formulaire prérempli »). Le technicien lit le titre et la description : le
    problème seul, jamais le texte brut de l'e-mail (R04-2, D-743)."""
    initial = dict(RequestForm.INITIAL)
    if order.proposed_requester_id:
        initial["requester_id"] = order.proposed_requester_id
    else:
        initial |= {
            f"requester_{part}": value
            for part in ("name", "kind", "phone", "email")
            if (value := getattr(order, f"read_requester_{part}"))
        }
    if order.proposed_building_id:
        initial["building_id"] = order.proposed_building_id
    elif order.proposed_street:
        initial |= {
            "street": order.proposed_street,
            "number": order.proposed_number,
            "postal_code": order.proposed_postal_code,
            "city": order.proposed_city,
        }
    # Le locataire connu dans cet immeuble, ou un nouveau logement à son nom (R01-11, R01-12).
    home = homes.home_of(order)
    if home.location:
        initial["location_id"] = home.location.pk
    # Le concierge de l'immeuble reste choisi ; le bon en nomme un autre : « Remplacer » (R01-13).
    known = order.proposed_building.concierge if order.proposed_building else None
    if known and not same_name(known.name, order.proposed_concierge_name):
        initial["concierge_id"] = known.pk
    if order.proposed_reference and not of_an_older_request(order):
        initial["work_order_ref"] = order.proposed_reference
    if order.urgent:
        initial["priority"] = Priority.URGENT
    # Chaque saut de ligne part en CR LF (deux caractères) : la description préremplie tient
    # dans ses 5 000 caractères une fois envoyée (revue GStack, I1).
    description = titles.told_problem(order)[:KEPT]
    description = description[: KEPT - description.count("\n")]
    for name, value in (
        ("subject", titles.proposed_title(order)),
        ("contact_name", order.proposed_contact_name),
        ("contact_role", order.proposed_contact_role),
        ("contact_phone", order.proposed_contact_phone),
        # Concierge lu sur le bon, en plus du contact (spéc. 023, FR-024, FR-025, D-618).
        ("concierge_name", order.proposed_concierge_name),
        ("concierge_phone", order.proposed_concierge_phone),
        ("floor", order.proposed_floor),
        # « 42 », « porte 12 », « gauche » : l'étage à part (R01-5).
        ("designation", order.proposed_lodging or home.designation),
        ("description", description),
    ):
        if value:
            initial[name] = value
    return initial


def named_by(order: ReceivedOrder) -> str:
    """Devant l'autre concierge écrit, à côté de celui de l'immeuble (R01-13)."""
    return "Le bon nomme" if order.has_file else "L'e-mail nomme"


@office
@require_http_methods(["GET", "POST"])
def create_request(request, pk):
    """« Créer la demande » : formulaire de la V1 prérempli (FR-016, SC-001) ; d'un bon avec
    fichier, ou d'après le texte de l'e-mail (D-746)."""
    if request.method == "POST":
        if services.is_processed(pk):
            return _already_done(request, pk)
        if not ReceivedOrder.objects.filter(pk=pk).exists():
            return _deleted(request)
    order, refused = _open_order(request, pk, need_file=False)
    if refused:
        return refused
    # « ?adresse=2 » : une autre des adresses du bon, ou des demandes de l'e-mail (D-742, D-752).
    # L'envoi dit laquelle sa page montrait : reçu deux fois, il reste celui de la même demande.
    chosen = request.POST.get("adresse") or request.GET.get("adresse")
    rank = offered.asked(order, chosen)
    if number := offered.number_of(order, rank):
        if request.method == "POST":
            return _already_done(request, pk, number)
        return redirect("interventions:detail", number=number)
    if rank and chosen:
        offered.choose(order, rank)
    left = offered.left(order, rank)
    keep = request.method != "POST" or "keep_email" in request.POST
    form = RequestForm(request.POST or None, initial=initial_for(order))
    files = OtherDocumentsForm(request.POST or None, request.FILES or None, formats_above=True)
    if request.method == "POST" and form.is_valid() and files.is_valid():
        # Fichier retenu avant l'appel : il ne fait plus partie du bon une fois copié (R6).
        had_file = order.has_file
        try:
            intervention, added = services.create_request(
                order,
                form.cleaned_data,
                files.cleaned_data["files"],
                actor=request.user,
                shown=files.cleaned_data["shown"],
                has_prices=files.cleaned_data["has_prices"],
                rank=rank,
                keep=keep and left > 0,
            )
        except ValidationError as error:
            if error.code == services.PROCESSED:
                order.refresh_from_db()
                return _already_done(request, pk, offered.number_of(order, rank))
            if error.code == services.NO_FILE:
                return _processed(request, order, error)
            form.add_error(None, error)
        else:
            others = len(added) - (1 if had_file else 0)
            said = created_message(intervention.number, others, had_file)
            if keep and left:
                said += " L'e-mail reste à traiter pour ses autres demandes."
            messages.success(request, said)
            return redirect("interventions:detail", number=intervention.number)
    return request_form_page(
        request,
        form,
        template="intake/create_request.html",
        attachment_form=files,
        title="Créer l'intervention",
        order=order,
        already=already(order, interventions_visible_to(request.user)),
        named_by=named_by(order),
        home=homes.home_of(order) if request.method == "GET" else None,
        offers=offered.offers(order, rank),
        rank=rank,
        left=left,
        keep=keep,
    )


@office
@require_GET
def choose_address(request, pk, rank):
    """Une des adresses d'un bon, en un toucher (R01-1, D-742) : l'adresse remplit « Lieu », ce qui
    est déjà écrit ailleurs dans le formulaire reste. L'étage et le logement écrits suivent."""
    order = get_object_or_404(_orders(), pk=pk)
    if not 0 < rank <= len(order.proposed_addresses):
        raise Http404
    address, building = offered.located(order, rank)
    typed = {name: request.GET.get(name, "")[:200] for name in ("floor", "designation")}
    typed["kind"] = request.GET.get("location_kind", "")
    order.proposed_building = building
    # Rien n'a été changé à la main : le logement connu du locataire est choisi (R01-11).
    read = (order.proposed_floor, order.proposed_lodging)
    as_read = (typed["floor"], typed["designation"]) == read
    place = homes.home_of(order).location if as_read else None
    chosen = [
        pickers.building_picker(selected=building, values=address.as_dict()),
        pickers.location_picker(building=building, selected=place, values=typed, oob=True),
    ]
    if known := building.concierge if building else None:
        named = {"name": order.proposed_concierge_name, "phone": order.proposed_concierge_phone}
        values = {} if same_name(known.name, named["name"]) else named
        chosen.append(pickers.person_picker("concierge", selected=known, values=values, oob=True))
    context = {"pickers": chosen, "named_by": named_by(order)}
    return render(request, "directory/pickers/fragment.html", context)


def _already_later(read, intervention) -> bool:
    """Le bon nomme un des contacts après le premier (D-872), « M. » ou non : rien à changer."""
    first, *later = intervention.contacts or [None]
    if first is None or same_name(read.name, first.person.name):
        return False
    return any(same_name(read.name, contact.person.name) for contact in later)


def _contact_question(order, intervention):
    """L'intervention a un autre contact que celui du bon : les deux sont montrés, rien ne change
    sans un choix (R06-3). Rien à demander si le bon nomme la même personne."""
    read, person = services.read_contact(order), intervention.onsite_contact
    if read is None or person is None:
        return None
    if same_name(read.name, person.name) or _already_later(read, intervention):
        return None
    return {"number": intervention.number, "person": person, "read": read}


@office
@require_http_methods(["GET", "POST"])
def attach(request, pk):
    """« Rattacher à une demande » (FR-017) : le bon devient sa pièce jointe « Bon de travail » ;
    ``?demande=`` : l'intervention proposée par le bon est déjà choisie (R07-2)."""
    order, refused = _open_order(request, pk, need_file=True)
    if refused:
        return refused
    initial = {"work_order_ref": order.proposed_reference, "demande": request.GET.get("demande")}
    form = AttachForm(request.POST or None, initial=initial)
    question = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        intervention = (
            interventions_visible_to(request.user)
            .select_related("onsite_contact")
            .prefetch_related("more_contacts__person")
            .filter(number=data["demande"])
            .first()
        )
        contact = services.read_contact(order) if data["add_contact"] else None
        if intervention is None:
            form.add_error("demande", "Choisissez une intervention de la liste.")
        else:
            agreed = form.closed_agreed(intervention)
            question = _contact_question(order, intervention) if contact else None
            if contact and _already_later(contact, intervention):
                contact = None
            if agreed and question and (answer := form.contact_answer(intervention.number)):
                contact = contact if answer == REPLACE else None
                question = None
            if agreed and question is None:
                try:
                    services.attach(
                        order,
                        intervention,
                        data["work_order_ref"],
                        actor=request.user,
                        contact=contact,
                    )
                except ValidationError as error:
                    return _processed(request, order, error)
                messages.success(request, f"Bon rattaché à l'intervention {intervention.number}.")
                return redirect("interventions:detail", number=intervention.number)
    groups, search = candidates(request.user, order, request.GET)
    # Le bouton dit le numéro choisi (N-B2), s'il est dans la liste montrée.
    shown = {intervention.number for group in groups for intervention in group.rows}
    chosen = form["demande"].value()
    context = {
        "order": order,
        "form": form,
        "groups": groups,
        "chosen": chosen if chosen in shown else "",
        "contact": services.read_contact(order),
        "question": question,
        **tracking.search_context(search),
    }
    return render(request, "intake/attach.html", context)


@office
@require_http_methods(["GET", "POST"])
def dismiss(request, pk):
    """« Classer sans suite » avec un motif (FR-018)."""
    order = get_object_or_404(_orders(), pk=pk)
    if not order.is_open:
        status = order.get_status_display().lower()
        messages.info(request, services.ALREADY_PROCESSED.format(status=status))
        return redirect("intake:detail", pk=order.pk)
    form = DismissForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.dismiss(order, form.cleaned_data["reason"], actor=request.user)
        except ValidationError as error:
            return _processed(request, order, error)
        messages.success(request, f"« {order.title} » classé sans suite.")
        return redirect("intake:inbox")
    return render(request, "intake/dismiss.html", {"order": order, "form": form})


@office
@require_http_methods(["GET", "POST"])
def delete(request, pk):
    """« Supprimer » un bon ajouté par erreur (D-867) : la page demande une confirmation, l'envoi
    efface ; puis la même liste, à la même page. Un bon traité ou déjà supprimé : rien ne change."""
    search = (request.GET.get("q") or "").strip()[:100]
    back = reverse("intake:inbox") + _list_query(search, request.GET.get("page") or "")
    order = _orders().filter(pk=pk).first()
    if order is None:
        messages.info(request, services.GONE_MESSAGE)
        return redirect(back)
    if not order.is_open:
        status = order.get_status_display().lower()
        messages.info(request, services.ALREADY_PROCESSED.format(status=status))
        return redirect(back)
    if request.method == "POST":
        try:
            services.delete(order, actor=request.user)
        except ValidationError as error:
            messages.info(request, error.messages[0])
        else:
            messages.success(request, f"« {order.title} » est supprimé.")
        return redirect(back)
    return render(request, "intake/delete.html", {"order": order, "back": back})


@office
@require_POST
def restore(request, pk):
    """« Remettre à traiter » un bon classé sans suite (FR-018)."""
    order = get_object_or_404(_orders(), pk=pk)
    try:
        services.restore(order, actor=request.user)
    except ValidationError as error:
        return _processed(request, order, error)
    messages.success(request, f"« {order.title} » est de nouveau à traiter.")
    return redirect("intake:detail", pk=order.pk)


@office
@require_POST
def detach(request, pk):
    """« Détacher ce bon » (décision 25 du plan commun, D-442) : depuis sa page ou la fiche de
    l'intervention ; le bon revient « À traiter » avec son fichier, prêt à être rattaché."""
    order = get_object_or_404(_orders(), pk=pk)
    number = order.intervention.number if order.intervention else ""
    effects = services.detach_effects(order) if order.intervention else []
    try:
        services.detach(order, actor=request.user)
    except ValidationError as error:
        return _processed(request, order, error)
    said = (
        f"« {order.title} » est détaché de l'intervention {number} : il est de nouveau à traiter."
    )
    messages.success(request, " ".join([said, *effects]))
    return redirect("intake:detail", pk=order.pk)


@direction
@require_GET
def mailbox(request):
    """« Paramètres », « Bons régie » : relève pas activée, active ou en panne (FR-025)."""
    now = timezone.now()
    state = _state()
    status = state.status(now) if state else MAILBOX_OFF
    context = {"state": state, "status": status}
    if status != MAILBOX_OFF:
        context["received"] = (
            ReceivedOrder.objects.orders()
            .filter(source=Source.EMAIL, received_at__gte=now - timedelta(days=30))
            .exclude(sha256="")
            .count()
        )
    if status == MAILBOX_DOWN:
        context["since"] = state.down_since(now)
        context["reason"] = state.get_problem_display() if state.problem else "Relève arrêtée"
        context["advice"] = ADVICE.get(state.problem, STOPPED)
    return render(request, "intake/mailbox.html", context)
