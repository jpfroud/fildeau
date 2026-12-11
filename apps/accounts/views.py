from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from apps.core.audit import record
from apps.core.policies import access_policy, public_view

from .forms import LoginForm

login_view = public_view(
    LoginView.as_view(
        template_name="accounts/login.html",
        authentication_form=LoginForm,
        redirect_authenticated_user=True,
    )
)

logout_view = access_policy("authenticated")(LogoutView.as_view())


@access_policy("authenticated")
@require_http_methods(["GET"])
def home(request):
    return render(request, "accounts/home.html")


@access_policy("authenticated")
@require_http_methods(["GET", "POST"])
def password_change(request):
    user = request.user
    forced = user.must_change_password
    form = PasswordChangeForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        record("account.password_change", actor=user, object_type="account", object_id=user.pk)
        messages.success(request, "Votre mot de passe a été modifié.")
        return redirect("home")
    return render(request, "accounts/password_change.html", {"form": form, "forced": forced})
