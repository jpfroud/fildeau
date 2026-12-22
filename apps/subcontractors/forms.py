"""Formulaires du bureau pour les sous-traitants (lot F11 ; FR-003, FR-004, D-300, D-305).

Formulaires simples, sans ``ModelForm`` : aucun champ du compte n'est lu dans le POST hors de
cette liste, si bien qu'un rôle ou un droit ajouté à la main n'a aucun effet (TM-074).
"""

from django import forms
from django.contrib.auth import password_validation
from django.utils import timezone

from apps.accounts.forms import (
    NAME_ATTRS,
    NAME_IS_USERNAME,
    USERNAME_ATTRS,
    ProvisionalPasswordForm,
    is_username,
)
from apps.accounts.models import COMPANY_NAME_EMPTY, Company, User, normalize_username
from apps.core.normalize import name_key

from .services import CompanyChoice, latest_access_end

COMPANY_CHOICE = (
    "Choisissez une entreprise du répertoire ou tapez le nom d'une nouvelle entreprise "
    "(pas les deux)."
)


def access_rule(today) -> str:
    return (
        f"Choisissez une fin d'accès entre aujourd'hui et le "
        f"{latest_access_end(today):%d.%m.%Y} (366 jours au plus)."
    )


class SubcontractorForm(forms.Form):
    """Noms, coordonnées, entreprise et fin d'accès (ajout et modification)."""

    optional_fields = ("telephone", "email", "metier")

    prenom = forms.CharField(
        label="Prénom", max_length=150, widget=forms.TextInput(attrs=NAME_ATTRS)
    )
    nom = forms.CharField(
        label="Nom de famille", max_length=150, widget=forms.TextInput(attrs=NAME_ATTRS)
    )
    telephone = forms.CharField(label="Téléphone", max_length=30, required=False)
    # 254 : la colonne du compte (le validateur de Django admet 320 caractères).
    email = forms.EmailField(label="E-mail", max_length=254, required=False)
    entreprise = forms.ModelChoiceField(
        label="Entreprise du répertoire",
        queryset=Company.objects.order_by("name_key"),
        required=False,
        empty_label="Choisir…",
    )
    nouvelle_entreprise = forms.CharField(
        label="Ou nouvelle entreprise",
        max_length=120,
        required=False,
        help_text="Son nom ; une entreprise déjà connue sous ce nom est reprise.",
    )
    metier = forms.CharField(
        label="Métier de la nouvelle entreprise", max_length=80, required=False
    )
    fin_acces = forms.DateField(
        label="Fin d'accès",
        help_text="Dernier jour inclus ; le lendemain à 0 h, il ne peut plus se connecter.",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def __init__(self, *args, current_end=None, username=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.username = username
        # Une fin d'accès inchangée reste permise, même passée : seule une date saisie suit
        # la règle (FR-004).
        self.current_end = current_end
        self.today = timezone.localdate()
        field = self.fields["fin_acces"]
        rule = access_rule(self.today)
        field.error_messages.update(required=rule, invalid=rule)
        earliest = min(self.today, current_end) if current_end else self.today
        field.widget.attrs.update(
            min=earliest.isoformat(), max=latest_access_end(self.today).isoformat()
        )

    def clean_nouvelle_entreprise(self):
        return " ".join((self.cleaned_data.get("nouvelle_entreprise") or "").split())

    def clean_metier(self):
        return " ".join((self.cleaned_data.get("metier") or "").split())

    def clean_fin_acces(self):
        value = self.cleaned_data["fin_acces"]
        if value != self.current_end and not (self.today <= value <= latest_access_end(self.today)):
            raise forms.ValidationError(access_rule(self.today))
        return value

    def _username(self) -> str | None:
        return self.username

    def clean(self):
        cleaned = super().clean()
        if is_username(cleaned.get("nom"), self._username()):
            self.add_error("nom", NAME_IS_USERNAME)
        chosen, typed = cleaned.get("entreprise"), cleaned.get("nouvelle_entreprise", "")
        if "entreprise" in self.errors:
            return cleaned
        if (chosen is None) == (not typed):
            self.add_error("entreprise", COMPANY_CHOICE)
        elif typed and not name_key(typed):
            self.add_error("nouvelle_entreprise", COMPANY_NAME_EMPTY)
        return cleaned

    def company(self) -> CompanyChoice:
        data = self.cleaned_data
        return CompanyChoice(data["entreprise"], data["nouvelle_entreprise"], data["metier"])

    def values(self) -> dict:
        data = self.cleaned_data
        return {
            "first_name": data["prenom"].strip(),
            "last_name": data["nom"].strip(),
            "phone": data["telephone"].strip(),
            "email": data["email"],
            "access_ends_on": data["fin_acces"],
        }


class SubcontractorCreateForm(SubcontractorForm):
    """Ajout : identifiant et mot de passe provisoire en plus (règles des comptes)."""

    identifiant = forms.CharField(
        label="Identifiant",
        max_length=150,
        validators=[User.username_validator],
        help_text="En minuscules, sans espace (par exemple prenom.nom).",
        widget=forms.TextInput(attrs=USERNAME_ATTRS),
    )
    mot_de_passe1 = ProvisionalPasswordForm.base_fields["password1"]
    mot_de_passe2 = ProvisionalPasswordForm.base_fields["password2"]

    field_order = [
        "prenom",
        "nom",
        "identifiant",
        "telephone",
        "email",
        "entreprise",
        "nouvelle_entreprise",
        "metier",
        "fin_acces",
        "mot_de_passe1",
        "mot_de_passe2",
    ]

    def _username(self) -> str | None:
        return self.cleaned_data.get("identifiant")

    def clean_identifiant(self):
        username = normalize_username(self.cleaned_data.get("identifiant"))
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Cet identifiant existe déjà.")
        return username

    def clean(self):
        cleaned = super().clean()
        first, second = cleaned.get("mot_de_passe1"), cleaned.get("mot_de_passe2")
        if first and second and first != second:
            self.add_error("mot_de_passe2", "Les deux mots de passe ne sont pas identiques.")
        elif first:
            someone = User(
                username=cleaned.get("identifiant") or "",
                first_name=cleaned.get("prenom") or "",
                last_name=cleaned.get("nom") or "",
                email=cleaned.get("email") or "",
            )
            try:
                password_validation.validate_password(first, someone)
            except forms.ValidationError as error:
                self.add_error("mot_de_passe1", error)
        return cleaned

    def values(self) -> dict:
        data = self.cleaned_data
        return super().values() | {
            "username": data["identifiant"],
            "password": data["mot_de_passe1"],
        }
