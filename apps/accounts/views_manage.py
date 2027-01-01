"""Gestion des comptes, réservée à la Direction (FR-006). Chaque action est journalisée.

Depuis le lot F4 (D-180), la liste des comptes est la page « Employés » (``staff:list``) ;
chaque compte garde ici sa page « Compte et accès » (rôle, mot de passe, sessions, double
authentification, désactivation). Un compte se crée avec sa fiche (``staff:new``, D-427).
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.audit import record
from apps.core.policies import access_policy
from apps.core.seen import locked

from . import lockout, open_work, roles, two_factor
from .forms import AccountUpdateForm, ProvisionalPasswordForm
from .models import (
    LAST_DIRECTION,
    OFFICE_ROLES,
    User,
    is_last_direction,
    lock_departures,
    provisional_change,
)

direction_only = access_policy("direction")
SAVED = "Compte enregistré."
# Rôle du bureau donné (D-551) : la personne se reconnecte pour s'en servir.
SAVED_AND_CLOSED = (
    "Compte enregistré et sessions fermées. La personne doit se reconnecter pour utiliser son "
    "nouveau rôle."
)
# Compte qui quitte le Bureau ou la Direction (D-549) : dit dès le nouveau rôle enregistré,
# au-dessus de la liste de ses groupes. De la Direction au Bureau, les deux se disent.
STILL_READS = (
    "{name} reste membre de ses groupes de discussion et lit encore leurs messages : retirez ce "
    "compte de ceux qui ne le concernent plus."
)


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
    """Ancienne adresse d'« Ajouter un employé » (D-427), qui remplit aussi sa fiche. Un envoi
    parti d'une page ouverte avant la mise à jour la suit avec sa saisie (307, D-071)."""
    return redirect("staff:new", preserve_request=request.method == "POST")


@direction_only
@require_http_methods(["GET", "POST"])
def account_detail(request, pk):
    # Verrouillé pour un envoi : un second envoi attend le premier, puis s'y compare (R48-7).
    if request.method == "POST":
        lock_departures(pk)
    account = locked(request, User.objects.staff(), pk=pk)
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
        if "is_field_worker" in form.changed_data and account.is_field_worker:
            for text in roles.joined_field(account, actor=request.user):
                messages.warning(request, text)
        saved = SAVED_AND_CLOSED if new_office_role else SAVED
        lost = "role" in form.changed_data and roles.changed(account, before["role"])
        if lost and account.is_active and any(group.reads for group in open_work.of(account)):
            still_reads = STILL_READS.format(name=account.display_name)
            messages.warning(request, f"{saved} {still_reads}")
            return redirect("accounts:open_work", pk=account.pk)
        messages.success(request, saved)
        return redirect("accounts:detail", pk=account.pk)
    if form.is_bound:
        # Saisie refusée : elle est écrite dans l'objet du formulaire. L'en-tête et la carte
        # « Connexion et sécurité » montrent le compte enregistré.
        account = _account(pk)
    return render(
        request,
        "accounts/account_detail.html",
        {
            "account": account,
            "form": form,
            "two_factor_state": two_factor.state(account),
            "two_factor_reset": two_factor.last_reset(account),
            # Trop de mots de passe faux (D-713) ; un compte désactivé n'entre pas, bloqué ou non.
            "blocked_until": lockout.of_account(account.username) if account.still_here() else None,
            # Départ (D-540) : ce qui est encore à son nom, dans la confirmation, puis sur la page
            # d'un compte désactivé ; ses groupes de discussion, à côté de ses autres accès (D-549).
            # Son propre compte ne se désactive pas : rien à lire.
            "open_work": open_work.of(account) if account.pk != request.user.pk else (),
        },
    )


