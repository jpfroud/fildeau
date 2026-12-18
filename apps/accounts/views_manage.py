"""Gestion des comptes, réservée à la Direction (FR-006). Chaque action est journalisée."""

from dataclasses import dataclass

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.audit import record
from apps.core.policies import access_policy

from . import presence as absences
from . import two_factor
from .forms import AccountCreateForm, AccountUpdateForm, ProvisionalPasswordForm
from .models import User

direction_only = access_policy("direction")


def _account(pk) -> User:
    return get_object_or_404(User, pk=pk)


@dataclass(frozen=True)
class Presence:
    """Pastille d'un employé, comme « En poste » et « En congé » de la maquette (D-141)."""

    label: str
    tone: str


def presence(account, away: dict[int, str]) -> Presence:
    """Désactivé, sinon absent aujourd'hui (motif neutre de l'absence), sinon en poste."""
    if not account.is_active:
        return Presence("Désactivé", "off")
    if reason := away.get(account.pk):
        return Presence("En congé" if reason == "conge" else "Absent", "warn")
    return Presence("En poste", "ok")


@direction_only
@require_http_methods(["GET"])
def account_list(request):
    accounts = User.objects.select_related("two_factor").order_by(
        "-is_active", "last_name", "first_name", "username"
    )
    search = (request.GET.get("q") or "").strip()[:100]
    for word in search.split():
        accounts = accounts.filter(
            Q(first_name__icontains=word)
            | Q(last_name__icontains=word)
            | Q(username__icontains=word)
        )
    away = absences.away(timezone.localdate())
    rows = []
    for account in accounts:
        account.two_factor_state = two_factor.state(account)
        rows.append((account, presence(account, away)))
    return render(request, "accounts/account_list.html", {"rows": rows, "search": search})


@direction_only
@require_http_methods(["GET", "POST"])
def account_create(request):
    form = AccountCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        account = form.save()
        record(
            "account.create",
            actor=request.user,
            object_type="account",
            object_id=account.pk,
            new_value=f"{account.username} ({account.get_role_display()})",
        )
        messages.success(
            request,
            f"Compte « {account.username} » créé. Communiquez le mot de passe provisoire de vive "
            "voix : il devra être changé à la première connexion.",
        )
        return redirect("accounts:list")
    return render(request, "accounts/account_create.html", {"form": form})


@direction_only
@require_http_methods(["GET", "POST"])
def account_detail(request, pk):
    account = _account(pk)
    before = {name: getattr(account, name) for name in AccountUpdateForm.Meta.fields}
    form = AccountUpdateForm(request.POST or None, instance=account, editor=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        for name in form.changed_data:
            record(
                "account.role_change" if name == "role" else "account.update",
                actor=request.user,
                object_type="account",
                object_id=account.pk,
                field=name,
                old_value=before[name],
                new_value=getattr(account, name),
            )
        messages.success(request, "Compte enregistré.")
        return redirect("accounts:detail", pk=account.pk)
    return render(
        request,
        "accounts/account_detail.html",
        {
            "account": account,
            "form": form,
            "two_factor_state": two_factor.state(account),
            "two_factor_reset": two_factor.last_reset(account),
        },
    )


@direction_only
@require_http_methods(["GET", "POST"])
def account_two_factor_reset(request, pk):
    """Réinitialisation de la double authentification d'un autre compte (D-166), au journal."""
    account = _account(pk)
    if account.pk == request.user.pk:
        messages.error(
            request,
            "Vous ne pouvez pas réinitialiser votre propre double authentification : "
            "demandez-le à une autre personne de la direction.",
        )
        return redirect("accounts:detail", pk=account.pk)
    if request.method == "POST":
        two_factor.reset(account, actor=request.user)
        messages.success(
            request,
            "Double authentification réinitialisée et sessions du compte fermées. À sa "
            "prochaine connexion, le compte pourra l'activer à nouveau.",
        )
        return redirect("accounts:detail", pk=account.pk)
    return render(
        request,
        "accounts/account_two_factor_reset.html",
        {"account": account, "two_factor_state": two_factor.state(account)},
    )


@direction_only
@require_POST
def account_deactivate(request, pk):
    account = _account(pk)
    if account.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
    elif account.is_active:
        account.is_active = False
        account.sessions_revoked_at = timezone.now()
        account.save(update_fields=["is_active", "sessions_revoked_at"])
        record(
            "account.deactivate", actor=request.user, object_type="account", object_id=account.pk
        )
        messages.success(request, "Compte désactivé : il ne peut plus se connecter.")
    return redirect("accounts:detail", pk=account.pk)


@direction_only
@require_POST
def account_reactivate(request, pk):
    account = _account(pk)
    if not account.is_active:
        account.is_active = True
        account.save(update_fields=["is_active"])
        record(
            "account.reactivate", actor=request.user, object_type="account", object_id=account.pk
        )
        messages.success(request, "Compte réactivé.")
    return redirect("accounts:detail", pk=account.pk)


@direction_only
@require_http_methods(["GET", "POST"])
def account_password_reset(request, pk):
    account = _account(pk)
    form = ProvisionalPasswordForm(request.POST or None, user=account)
    if request.method == "POST" and form.is_valid():
        account.set_password(form.cleaned_data["password1"])
        account.must_change_password = True
        account.sessions_revoked_at = timezone.now()
        account.save(update_fields=["password", "must_change_password", "sessions_revoked_at"])
        record(
            "account.password_reset",
            actor=request.user,
            object_type="account",
            object_id=account.pk,
        )
        messages.success(
            request,
            "Mot de passe provisoire enregistré et sessions fermées. Il devra être changé à la "
            "prochaine connexion.",
        )
        return redirect("accounts:detail", pk=account.pk)
    return render(
        request, "accounts/account_password_reset.html", {"account": account, "form": form}
    )


@direction_only
@require_POST
def account_close_sessions(request, pk):
    account = _account(pk)
    account.sessions_revoked_at = timezone.now()
    account.save(update_fields=["sessions_revoked_at"])
    record(
        "account.sessions_closed", actor=request.user, object_type="account", object_id=account.pk
    )
    messages.success(request, "Toutes les sessions de ce compte sont fermées.")
    return redirect("accounts:detail", pk=account.pk)
