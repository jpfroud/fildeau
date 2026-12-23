"""Gestion des comptes, réservée à la Direction (FR-006). Chaque action est journalisée.

Depuis le lot F4 (D-180), la liste des comptes est la page « Employés » (``staff:list``) ;
chaque compte garde ici sa page « Compte et accès » (rôle, mot de passe, sessions, double
authentification, désactivation).
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.audit import record
from apps.core.policies import access_policy

from . import two_factor
from .forms import AccountCreateForm, AccountUpdateForm, ProvisionalPasswordForm
from .models import OFFICE_ROLES, User

direction_only = access_policy("direction")


def _account(pk) -> User:
    """Compte du personnel ; un sous-traitant se gère par ses pages (lot F11) : 404 ici."""
    return get_object_or_404(User.objects.staff(), pk=pk)


@direction_only
@require_http_methods(["GET"])
def account_list(request):
    """Ancienne adresse de la liste des comptes : « Employés » la remplace (D-180)."""
    return redirect("staff:list")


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
        # Sa fiche d'employé est créée avec le compte (lot F4) : on la complète ensuite.
        return redirect("staff:detail", pk=account.pk)
    return render(request, "accounts/account_create.html", {"form": form})


@direction_only
@require_http_methods(["GET", "POST"])
def account_detail(request, pk):
    account = _account(pk)
    before = {name: getattr(account, name) for name in AccountUpdateForm.Meta.fields}
    form = AccountUpdateForm(request.POST or None, instance=account, editor=request.user)
    if request.method == "POST" and form.is_valid():
        # Un rôle du bureau s'utilise après une nouvelle connexion, qui suit les règles du
        # bureau (double authentification, D-551).
        new_office_role = "role" in form.changed_data and account.role in OFFICE_ROLES
        if new_office_role:
            account.sessions_revoked_at = timezone.now()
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
        if new_office_role:
            message = (
                "Compte enregistré et sessions fermées. La personne doit se reconnecter pour "
                "utiliser son nouveau rôle."
            )
        else:
            message = "Compte enregistré."
        messages.success(request, message)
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
        account.set_provisional_password(form.cleaned_data["password1"])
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
    messages.success(request, "Le compte est déconnecté de tous ses appareils.")
    return redirect("accounts:detail", pk=account.pk)
