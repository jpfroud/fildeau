"""Photos, observations, plans et documents d'un chantier (FR-014, FR-015, FR-040 à FR-042).

Ajouter une photo ou une observation : toute personne qui voit le chantier ; retirer : son
auteur ou le bureau (403 sinon). Plans et documents : le bureau ; le terrain ouvre seulement
ceux que ``access.field_documents`` lui donne (404 sinon), et l'ouvrier retire le sien le jour
même (D-804). Fichiers servis par les deux aides
communes aux pièces jointes (revue du plan, R5), jamais sous /media/. Un ajout de l'équipe n'est
enregistré qu'une fois, même renvoyé (jeton d'envoi, D-562).
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
    require_safe,
)
from django_htmx.http import HttpResponseClientRedirect, push_url

from apps.core import office_files, photo_viewer, ranges
from apps.core.policies import access_policy
from apps.core.submissions import ALREADY, AlreadyRecordedError, recorded_once
from apps.core.uploads import private_file
from apps.directory.pickers import parse_id
from apps.interventions.photos import thumbnail_response

from . import files, gallery
from .access import can_remove, can_withdraw, closed_to_subcontractors, field_documents
from .forms import (
    OFFICE_ONLY,
    TEAM,
    DocumentAddForm,
    DocumentForm,
    ObservationForm,
    PhotoForm,
    TeamDocumentForm,
    current_step,
    team_steps,
)
from .models import DocumentKind, Observation, Photo
from .services import FROZEN_FOR_FIELD
from .views import corrected_worksite, refused, to_detail, visible_worksite

office = access_policy("office")
everyone = access_policy("authenticated")
# Fichiers d'un chantier (lot F11, D-306) : bureau, terrain ou sous-traitant ; la vue décide
# ensuite par l'objet (chantier visible, document montré à l'équipe et sans prix).
files_policy = access_policy("worksite")


def _photo(worksite, photo_id) -> Photo:
    queryset = Photo.objects.filter(worksite=worksite, removed_at__isnull=True)
    return get_object_or_404(queryset.select_related("worksite"), pk=photo_id)


def _chosen_step(worksite, value):
    """Étape demandée dans l'adresse (``?etape=``), si elle est active sur ce chantier."""
    pk = parse_id(value)
    return worksite.steps.active().filter(pk=pk).first() if pk is not None else None


def proposed_step(request, worksite):
    """Étape déjà choisie quand on ajoute quelque chose : celle du bouton touché, sinon celle où la
    personne travaille (R33-11, D-681). Son numéro, ou rien (« Le chantier (sans étape) »)."""
    step = _chosen_step(worksite, request.GET.get("etape")) or current_step(worksite, request.user)
    return step.pk if step else None


def shut(request, worksite) -> str:
    """Pourquoi rien ne s'ajoute à ce chantier, ou rien : annulé ; pour un sous-traitant, terminé
    ou facturé (lot F11, FR-023), avec le message du technicien, sans un mot de la facturation.
    Dit avant de décoder la moindre photo ; le service refait le contrôle sous son verrou."""
    if worksite.is_cancelled:
        return files.CANCELLED
    if request.user.is_subcontractor and closed_to_subcontractors(worksite):
        return FROZEN_FOR_FIELD
    return ""


def accepted(form, reason: str) -> bool:
    """Saisie à enregistrer ? Sinon la page revient avec elle : ce qui est à corriger, et ``reason``
    si le chantier s'est fermé pendant qu'on écrivait (R35-4)."""
    valid = form.is_valid()
    if reason:
        form.add_error(None, reason)
    return valid and not reason


def _closed(request, worksite) -> bool:
    """Rien ne se retire non plus d'un chantier fermé pour cette personne (``shut``)."""
    if request.user.is_subcontractor and closed_to_subcontractors(worksite):
        messages.error(request, FROZEN_FOR_FIELD)
        return True
    return False


def _cancelled(request, worksite) -> bool:
    if worksite.is_cancelled:
        messages.error(request, files.CANCELLED)
        return True
    return False


def not_open(request, worksite, reason: str):
    """Page d'ajout demandée sur un chantier fermé : retour à la fiche, qui dit pourquoi."""
    messages.error(request, reason)
    return to_detail(worksite)


# Photos -------------------------------------------------------------------------------------


