from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm

from . import limits
from .models import Role, User, normalize_username

INVALID_LOGIN = "Identifiant ou mot de passe incorrect."
LIMITED_LOGIN = (
    "Trop d'essais de connexion. Pour votre sécurité, réessayez dans 15 minutes, "
    "ou depuis un appareil où vous vous êtes déjà connecté."
)
SAME_AS_CURRENT = "Le nouveau mot de passe doit être différent de l'actuel."


class LoginForm(AuthenticationForm):
    error_messages = {"invalid_login": INVALID_LOGIN, "inactive": INVALID_LOGIN}

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].label = "Identifiant"
        self.fields["password"].label = "Mot de passe"

    def clean_username(self):
        return normalize_username(self.cleaned_data.get("username"))

    def get_invalid_login_error(self):
        if limits.was_limited(self.request):
            return forms.ValidationError(LIMITED_LOGIN, code="limited")
        return super().get_invalid_login_error()


class NewPasswordForm(PasswordChangeForm):
    """Changement de mot de passe : jamais le mot de passe actuel, provisoire compris."""

    def clean(self):
        cleaned = super().clean()
        new = cleaned.get("new_password2")
        # old_password n'est dans cleaned_data que s'il est le bon mot de passe actuel.
        if new and new == cleaned.get("old_password"):
            self.add_error("new_password2", SAME_AS_CURRENT)
        return cleaned


class ProvisionalPasswordForm(forms.Form):
    """Mot de passe provisoire choisi par la Direction, à changer à la première connexion."""

    password1 = forms.CharField(
        label="Mot de passe provisoire",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Au moins 12 caractères. À communiquer de vive voix ; il devra être changé.",
    )
    password2 = forms.CharField(
        label="Confirmation du mot de passe provisoire",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.password_user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        first, second = cleaned.get("password1"), cleaned.get("password2")
        if first and second and first != second:
            self.add_error("password2", "Les deux mots de passe ne sont pas identiques.")
        elif first:
            try:
                password_validation.validate_password(first, self.password_user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return cleaned


class AccountCreateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "role"]
        labels = {
            "username": "Identifiant",
            "first_name": "Prénom",
            "last_name": "Nom",
            "role": "Rôle",
        }
        help_texts = {"username": "En minuscules, sans espace (par exemple prenom.nom)."}

    password1 = ProvisionalPasswordForm.base_fields["password1"]
    password2 = ProvisionalPasswordForm.base_fields["password2"]

    def clean_username(self):
        username = normalize_username(self.cleaned_data.get("username"))
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Cet identifiant existe déjà.")
        return username

    def clean(self):
        cleaned = super().clean()
        first, second = cleaned.get("password1"), cleaned.get("password2")
        if first and second and first != second:
            self.add_error("password2", "Les deux mots de passe ne sont pas identiques.")
        return cleaned

    def _post_clean(self):
        super()._post_clean()
        password = self.cleaned_data.get("password1")
        if password and not self.has_error("password2"):
            try:
                password_validation.validate_password(password, self.instance)
            except forms.ValidationError as error:
                self.add_error("password1", error)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.must_change_password = True
        user.is_field_worker = user.role == Role.TECHNICIEN
        if commit:
            user.save()
        return user


class AccountUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "role", "is_field_worker"]
        labels = {
            "first_name": "Prénom",
            "last_name": "Nom",
            "role": "Rôle",
            "is_field_worker": "Intervient sur le terrain",
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        if editor is not None and editor.pk == self.instance.pk:
            # La Direction ne peut pas retirer son propre rôle.
            self.fields["role"].disabled = True
            self.fields["role"].help_text = "Vous ne pouvez pas modifier votre propre rôle."
