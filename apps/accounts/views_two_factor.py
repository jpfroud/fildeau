"""Pages de la double authentification (lot T2, D-160 à D-169) ; règles dans ``two_factor``.

Connexion : code de l'application ou code de secours après le mot de passe (pages publiques
qui n'ouvrent rien sans connexion en attente valable). Profil : activation, changement de
téléphone et nouveaux codes de secours, ces deux derniers après un code récent.
"""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from apps.core.policies import access_policy, public_view, reads_anonymous_body

from . import qr, two_factor
from .forms import ConfirmCodeForm, LoginCodeForm, LoginRecoveryForm, TotpCodeForm

EXPIRED = "La connexion a expiré : recommencez."
WRONG_CODE = "Code incorrect."
# Code de l'application : au-delà de ±30 s, l'heure du téléphone est souvent en cause.
WRONG_APP_CODE = (
    "Code incorrect : vérifiez que l'heure du téléphone est automatique, puis saisissez le code "
    "affiché maintenant."
)
# Clé remplacée parce que la page a été ouverte dans une autre session (two_factor.start_setup).
SETUP_CHANGED = (
    "La clé a changé, car cette page a été ouverte ailleurs (autre appareil ou autre "
    "navigateur). Si vous avez déjà ajouté Fildeau dans l'application, supprimez cet ajout, "
    "puis scannez le nouveau code QR."
)
UNREADABLE = (
    "Votre double authentification ne peut plus être vérifiée : demandez à la Direction de la "
    "réinitialiser."
)
QR_TITLE = "Code QR à scanner avec l'application d'authentification"


def _refused(form, result, kind: str) -> int:
    """Erreur d'un code refusé dans le formulaire ; renvoie le statut de la réponse."""
    if result.unreadable:
        form.add_error(None, UNREADABLE)
        return 200
    if not result.throttled:
        form.add_error("code", WRONG_APP_CODE if kind == two_factor.TOTP else WRONG_CODE)
    if kind == two_factor.TOTP:
        # Ce code ne servira plus : le champ revient vide, prêt pour le suivant (R58-8).
        form.data = form.data.copy()
        form.data["code"] = ""
    if result.retry_at is not None:
        form.add_error(
            None,
            "Trop de codes faux. Pour votre sécurité, réessayez après le "
            f"{two_factor.local_datetime(result.retry_at)}.",
        )
        return 429
    return 200


def _codes_left_message(left: int):
    url = reverse("accounts:two_factor_recovery_codes")
    if not left:
        return format_html(
            "Code de secours accepté ; c'était le dernier. "
            '<a href="{}">Faites-en de nouveaux</a>.',
            url,
        )
    if left <= two_factor.RECOVERY_FEW:
        return format_html(
            "Code de secours accepté ; il ne vous en reste que {}. "
            '<a href="{}">Faites-en de nouveaux</a>.',
            left,
            url,
        )
    return format_html(
        "Code de secours accepté ; il vous en reste {}. Téléphone perdu ou changé : "
        '<a href="{}">installez l\'application sur le nouveau</a>.',
        left,
        reverse("accounts:two_factor_replace"),
    )


# --- Connexion -----------------------------------------------------------------------------


def _login_step(request, kind: str):
    try:
        user, expired = two_factor.pending_user(request)
    except two_factor.AccessEnded as ended:
        messages.error(request, ended.user.refusal())
        return redirect("accounts:login")
    if user is None:
        if expired:
            messages.info(request, EXPIRED)
        return redirect("accounts:login")
    form_class = LoginCodeForm if kind == two_factor.TOTP else LoginRecoveryForm
    form = form_class(request.POST or None)
    status = 200
    if request.method == "POST" and form.is_valid():
        result = two_factor.check_code(user, form.cleaned_data["code"], kind)
        if result.ok:
            response = two_factor.complete_login(
                request, user, remember=form.cleaned_data["remember"]
            )
            if kind == two_factor.RECOVERY:
                messages.warning(request, _codes_left_message(result.codes_left))
            return response
        status = _refused(form, result, kind)
    template = (
        "accounts/login_code.html" if kind == two_factor.TOTP else "accounts/login_recovery.html"
    )
    return render(request, template, {"form": form}, status=status)


@reads_anonymous_body
@public_view
@sensitive_post_parameters("code")
@never_cache
@require_http_methods(["GET", "POST"])
def login_code(request):
    return _login_step(request, two_factor.TOTP)


@reads_anonymous_body
@public_view
@sensitive_post_parameters("code")
@never_cache
@require_http_methods(["GET", "POST"])
def login_recovery(request):
    return _login_step(request, two_factor.RECOVERY)


# --- Profil --------------------------------------------------------------------------------


