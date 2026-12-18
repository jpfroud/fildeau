from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.core.audit import record
from apps.core.policies import access_policy, public_view

from . import limits
from .forms import LoginForm, NewPasswordForm


class LimitedLoginView(LoginView):
    """Connexion : note l'appareil après un succès ; 429 quand une limite refuse l'essai."""

    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        limits.remember_device(self.request, response, form.get_user())
        return response

    def form_invalid(self, form):
        response = super().form_invalid(form)
        if limits.was_limited(self.request):
            response.status_code = 429
        return response


login_view = public_view(LimitedLoginView.as_view())

logout_view = access_policy("authenticated")(LogoutView.as_view())


@access_policy("authenticated")
@require_http_methods(["GET"])
def profile(request):
    """Onglet « Profil » du téléphone (look « Noir Premium », D-082) : son compte, rien d'autre."""
    return render(request, "accounts/profile.html")


@access_policy("authenticated")
@require_http_methods(["GET", "POST"])
def password_change(request):
    user = request.user
    forced = user.must_change_password
    form = NewPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        record("account.password_change", actor=user, object_type="account", object_id=user.pk)
        messages.success(request, "Votre mot de passe a été modifié.")
        return redirect("home")
    return render(request, "accounts/password_change.html", {"form": form, "forced": forced})
