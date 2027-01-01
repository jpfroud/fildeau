from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import NON_FIELD_ERRORS
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.audit import record
from apps.core.policies import access_policy, public_view, reads_anonymous_body

from . import devices, limits, two_factor
from .auth import axes_username
from .forms import LoginForm, NewPasswordForm
from .models import REFUSED_CODE
from .sessions import passive_view

REFUSED_WITHOUT_TWO_FACTOR = (
    "Connexion refusée : la double authentification n'a pas été activée dans les 7 jours. "
    "Demandez à la Direction de la réinitialiser."
)


class LimitedLoginView(LoginView):
    """Connexion : note l'appareil après un succès ; 429 quand une limite refuse l'essai.

    Mot de passe juste : code de la double authentification si l'application est active (sauf
    appareil reconnu), refus après la date limite d'un compte du bureau sans application,
    sinon session ouverte, avec le rappel du délai (``two_factor``, D-162) ; un sous-traitant
    sans application n'est jamais refusé : sa session est limitée à l'activation (lot F11,
    D-307), comme celle de la Direction quand personne d'autre ne peut réinitialiser la sienne
    (D-720). Mot de passe juste d'un compte qui n'entre plus : 403, avec la raison (accès d'un
    sous-traitant terminé, D-303 ; mot de passe provisoire trop ancien, D-556 ; compte désactivé,
    D-722).
    """

    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        # Ce que la page de connexion avait à dire (session finie) ne se lit plus une fois le mot
        # de passe accepté : ces phrases sont lues ici (R58-6).
        list(messages.get_messages(self.request))
        user = form.get_user()
        step = two_factor.password_step(self.request, user)
        if step.kind == "code":
            two_factor.start_pending(self.request, user, self.get_success_url())
            return redirect("accounts:login_code")
        if step.kind == "refused":
            form.add_error(None, REFUSED_WITHOUT_TWO_FACTOR)
            return self.render_to_response(self.get_context_data(form=form), status=403)
        response = super().form_valid(form)
        limits.remember_device(self.request, response, user)
        # Le rappel du délai se lit sur la première page ouverte ensuite, une seule fois
        # (``TwoFactorPolicyMiddleware``) ; date déjà passée : l'activation, qui dit pourquoi.
        two_factor.mark_deadline(self.request.session, step.deadline)
        return response

    def form_invalid(self, form):
        response = super().form_invalid(form)
        if limits.limited_until(self.request) is not None:
            response.status_code = 429
        elif form.has_error(NON_FIELD_ERRORS, REFUSED_CODE):
            # Compte qui n'entre plus, après un mot de passe juste (D-303, D-556, D-722).
            response.status_code = 403
        return response


login_view = reads_anonymous_body(public_view(LimitedLoginView.as_view()))


def locked_out(request, response, credentials):
    """« Connexion bloquée » : la réponse de django-axes au cinquième échec et aux essais suivants
    (``AXES_LOCKOUT_CALLABLE``), avec l'heure de la fin, que le compte existe ou non (D-713)."""
    until = limits.blocked_until(request, axes_username(request, credentials))
    return render(request, "accounts/lockout.html", {"until": until}, status=429)


logout_view = access_policy("authenticated")(LogoutView.as_view())


@access_policy("authenticated")
@require_http_methods(["GET"])
def profile(request):
    """Onglet « Profil » du téléphone (look « Noir Premium », D-082) : son compte, rien d'autre."""
    return render(
        request, "accounts/profile.html", {"two_factor_state": two_factor.state(request.user)}
    )


@access_policy("authenticated")
@require_http_methods(["GET", "POST"])
def password_change(request):
    """Nouveau mot de passe, après l'actuel ; 429 pendant l'attente de trop d'essais faux
    (D-555)."""
    user = request.user
    forced = user.must_change_password
    form = NewPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        record("account.password_change", actor=user, object_type="account", object_id=user.pk)
        said = "Votre mot de passe a été modifié."
        if form.cleaned_data.get("forget_devices"):
            devices.forget(user)
            said += " Vos appareils ne reçoivent plus de notification."
        messages.success(request, said)
        return redirect("home")
    return render(
        request,
        "accounts/password_change.html",
        {"form": form, "forced": forced},
        status=200 if form.retry_at is None else 429,
    )


# Avant d'envoyer un formulaire sans HTMX, la page demande ici si le serveur répond et si la
# session est ouverte (liste C2 : R25-12, R43-6, R42-6, R33-12 ; core/send_check.js).
SESSION_OPEN = "ouvert"
SESSION_ENDED = "session finie"


@public_view
@passive_view
@require_GET
def session_state(request):
    """« ouvert » ou « session finie », en texte, jamais gardé en cache. Requête passive (R17) :
    elle ne prolonge pas la session et n'écrit rien."""
    state = SESSION_OPEN if request.user.is_authenticated else SESSION_ENDED
    response = HttpResponse(state, content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "no-store"
    return response
