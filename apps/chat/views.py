"""Groupes et membres (contracts/routes.md, §Groupes ; FR-001 à FR-006, FR-020).

Chaque vue déclare sa politique d'accès ; l'appartenance et le droit de gérer sont contrôlés
ici, jamais par un simple masquage de l'interface (``access.py``).
"""

from dataclasses import dataclass

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied, ValidationError
from django.db.models import F
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.policies import access_policy
from apps.core.seen import locked
from apps.core.submissions import ALREADY, AlreadyRecordedError, recorded_once
from apps.interventions.colors import short_name

from . import display, links, services, unread
from .access import can_manage, can_see_members, group_or_404, membership_of
from .forms import AddMembersForm, GroupForm, RenameForm
from .models import Group, Membership

authenticated = access_policy("authenticated")
office = access_policy("office")
direction = access_policy("direction")


@dataclass
class Row:
    """Une rangée de la liste des groupes (FR-006)."""

    group: Group
    membership: Membership
    unread: unread.Badge
    preview: str
    last_at: object


def _rows(user) -> tuple[list[Row], list[Row]]:
    memberships = list(
        Membership.objects.filter(user=user)
        .select_related("group")
        .order_by(F("group__last_message_at").desc(nulls_last=True), "-group__created_at")
    )
    ids = [membership.group_id for membership in memberships]
    counts = unread.per_group(user, ids)
    last = display.last_messages(ids, viewer=user)
    rows = [
        Row(
            group=membership.group,
            membership=membership,
            unread=unread.Badge(counts.get(membership.group_id, 0)),
            preview=display.preview(last.get(membership.group_id), viewer=user),
            last_at=membership.group.last_message_at or membership.group.created_at,
        )
        for membership in memberships
    ]
    return (
        [row for row in rows if row.group.is_active],
        [row for row in rows if not row.group.is_active],
    )


@authenticated
@require_GET
def groups(request):
    """« Groupes de discussion » : ses groupes actifs, puis « Groupes archivés »."""
    active, archived = _rows(request.user)
    # R-5 : la Direction voit « Tous les groupes » ; une liste vide l'y renvoie.
    context = {"active": active, "archived": archived, "sees_all": request.user.allows("direction")}
    return render(request, "chat/list.html", context)


@direction
@require_GET
def all_groups(request):
    """« Tous les groupes » (FR-002a) : nom, membres, heure du dernier message ; jamais un
    message. Les groupes actifs d'abord, puis les archivés, comme la liste de chacun."""
    found = Group.objects.prefetch_related("memberships__user").order_by(
        F("archived_at").desc(nulls_first=True),
        F("last_message_at").desc(nulls_last=True),
        "-created_at",
    )
    rows = [
        {
            "group": group,
            "members": sorted(
                (short_name(membership.user) for membership in group.memberships.all()),
                key=str.casefold,
            ),
            "joined": any(m.user_id == request.user.pk for m in group.memberships.all()),
            "last_at": group.last_message_at or group.created_at,
        }
        for group in found
    ]
    return render(request, "chat/all.html", {"rows": rows})