def _setup_page(request, form, *, replace: bool):
    setup = two_factor.start_setup(request, request.user)
    state = two_factor.state(request.user)
    return render(
        request,
        "accounts/two_factor_setup.html",
        {
            "form": form,
            "setup": setup,
            "qr": qr.svg(setup.uri, QR_TITLE),
            "replace": replace,
            "state": state,
            # Aucune autre page ne s'ouvre avant l'activation (``TwoFactorPolicyMiddleware``).
            # Facultative en préproduction, sous-traitant compris (D-863).
            "locked": state.kind not in {"active", "optional"}
            and (request.user.is_subcontractor or state.kind == "overdue"),
        },
    )


def _codes_page(request, codes: list[str], *, first: bool):
    """Les codes de secours en clair : affichés cette fois seulement, jamais gardés."""
    return render(request, "accounts/two_factor_codes.html", {"codes": codes, "first": first})


def _confirm_gate(request, *, title: str, intro: str, return_to: str):
    """Code récent exigé : formulaire de confirmation, puis retour sur la page ``return_to``.

    ``return_to`` est le nom d'URL de la page appelante : l'adresse de retour vient des URL de
    l'application, jamais de la requête (pas de redirection ouverte, CodeQL py/url-redirection).
    """
    form = ConfirmCodeForm(request.POST if request.POST.get("action") == "confirm" else None)
    status = 200
    if form.is_bound and form.is_valid():
        result = two_factor.confirm(request, request.user, form.cleaned_data["code"], form.kind)
        if result.ok:
            if form.kind == two_factor.RECOVERY:
                messages.warning(request, _codes_left_message(result.codes_left))
            return redirect(return_to)
        status = _refused(form, result, form.kind)
    return render(
        request,
        "accounts/two_factor_confirm.html",
        {"form": form, "title": title, "intro": intro},
        status=status,
    )


@access_policy("authenticated")
@sensitive_post_parameters("code")
@never_cache
@require_http_methods(["GET", "POST"])
def two_factor_page(request):
    """Sans application : activation (code QR, confirmation, codes de secours) ; sinon l'état."""
    user = request.user
    current = two_factor.state(user)
    if current.active:
        return render(
            request,
            "accounts/two_factor.html",
            {"state": current, "codes_left": two_factor.codes_left(user)},
        )
    form = TotpCodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            codes = two_factor.confirm_setup(request, user, form.cleaned_data["code"])
        except two_factor.SetupChanged:
            form.add_error("code", SETUP_CHANGED)
        else:
            if codes:
                messages.success(request, "Double authentification activée.")
                return _codes_page(request, codes, first=True)
            if two_factor.is_active(user):
                # Activée entre-temps dans un autre onglet : la page montre l'état.
                return redirect("accounts:two_factor")
            form.add_error("code", WRONG_APP_CODE)
    return _setup_page(request, form, replace=False)


@access_policy("authenticated")
@sensitive_post_parameters("code")
@never_cache
@require_http_methods(["GET", "POST"])
def two_factor_replace(request):
    """Changement de téléphone : l'ancienne application vaut jusqu'au code juste de la nouvelle."""
    if not two_factor.state(request.user).active:
        return redirect("accounts:two_factor")
    if not two_factor.recently_checked(request):
        return _confirm_gate(
            request,
            title="Changer de téléphone",
            intro=(
                "Pour continuer, saisissez le code de l'application actuelle ou, si vous n'avez "
                "plus l'ancien téléphone, un code de secours."
            ),
            return_to="accounts:two_factor_replace",
        )
    form = TotpCodeForm(request.POST if request.POST.get("action") == "activate" else None)
    if form.is_bound and form.is_valid():
        try:
            done = two_factor.confirm_setup(
                request, request.user, form.cleaned_data["code"], replace=True
            )
        except two_factor.SetupChanged:
            form.add_error("code", SETUP_CHANGED)
        else:
            if done is not None:
                messages.success(
                    request,
                    "Nouveau téléphone enregistré : l'ancien ne donne plus de code valable. Vos "
                    "codes de secours restent les mêmes.",
                )
                return redirect("accounts:two_factor")
            form.add_error("code", WRONG_APP_CODE)
    return _setup_page(request, form, replace=True)


@access_policy("authenticated")
@sensitive_post_parameters("code")
@never_cache
@require_http_methods(["GET", "POST"])
def two_factor_recovery_codes(request):
    """Nouveaux codes de secours : les anciens cessent de fonctionner."""
    user = request.user
    if not two_factor.state(user).active:
        return redirect("accounts:two_factor")
    if not two_factor.recently_checked(request):
        return _confirm_gate(
            request,
            title="Nouveaux codes de secours",
            intro="Pour continuer, saisissez le code de l'application ou un code de secours.",
            return_to="accounts:two_factor_recovery_codes",
        )
    if request.method == "POST" and request.POST.get("action") == "generate":
        return _codes_page(request, two_factor.new_recovery_codes(user), first=False)
    return render(
        request,
        "accounts/two_factor_recovery.html",
        {"codes_left": two_factor.codes_left(user)},
    )