@everyone
@require_http_methods(["GET", "POST"])
def photo_add(request, number):
    """Plusieurs photos à la fois, d'une étape au choix (FR-014) ; décodées seulement après
    le contrôle des droits et de l'état du chantier (D-065)."""
    worksite = visible_worksite(request, number)
    reason = shut(request, worksite)
    if request.method != "POST":
        if reason:
            return not_open(request, worksite, reason)
        step = proposed_step(request, worksite)
        form = PhotoForm(worksite=worksite, user=request.user, initial={"step": step})
        return _page(request, "worksites/photo_form.html", worksite, form)
    form = PhotoForm(request.POST, request.FILES, worksite=worksite, user=request.user)
    if not accepted(form, reason):
        return _page(request, "worksites/photo_form.html", worksite, form)
    step = form.cleaned_data["step"]
    tab = "photos" if step is None else "etapes"
    try:
        with recorded_once(request, form):
            added = files.add_photos(
                worksite,
                files.reduce_all(form.cleaned_data["uploads"]),
                actor=request.user,
                step=step,
            )
    except AlreadyRecordedError:
        return _already(request, worksite, tab)
    except ValidationError as error:
        form.refuse(error)
        return _page(request, "worksites/photo_form.html", worksite, form)
    plural = "s" if len(added) > 1 else ""
    where = f" à l'étape « {step.label} »" if step else ""
    messages.success(request, f"{len(added)} photo{plural} ajoutée{plural}{where}.")
    return _sent(request, worksite, tab)


def _page(request, template, worksite, form, **extra):
    """Page d'un formulaire ; revenue par HTMX (envoi refusé), l'adresse reste la même."""
    response = render(
        request,
        template,
        {"form": form, "number": worksite.number, "name": worksite.name, **extra},
    )
    if request.htmx:
        push_url(response, False)
    return response


def _sent(request, worksite, tab: str = "etapes"):
    """Retour à la fiche après un envoi : par l'en-tête HX-Redirect pour HTMX (D-040)."""
    response = to_detail(worksite, tab)
    if request.htmx:
        return HttpResponseClientRedirect(response["Location"])
    return response


def _already(request, worksite, tab: str = "etapes"):
    """Formulaire déjà enregistré (D-040) : dit, puis la même fiche qu'après le premier envoi."""
    messages.info(request, ALREADY)
    return _sent(request, worksite, tab)