@office
@require_http_methods(["GET", "HEAD", "POST"])
def create(request):
    """« Nouveau groupe » (FR-001) : nom et membres ; puis la conversation."""
    form = GroupForm(request.POST or None, author=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            with recorded_once(request, form):
                group = services.create_group(
                    actor=request.user,
                    name=form.cleaned_data["name"],
                    members=form.cleaned_data["members"],
                )
        except AlreadyRecordedError:
            messages.info(request, ALREADY)
            sent = Group.objects.filter(created_by=request.user, name=form.cleaned_data["name"])
            if group := sent.first():
                return redirect("chat:conversation", group.pk)
            return redirect("chat:groups")
        except ValidationError as error:
            form.add_error("name" if services.NAME_TAKEN in error.messages else None, error)
        else:
            messages.success(request, "Groupe créé.")
            return redirect("chat:conversation", group.pk)
    return render(request, "chat/create.html", {"form": form})


def _members_page(request, group, membership, *, status=200, **forms):
    manager = can_manage(request.user, membership) and group.is_active
    memberships = list(
        group.memberships.select_related("user__company", "added_by").order_by("added_at", "id")
    )
    # « Accès terminé » (R40-3, D-704) : un compte fermé, pour tous les membres, comme avant ; la
    # fin d'accès d'un sous-traitant, pour le bureau seul (les autres la verraient sans raison).
    office = request.user.is_office
    for item in memberships:
        item.ended = (
            display.access_ended(item.user)
            if office
            else (not item.user.is_active or item.user.has_left)
        )
    context = {
        "group": group,
        "membership": membership,
        "memberships": memberships,
        "manager": manager,
        # R-67 : pourquoi un sous-traitant entre et sort tout seul, dit au gestionnaire seul.
        "member_reason": links.member_reason(group) if manager else "",
        "rename_form": forms.get("rename_form") or RenameForm(initial={"name": group.name}),
        "add_form": forms.get("add_form") or AddMembersForm(group=group),
    }
    return render(request, "chat/members.html", context, status=status)


def _not_yet_members(chosen: list[str], group) -> list[str]:
    """Les personnes choisies sans celles déjà membres, qu'une autre page vient peut-être
    d'ajouter : la liste refusait alors tout l'envoi (« Sélectionnez un choix valide »)."""
    present = {str(pk) for pk in group.memberships.values_list("user_id", flat=True)}
    return [value for value in chosen if value not in present]


@authenticated
@require_http_methods(["GET", "HEAD", "POST"])
def members(request, pk):
    """Membres d'un groupe (FR-002, FR-002a, FR-020) : visibles des membres et de la
    Direction ; changés par le bureau du groupe ou la Direction, groupe actif seulement. Deux
    personnes à la fois : le nom de l'une n'efface pas celui de l'autre, et une personne déjà
    ajoutée n'arrête pas les autres (D-710)."""
    group = group_or_404(pk)
    membership = membership_of(request.user, group)
    if not can_see_members(request.user, membership):
        raise PermissionDenied
    if request.method != "POST":
        return _members_page(request, group, membership)
    if not can_manage(request.user, membership):
        raise PermissionDenied
    action = request.POST.get("action")
    try:
        if action == "add":
            chosen = request.POST.getlist("members")
            missing = _not_yet_members(chosen, group)
            added = []
            if missing or not chosen:
                data = request.POST.copy()
                data.setlist("members", missing)
                form = AddMembersForm(data, group=group)
                if not form.is_valid():
                    return _members_page(request, group, membership, status=400, add_form=form)
                people = form.cleaned_data["members"]
                added = services.add_members(group, actor=request.user, users=people)
            if added:
                text = "Membres ajoutés." if len(added) > 1 else "Membre ajouté."
                messages.success(request, text)
            else:
                who = "Cette personne fait" if len(chosen) == 1 else "Ces personnes font"
                messages.info(request, f"{who} déjà partie du groupe.")
        elif action == "remove":
            user_id = request.POST.get("user", "")
            if not user_id.isdecimal() or len(user_id) > 18:  # aucun identifiant n'est plus long
                return HttpResponseBadRequest()  # formulaire trafiqué : ni nombre, ni erreur 500
            person = get_object_or_404(get_user_model(), pk=user_id)
            services.remove_member(group, actor=request.user, user=person)
            if person.pk == request.user.pk and not request.user.allows("direction"):
                messages.success(request, "Vous avez quitté le groupe.")
                return redirect("chat:groups")
            messages.success(request, f"{short_name(person)} ne fait plus partie du groupe.")
        elif action == "rename":
            group = locked(request, Group.objects.all(), pk=pk)
            if not group.is_active:
                raise services.Archived
            form = RenameForm(request.POST, initial={"name": group.name})
            if not form.is_valid():
                status = 200 if form.has_error(NON_FIELD_ERRORS, "stale") else 400
                return _members_page(request, group, membership, status=status, rename_form=form)
            services.rename(group, actor=request.user, name=form.cleaned_data["name"])
            messages.success(request, "Groupe renommé.")
            # Le formulaire part avec « #renommer », pour qu'un refus se lise sur sa carte ; le
            # message, lui, est en haut de la page.
            return redirect(f"{reverse('chat:members', args=[group.pk])}#contenu")
        else:
            return HttpResponseBadRequest()
    except services.Archived:
        messages.error(request, services.ARCHIVED)
        return _members_page(request, group_or_404(pk), membership, status=409)
    except ValidationError as error:
        rename_form = None
        if action == "rename":
            rename_form = RenameForm(request.POST, initial={"name": group.name})
            rename_form.is_valid()
            rename_form.add_error("name", error)
        else:
            for text in error.messages:
                messages.error(request, text)
        return _members_page(request, group, membership, status=400, rename_form=rename_form)
    return redirect("chat:members", group.pk)


@direction
@require_POST
def take_out(request, pk, user_id):
    """« Retirer » depuis le compte d'une personne qui change de rôle ou qui part (FR-031) : d'un
    groupe archivé aussi, puis retour à la liste de ses groupes. Un sous-traitant quitte un groupe
    par les étapes de ses chantiers : 404 ici."""
    group = group_or_404(pk)
    person = get_object_or_404(get_user_model().objects.staff(), pk=user_id)
    try:
        services.remove_member(group, actor=request.user, user=person, even_archived=True)
    except ValidationError as error:
        for text in error.messages:
            messages.error(request, text)
    else:
        messages.success(
            request, f"{person.display_name} ne fait plus partie du groupe « {group.name} »."
        )
    return redirect("accounts:open_work", pk=person.pk)


@direction
@require_POST
def join(request, pk):
    """« M'ajouter » (FR-002a) : la Direction rejoint le groupe, puis la conversation."""
    group = group_or_404(pk)
    try:
        services.join(group, actor=request.user)
    except services.Archived:
        messages.error(request, services.ARCHIVED)
        return redirect("chat:all")
    return redirect("chat:conversation", group.pk)


@direction
@require_POST
def archive(request, pk):
    """Archivage (FR-004) : lecture seule pour les membres."""
    group = group_or_404(pk)
    try:
        services.archive(group, actor=request.user)
    except services.WrongState:
        return HttpResponseBadRequest("Ce groupe est déjà archivé.")
    messages.success(request, "Groupe archivé : il reste lisible par ses membres.")
    return redirect(_back(request, group))


@direction
@require_POST
def reactivate(request, pk):
    """Réactivation (FR-004) ; refusée si un groupe actif a repris son nom."""
    group = group_or_404(pk)
    try:
        services.reactivate(group, actor=request.user)
    except services.WrongState:
        return HttpResponseBadRequest("Ce groupe est déjà actif.")
    except ValidationError as error:
        for text in error.messages:
            messages.error(request, f"{text} Renommez d'abord le groupe actif.")
        return redirect(_back(request, group))
    messages.success(request, "Groupe réactivé.")
    return redirect(_back(request, group))


def _back(request, group) -> str:
    """Retour à la conversation pour un membre, sinon à « Tous les groupes »."""
    if Membership.objects.filter(group=group, user=request.user).exists():
        return reverse("chat:conversation", args=[group.pk])
    return reverse("chat:all")
