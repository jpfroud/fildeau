import re
import unicodedata
from itertools import chain, count

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.utils import timezone
from django.utils.formats import time_format

from apps.core.audit import record
from apps.core.normalize import _LIGATURES
from apps.core.seen import SeenMixin

from . import devices, limits, two_factor, waiting
from .models import (
    LAST_DIRECTION,
    REFUSED_CODE,
    STAFF_ROLES,
    USERNAME_TAKEN,
    Role,
    User,
    is_last_direction,
    normalize_username,
    provisional_change,
)

INVALID_LOGIN = "Identifiant ou mot de passe incorrect."
USERNAME_PROPOSED = "Proposé d'après le prénom et le nom\u00a0; vous pouvez le changer."
USERNAME_MISSING = "Indiquez l'identifiant, par exemple prenom.nom."
LIMITED_LOGIN = (
    "Trop d'essais de connexion. Pour votre sécurité, la connexion est bloquée 15\u00a0minutes, "
    "jusqu'à\u00a0{}, sauf depuis un appareil où vous vous êtes déjà connecté."
)
SAME_AS_CURRENT = "Le nouveau mot de passe doit être différent de l'actuel."
PASSWORDS_DIFFER = "Les deux mots de passe ne sont pas les mêmes."
# R-72 (D-548) : une ligne au lieu des quatre règles de Django, qui repoussaient la confirmation
# hors de l'écran ; un refus dit laquelle manque (AUTH_PASSWORD_VALIDATORS).
RULES_IN_ONE_LINE = "12 caractères au moins, pas un mot de passe courant."
WRONG_PASSWORDS = (
    "Trop d'essais avec un mauvais mot de passe actuel. Pour votre sécurité, réessayez après le {}."
)
# Un nom de famille égal à l'identifiant (D-373) : majuscules comprises, « Dupont » reste
# permis avec l'identifiant « dupont ».
NAME_IS_USERNAME = (
    "Le nom de famille ne peut pas être l'identifiant : saisissez le vrai nom de famille."
)
# Rôle changé pour Bureau ou Direction : sessions fermées (D-551, ``views_manage``).
NEW_OFFICE_ROLE = (
    "Donner le rôle Bureau ou Direction déconnecte la personne de tous ses appareils\u00a0: "
    "elle se reconnecte ensuite."
)
# Un gestionnaire de mots de passe ne doit pas prendre le prénom ou le nom pour l'identifiant.
USERNAME_ATTRS = {"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}
NAME_ATTRS = {"autocomplete": "off"}


# Rôles proposés par les comptes de la Direction : ceux des employés (lot F11, FR-005).
STAFF_ROLE_CHOICES = [(role.value, role.label) for role in STAFF_ROLES]


class LoginForm(AuthenticationForm):
    error_messages = {"invalid_login": INVALID_LOGIN, "inactive": INVALID_LOGIN}

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.fields["username"].label = "Identifiant"
        self.fields["password"].label = "Mot de passe"
        if normalize_username(self.data.get(self.add_prefix("username"))):
            # Essai refusé : l'identifiant est écrit, le curseur attend le mot de passe (R58-7).
            self.fields["username"].widget.attrs.pop("autofocus", None)
            self.fields["password"].widget.attrs["autofocus"] = True

    def clean_username(self):
        return normalize_username(self.cleaned_data.get("username"))

    def confirm_login_allowed(self, user):
        """Appelé après un mot de passe juste seulement : la personne dont l'accès a pris fin
        (lot F11, D-303), dont le mot de passe provisoire est trop ancien (D-556) ou dont le compte
        est désactivé (D-722, ``auth.ClosedAccountBackend``) lit quoi demander. Un mot de passe
        faux garde le message habituel, qui ne dit rien du compte."""
        refusal = user.refusal()
        if refusal:
            record(
                "auth.login_refused", object_type="account", object_id=user.pk, new_value=refusal
            )
            raise forms.ValidationError(refusal, code=REFUSED_CODE)
        super().confirm_login_allowed(user)

    def get_invalid_login_error(self):
        until = limits.limited_until(self.request)
        if until is not None:
            text = LIMITED_LOGIN.format(time_format(timezone.localtime(until), "H:i"))
            return forms.ValidationError(text, code="limited")
        return super().get_invalid_login_error()


def check_passwords(form, first: str, second: str, user) -> None:
    """Mot de passe donné à un compte, tapé deux fois : chaque erreur sous le champ à corriger,
    toutes en une fois (R58-7). ``first`` et ``second`` sont les noms des deux champs."""
    password, again = form.cleaned_data.get(first), form.cleaned_data.get(second)
    if password and again and password != again:
        form.add_error(second, PASSWORDS_DIFFER)
    if password:
        try:
            password_validation.validate_password(password, user)
        except forms.ValidationError as error:
            form.add_error(first, error)


class NewPasswordForm(PasswordChangeForm):
    """Changement de mot de passe : jamais le mot de passe actuel, provisoire compris."""

    error_messages = PasswordChangeForm.error_messages | {"password_mismatch": PASSWORDS_DIFFER}
    # Fin de l'attente après des essais faux du mot de passe actuel (D-555) : la page répond 429.
    retry_at = None
    # Un téléphone perdu affiche encore le type et le numéro des urgences (D-884).
    forget_devices = forms.BooleanField(
        label="Retirer aussi mes appareils des notifications",
        required=False,
        help_text=(
            "À cocher si vous avez perdu un téléphone : plus aucun de vos appareils ne recevra de "
            "notification, jusqu'à ce que vous les activiez de nouveau dans « Profil »."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A-F23 (D-608) : le clavier du téléphone ne s'ouvre plus dès l'arrivée, il cachait la
        # moitié du formulaire ; le « autofocus » vient de Django.
        self.fields["old_password"].widget.attrs.pop("autofocus", None)
        self.fields["new_password1"].help_text = RULES_IN_ONE_LINE
        if not devices.with_alerts([self.user]):
            del self.fields["forget_devices"]
        # A-F21 (D-394) : au lieu de « Saisissez le même mot de passe que précédemment… ».
        self.fields["new_password2"].help_text = "Retapez le nouveau mot de passe."
        # P43-7 : un oubli dit quoi faire, comme partout.
        for name, text in (
            ("old_password", "Indiquez votre mot de passe actuel."),
            ("new_password1", "Indiquez le nouveau mot de passe."),
            ("new_password2", "Retapez le nouveau mot de passe."),
        ):
            self.fields[name].error_messages["required"] = text

    def clean_old_password(self):
        """Mot de passe actuel, avec la même attente que les codes (D-165, D-555) ; pendant
        l'attente, la page ne dit pas s'il est juste."""
        password = self.cleaned_data["old_password"]
        check = waiting.check_current_password(self.user, password)
        if check.ok:
            return password
        self.retry_at = check.retry_at
        if check.retry_at is not None:
            until = two_factor.local_datetime(check.retry_at)
            self.add_error(None, WRONG_PASSWORDS.format(until))
        if check.throttled:
            return ""
        raise forms.ValidationError(
            self.error_messages["password_incorrect"], code="password_incorrect"
        )

    def validate_password_for_user(self, user, password_field_name):
        """La règle manquée se lit sous le mot de passe à changer ; Django la dit sous sa
        confirmation, qui est juste (R58-7)."""
        super().validate_password_for_user(user, "new_password1")

    def clean(self):
        cleaned = super().clean()
        new = cleaned.get("new_password1")
        # old_password n'est dans cleaned_data que s'il est le bon mot de passe actuel.
        if new and new == cleaned.get("old_password"):
            self.add_error("new_password1", SAME_AS_CURRENT)
        return cleaned


def say_provisional(form) -> None:
    """L'aide du mot de passe provisoire, avec la date limite du jour où il est donné (R45-4)."""
    form.fields["password1"].help_text = (
        "Au moins 12 caractères. À communiquer de vive voix\u00a0; "
        f"{provisional_change(timezone.now())}."
    )


class ProvisionalPasswordForm(forms.Form):
    """Mot de passe provisoire choisi par la Direction, à changer à la première connexion."""

    password1 = forms.CharField(
        label="Mot de passe provisoire",
        strip=False,
        error_messages={"required": "Indiquez le mot de passe provisoire."},
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirmation du mot de passe provisoire",
        strip=False,
        error_messages={"required": "Retapez le mot de passe provisoire."},
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.password_user = user
        super().__init__(*args, **kwargs)
        say_provisional(self)

    def clean(self):
        cleaned = super().clean()
        check_passwords(self, "password1", "password2", self.password_user)
        return cleaned


def is_username(last_name, username) -> bool:
    """Nom de famille identique à l'identifiant enregistré (tel quel, majuscules comprises)."""
    return bool(last_name) and last_name == username


def _plain(name: str) -> str:
    """« Élodie Müller » en lettres d'identifiant : « elodie-muller » ; « œ » devient « oe »."""
    letters = (
        letter
        for letter in unicodedata.normalize("NFD", name.translate(_LIGATURES)).lower()
        if not unicodedata.combining(letter)
    )
    return re.sub(r"[^a-z0-9]+", "-", "".join(letters)).strip("-")


def propose_username(first_name: str, last_name: str) -> str:
    """Identifiant proposé (E-G11, D-427) : « prenom.nom », suivi d'un numéro si un compte le porte
    déjà ; vide quand les noms n'ont aucune lettre latine. Les pages « Ajouter un employé » et
    « Ajouter un sous-traitant » proposent le même pendant la saisie
    (accounts/propose_username.js)."""
    base = ".".join(filter(None, (_plain(first_name), _plain(last_name))))[:140]
    if not base:
        return ""
    taken = set(User.objects.filter(username__startswith=base).values_list("username", flat=True))
    candidates = chain([base], (f"{base}{number}" for number in count(2)))
    return next(name for name in candidates if name not in taken)


def follow_names(field, *names: str) -> None:
    """Identifiant qui suit ces deux champs pendant la saisie (accounts/propose_username.js).
    Laissé vide, il ne bloque rien : le serveur le propose (``fill_username``)."""
    field.required = False
    field.help_text = USERNAME_PROPOSED
    field.widget.attrs["data-username-from"] = " ".join(f"id_{name}" for name in names)


def fill_username(form, username: str, *names: str) -> None:
    """Dans ``clean`` : l'identifiant laissé vide, d'après le prénom et le nom ; demandé seulement
    s'ils n'ont aucune lettre latine."""
    cleaned = form.cleaned_data
    given = [cleaned.get(name) for name in names]
    if all(given) and not cleaned.get(username) and username not in form.errors:
        cleaned[username] = propose_username(*given)
        if not cleaned[username]:
            form.add_error(username, USERNAME_MISSING)


def require_names(form) -> None:
    """Prénom et nom obligatoires (D-427) : sans eux, l'identifiant se lirait partout."""
    for name, missing in (
        ("first_name", "Indiquez le prénom."),
        ("last_name", "Indiquez le nom de famille."),
    ):
        form.fields[name].required = True
        form.fields[name].error_messages["required"] = missing


class AccountCreateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "role"]
        labels = {
            "username": "Identifiant",
            "first_name": "Prénom",
            "last_name": "Nom de famille",
            "role": "Rôle",
        }
        widgets = {
            "username": forms.TextInput(attrs=USERNAME_ATTRS),
            "first_name": forms.TextInput(attrs=NAME_ATTRS),
            "last_name": forms.TextInput(attrs=NAME_ATTRS),
        }
        help_texts = {"username": "En minuscules, sans espace (par exemple prenom.nom)."}

    password1 = ProvisionalPasswordForm.base_fields["password1"]
    password2 = ProvisionalPasswordForm.base_fields["password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        say_provisional(self)
        # Pas de choix vide « --------- » ; le rôle qui a le moins de droits d'avance (D-168).
        # Le compte neuf donne un rôle vide à ``initial`` : il faut le remplacer là.
        # Jamais le rôle « Sous-traitant » (lot F11, FR-005) : il se crée par ses pages.
        self.fields["role"].choices = STAFF_ROLE_CHOICES
        if not self.initial.get("role"):
            self.initial["role"] = Role.TECHNICIEN

    def clean_username(self):
        username = normalize_username(self.cleaned_data.get("username"))
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError(USERNAME_TAKEN)
        return username

    def clean(self):
        cleaned = super().clean()
        if is_username(cleaned.get("last_name"), cleaned.get("username")):
            self.add_error("last_name", NAME_IS_USERNAME)
        return cleaned

    def _post_clean(self):
        # Après l'écriture du compte dans ``instance`` : le mot de passe se compare à ses noms.
        super()._post_clean()
        check_passwords(self, "password1", "password2", self.instance)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.must_change_password = True
        user.is_field_worker = user.role == Role.TECHNICIEN
        if commit:
            user.save()
        return user


class AccountUpdateForm(SeenMixin, forms.ModelForm):
    """« Compte et accès » : une correction n'efface plus celle qu'une autre Direction vient
    d'enregistrer, ni ne rend un rôle retiré (recette R48-7, D-661)."""

    class Meta:
        model = User
        fields = ["first_name", "last_name", "role", "is_field_worker"]
        labels = {
            "first_name": "Prénom",
            "last_name": "Nom de famille",
            "role": "Rôle",
            "is_field_worker": "Intervient sur le terrain",
        }
        widgets = {
            "first_name": forms.TextInput(attrs=NAME_ATTRS),
            "last_name": forms.TextInput(attrs=NAME_ATTRS),
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        require_names(self)
        self.fields["role"].choices = STAFF_ROLE_CHOICES
        self.fields["role"].help_text = NEW_OFFICE_ROLE
        if editor is not None and editor.pk == self.instance.pk:
            # La Direction ne peut pas retirer son propre rôle.
            self.fields["role"].disabled = True
            self.fields["role"].help_text = "Vous ne pouvez pas modifier votre propre rôle."

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role != Role.DIRECTION and is_last_direction(self.instance):
            raise forms.ValidationError(LAST_DIRECTION, code="last_direction")
        return role

    def clean_last_name(self):
        # Le compte déjà mal saisi se corrige ici : son nom ne peut pas être gardé tel quel.
        last_name = self.cleaned_data.get("last_name")
        if is_username(last_name, self.instance.username):
            raise forms.ValidationError(NAME_IS_USERNAME, code="name_is_username")
        return last_name


# --- Double authentification (lot T2) ------------------------------------------------------
# Une saisie mal formée est une erreur du formulaire : elle ne compte pas comme code faux.

TOTP_FORMAT = "Saisissez les 6 chiffres affichés par l'application."
RECOVERY_FORMAT = (
    "Un code de secours compte 10 caractères, lettres et chiffres ; le tiret est facultatif."
)
ANY_CODE_FORMAT = "Saisissez les 6 chiffres de l'application, ou un code de secours."


def _code_input(**attrs) -> forms.TextInput:
    return forms.TextInput(attrs={"spellcheck": "false", "autocorrect": "off", **attrs})


class TotpCodeForm(forms.Form):
    code = forms.CharField(
        label="Code à 6 chiffres",
        max_length=20,
        widget=_code_input(inputmode="numeric", autocomplete="one-time-code"),
        help_text="L'application en affiche un nouveau toutes les 30\u00a0secondes.",
    )

    def clean_code(self):
        code = two_factor.normalize_totp(self.cleaned_data.get("code"))
        if code is None:
            raise forms.ValidationError(TOTP_FORMAT, code="format")
        return code


class RecoveryCodeForm(forms.Form):
    code = forms.CharField(
        label="Code de secours",
        max_length=40,
        widget=_code_input(autocomplete="off", autocapitalize="characters"),
        help_text="Avec ou sans tiret, en majuscules ou en minuscules.",
    )

    def clean_code(self):
        code = two_factor.normalize_recovery_code(self.cleaned_data.get("code"))
        if code is None:
            raise forms.ValidationError(RECOVERY_FORMAT, code="format")
        return code


class _RememberMixin(forms.Form):
    remember = forms.BooleanField(
        label="Se souvenir de cet appareil pendant 30\u00a0jours",
        required=False,
        help_text="Seulement sur un appareil personnel, jamais sur un ordinateur partagé.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Le code change toutes les 30 secondes : le curseur l'attend dès l'ouverture (R58-8).
        self.fields["code"].widget.attrs["autofocus"] = True


# La case en second : les champs suivent l'ordre inverse des classes de base.
class LoginCodeForm(_RememberMixin, TotpCodeForm):
    pass


class LoginRecoveryForm(_RememberMixin, RecoveryCodeForm):
    pass


class ConfirmCodeForm(forms.Form):
    """Confirmation avant un changement : code de l'application ou code de secours."""

    code = forms.CharField(
        label="Code de l'application ou code de secours",
        max_length=40,
        widget=_code_input(
            autocomplete="one-time-code", autocapitalize="characters", autofocus=True
        ),
    )

    def clean_code(self):
        raw = self.cleaned_data.get("code")
        code = two_factor.normalize_totp(raw)
        if code is not None:
            self.kind = two_factor.TOTP
            return code
        code = two_factor.normalize_recovery_code(raw)
        if code is not None:
            self.kind = two_factor.RECOVERY
            return code
        raise forms.ValidationError(ANY_CODE_FORMAT, code="format")