@everyone
@require_POST
def photo_remove(request, number, photo_id):
    """Retrait d'une photo par son auteur ou le bureau ; le fichier est effacé, la trace reste."""
    worksite = visible_worksite(request, number)
    photo = _photo(worksite, photo_id)
    if not can_remove(request.user, photo):
        raise PermissionDenied
    if _closed(request, worksite):
        return to_detail(worksite, "photos")
    try:
        if files.remove_photo(photo, actor=request.user):
            messages.success(request, f"Photo « {photo.original_name} » retirée.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite, "photos")


@files_policy
@require_GET
def photo(request, number, photo_id):
    worksite = visible_worksite(request, number)
    item = _photo(worksite, photo_id)
    return private_file(
        item.file,
        content_type="image/jpeg",
        filename=item.original_name,
        download=request.GET.get("telecharger") == "1",
    )


@files_policy
@require_GET
def photo_open(request, number, photo_id):
    """La photo en grand, avec ses voisines (R33-2, D-679) : mêmes droits que la photo elle-même,
    contrôlés à chaque demande ; ni prix, ni travail supplémentaire nommé."""
    worksite = visible_worksite(request, number)
    item = _photo(worksite, photo_id)
    album = gallery.album(worksite, item, request.GET.get("dans", ""), request.user)
    return photo_viewer.show(request, album.pks, item.pk, album.slides, close=album.close)


@files_policy
@require_GET
def photo_thumb(request, number, photo_id):
    """Vignette (480 px) : mêmes droits que la photo ; faite une fois, gardée en mémoire."""
    worksite = visible_worksite(request, number)
    item = _photo(worksite, photo_id)
    return thumbnail_response(item.file, key=f"vignette-chantier:{item.pk}")


# Observations -------------------------------------------------------------------------------


@everyone
@require_http_methods(["GET", "POST"])
def observation_add(request, number):
    """Observation écrite ou dictée, photos facultatives (FR-015) ; aucune notification."""
    worksite = visible_worksite(request, number)
    reason = shut(request, worksite)
    if request.method != "POST":
        if reason:
            return not_open(request, worksite, reason)
        step = proposed_step(request, worksite)
        form = ObservationForm(worksite=worksite, user=request.user, initial={"step": step})
        return _page(request, "worksites/observation_form.html", worksite, form)
    form = ObservationForm(request.POST, request.FILES, worksite=worksite, user=request.user)
    if not accepted(form, reason):
        return _page(request, "worksites/observation_form.html", worksite, form)
    data = form.cleaned_data
    try:
        with recorded_once(request, form):
            files.add_observation(
                worksite,
                actor=request.user,
                text=data["text"],
                step=data["step"],
                reduced=files.reduce_all(data["uploads"]),
            )
    except AlreadyRecordedError:
        return _already(request, worksite)
    except ValidationError as error:
        form.refuse(error)
        return _page(request, "worksites/observation_form.html", worksite, form)
    messages.success(request, "Observation enregistrée.")
    return _sent(request, worksite)


@everyone
@require_POST
def observation_remove(request, number, observation_id):
    worksite = visible_worksite(request, number)
    queryset = Observation.objects.filter(worksite=worksite, removed_at__isnull=True)
    observation = get_object_or_404(queryset.select_related("worksite"), pk=observation_id)
    if not can_remove(request.user, observation):
        raise PermissionDenied
    if _closed(request, worksite):
        return to_detail(worksite)
    try:
        if files.remove_observation(observation, actor=request.user):
            messages.success(request, "Observation retirée.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite)


# Plans et documents -------------------------------------------------------------------------


# Refus du service écrits près du champ à corriger ; les autres parlent des fichiers.
_FIELD_OF = {
    office_files.VIDEO_NOT_PLAN: "is_plan",
    office_files.SPREADSHEET_NOT_PLAN: "is_plan",
    office_files.SPREADSHEET_OFFICE_ONLY: "visibility",
}


def _tab_of(kind: str) -> str:
    return "plans" if kind == "plan" else "documents"


def _refuse(form, error: ValidationError, *, elsewhere: str | None) -> None:
    for message in error.messages:
        name = _FIELD_OF.get(message, elsewhere)
        form.add_error(name if name in form.fields else elsewhere, message)


def _from_older_page(request):
    """D-071 : une page « Ajouter » ou « Modifier » ouverte avant le déploiement envoie les anciens
    noms (`file`, `kind`, `team_visible`) ; ils se lisent comme les nouveaux (`uploads`, `is_plan`,
    `visibility`) : rien n'est refusé ni perdu, un plan reste un plan (revue GStack du lot f4)."""
    data, uploads = request.POST, request.FILES
    if "visibility" in data or "kind" not in data:
        return data, uploads
    data = data.copy()
    if data.get("kind") == DocumentKind.PLAN:
        data["is_plan"] = "on"
    data["visibility"] = TEAM if data.get("team_visible") else OFFICE_ONLY
    if "file" in uploads and "uploads" not in uploads:
        uploads = uploads.copy()
        uploads.setlist("uploads", uploads.getlist("file"))
    return data, uploads


@office
@require_http_methods(["GET", "POST"])
def document_add(request, number):
    worksite = visible_worksite(request, number)
    if _cancelled(request, worksite):
        return to_detail(worksite)
    if request.method != "POST":
        form = DocumentAddForm(initial={"is_plan": request.GET.get("nature") == "plan"})
        return _page(request, "worksites/document_form.html", worksite, form)
    form = DocumentAddForm(*_from_older_page(request))
    if not form.is_valid():
        return _page(request, "worksites/document_form.html", worksite, form)
    values = form.values()
    try:
        added = files.add_documents(
            worksite, form.cleaned_data["uploads"], actor=request.user, **values
        )
    except ValidationError as error:
        _refuse(form, error, elsewhere="uploads")
        return _page(request, "worksites/document_form.html", worksite, form)
    if len(added) == 1:
        messages.success(request, f"« {added[0].title} » ajouté.")
    else:
        noun = "plans" if values["kind"] == "plan" else "documents"
        messages.success(request, f"{len(added)} {noun} ajoutés.")
    return to_detail(worksite, _tab_of(values["kind"]))


@everyone
@require_http_methods(["GET", "POST"])
def document_send(request, number):
    """Document envoyé par l'équipe d'une étape (lot L5, rang 17, D-488, TM-102) : la tuile
    « Ajouter un document » du terrain (s1-10). Chantier visible (404), une étape à soi
    (403 sinon), chantier ni annulé, ni facturé, ni terminé pour un sous-traitant ; le service
    refait chaque contrôle sous le verrou du chantier. Le bureau a son propre formulaire."""
    worksite = visible_worksite(request, number)
    if request.user.allows("office"):
        return redirect("worksites:document_add", number=worksite.number)
    if _cancelled(request, worksite) or _closed(request, worksite):
        return to_detail(worksite)
    if worksite.is_invoiced:
        # Le message du terrain, sans un mot de la facturation (D-221).
        messages.error(request, files.TEAM_CLOSED)
        return to_detail(worksite)
    steps = list(team_steps(worksite, request.user))
    if not steps:
        raise PermissionDenied
    # Proposée d'abord : celle où il travaille, sinon la prochaine, comme ailleurs (R33-13).
    first = current_step(worksite, request.user) or steps[0]
    form = TeamDocumentForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        worksite=worksite,
        user=request.user,
        initial={"step": first.pk},
    )
    if request.method != "POST" or not form.is_valid():
        return _page(request, "worksites/document_send.html", worksite, form)
    data = form.cleaned_data
    try:
        with recorded_once(request, form):
            document = files.add_team_document(
                worksite, data["file"], actor=request.user, step=data["step"], label=data["label"]
            )
    except AlreadyRecordedError:
        return _already(request, worksite, "documents")
    except ValidationError as error:
        form.add_error(None, error)
        return _page(request, "worksites/document_send.html", worksite, form)
    messages.success(request, f"« {document.title} » ajouté aux documents du chantier.")
    return _sent(request, worksite, "documents")


def _document(worksite, document_id, user):
    return get_object_or_404(field_documents(user, worksite), pk=document_id)


@office
@require_http_methods(["GET", "POST"])
def document_edit(request, number, document_id):
    """Titre, plan ou document, « Contient des prix » et visibilité (FR-042, C-G11)."""
    worksite = corrected_worksite(request, number)
    document = _document(worksite, document_id, request.user)
    initial = DocumentForm.initial_for(document)
    if request.method != "POST":
        form = DocumentForm(initial=initial, document=document)
        return _page(request, "worksites/document_form.html", worksite, form, document=document)
    form = DocumentForm(_from_older_page(request)[0], initial=initial, document=document)
    if not form.is_valid():
        return _page(request, "worksites/document_form.html", worksite, form, document=document)
    try:
        changed = files.update_document(document, actor=request.user, **form.values())
    except ValidationError as error:
        _refuse(form, error, elsewhere=None)
        return _page(request, "worksites/document_form.html", worksite, form, document=document)
    if changed:
        messages.success(request, f"« {document.title} » enregistré.")
    else:
        messages.info(request, "Aucune modification.")
    return to_detail(worksite, _tab_of(form.values()["kind"]))


@everyone
@require_http_methods(["GET", "POST"])
def document_remove(request, number, document_id):
    """Retirer un plan ou un document, après une page de confirmation (D-376). Le bureau : le
    fichier est effacé. L'ouvrier : le sien, le jour même, caché à l'équipe et gardé par le bureau
    (R34-2, D-804) ; 403 pour tout autre, 404 pour un document qu'il ne voit pas."""
    worksite = visible_worksite(request, number)
    erases = request.user.allows("office")
    if erases and _cancelled(request, worksite):
        return to_detail(worksite)
    document = _document(worksite, document_id, request.user)
    if not erases and not can_withdraw(request.user, worksite, document):
        raise PermissionDenied
    if request.method != "POST":
        context = {
            "number": worksite.number,
            "name": worksite.name,
            "document": document,
            "tab": _tab_of(document.kind),
            "erases": erases,
        }
        return render(request, "worksites/document_remove.html", context)
    take = files.remove_document if erases else files.withdraw_document
    try:
        if take(document, actor=request.user):
            messages.success(request, f"« {document.title} » retiré.")
    except ValidationError as error:
        refused(request, error)
    return to_detail(worksite, _tab_of(document.kind))


@files_policy
@require_safe
def document_file(request, number, document_id):
    """Bureau : tous les documents non retirés ; terrain : visibles par l'équipe et sans prix,
    sinon 404, même par l'adresse directe (FR-041). Servi par plages, sans quoi l'iPhone ne lit
    pas une vidéo ; un tableur est toujours téléchargé (D-489, D-694), un autre fichier par
    ``?telecharger=1`` (la fiche de « Documents », D-696)."""
    worksite = visible_worksite(request, number)
    document = _document(worksite, document_id, request.user)
    return ranges.response(
        request,
        document.file,
        content_type=document.content_type,
        filename=document.original_name,
        download=request.GET.get("telecharger") == "1" or document.is_spreadsheet,
    )