@direction_only
@require_http_methods(["GET"])
def account_open_work(request, pk):
    """« Encore à son nom » (D-540) : chaque chose et la page où elle se règle, en lecture. Ce
    qu'un compte actif lit encore passe d'abord (D-549)."""
    account = _account(pk)
    groups = sorted(
        open_work.of(account), key=lambda group: not (account.still_here() and group.reads)
    )
    open_work.remember(request, account if groups else None)
    return render(
        request, "accounts/account_open_work.html", {"account": account, "open_work": groups}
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
            "demandez-le à une autre personne de la Direction.",
        )
        return redirect("accounts:detail", pk=account.pk)
    if request.method == "POST":
        two_factor.reset(account, actor=request.user)
        messages.success(
            request,
            "Double authentification réinitialisée, sessions fermées et appareils retirés des "
            "notifications. À sa prochaine connexion, le compte pourra l'activer à nouveau.",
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
    lock_departures(pk)
    account = _account(pk)
    if account.pk == request.user.pk:
        messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
    elif is_last_direction(account):
        messages.error(request, LAST_DIRECTION)
    elif account.is_active:
        account.is_active = False
        account.close_sessions("is_active")
        record(
            "account.deactivate", actor=request.user, object_type="account", object_id=account.pk
        )
        messages.success(
            request,
            "Compte désactivé : il ne peut plus se connecter et ne reçoit plus de notification.",
        )
    return redirect("accounts:detail", pk=account.pk)


@direction_only
@require_POST
def account_reactivate(request, pk):
    """Rouvre un compte. Un dernier jour déjà passé est retiré avec (D-868) : il le refermerait
    aussitôt ; une date à venir reste."""
    account = locked(request, User.objects.staff(), pk=pk)
    if not account.still_here():
        left = account.last_day if account.has_left else None
        if left:
            account.last_day = None
        account.is_active = True
        account.close_sessions("is_active", "last_day")
        record(
            "account.reactivate",
            actor=request.user,
            object_type="account",
            object_id=account.pk,
            field="last_day" if left else "",
            old_value=left.isoformat() if left else "",
        )
        if account.last_day:
            until = f"{account.last_day:%d.%m.%Y}"
            messages.success(request, f"Compte réactivé, jusqu'au {until} compris.")
        else:
            messages.success(request, "Compte réactivé.")
    return redirect("accounts:detail", pk=account.pk)


@direction_only
@require_POST
def account_unlock(request, pk):
    """« Débloquer » (D-713) : après trop de mots de passe faux, la personne réessaie tout de suite
    avec le sien."""
    account = _account(pk)
    if lockout.release(account, actor=request.user, action="account.unlock"):
        messages.success(request, lockout.RELEASED)
    else:
        messages.info(request, lockout.NOT_BLOCKED)
    return redirect("accounts:detail", pk=account.pk)


@direction_only
@require_http_methods(["GET", "POST"])
def account_password_reset(request, pk):
    """Mot de passe provisoire d'un autre compte ; le sien se change avec l'actuel (D-882)."""
    account = _account(pk)
    if account.pk == request.user.pk:
        messages.error(
            request,
            "Votre propre mot de passe se change ici, avec votre mot de passe actuel. Si vous "
            "l'avez oublié, demandez un mot de passe provisoire à une autre personne de la "
            "Direction.",
        )
        return redirect("accounts:password_change")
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
            "Mot de passe provisoire enregistré, sessions fermées et appareils retirés des "
            f"notifications. Il est {provisional_change(account.provisional_since)}.",
        )
        return redirect("accounts:detail", pk=account.pk)
    return render(
        request, "accounts/account_password_reset.html", {"account": account, "form": form}
    )


@direction_only
@require_POST
def account_close_sessions(request, pk):
    account = _account(pk)
    account.close_sessions()
    record(
        "account.sessions_closed", actor=request.user, object_type="account", object_id=account.pk
    )
    messages.success(
        request,
        "Le compte est déconnecté de tous ses appareils, qui ne reçoivent plus de notification.",
    )
    return redirect("accounts:detail", pk=account.pk)
