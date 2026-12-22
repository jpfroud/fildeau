"""Formulaires de bexio (lot F13) : aide et erreurs sous chaque champ, en français."""

from django import forms

from apps.directory.forms import PhoneField


class ContactCreateForm(forms.Form):
    """Contact créé dans bexio à partir de la fiche d'un demandeur (FR-012), relu par le bureau."""

    optional_fields = ("street", "number", "postcode", "city", "mail", "phone")

    person = forms.TypedChoiceField(
        label="Type de contact",
        choices=((False, "Entreprise"), (True, "Personne")),
        coerce=lambda value: value in (True, "True"),
        widget=forms.RadioSelect(attrs={"class": "radios"}),
    )
    name = forms.CharField(
        label="Nom",
        max_length=200,
        help_text="Tel qu'il doit apparaître sur la facture.",
    )
    street = forms.CharField(label="Rue", max_length=100, required=False)
    number = forms.CharField(label="Numéro", max_length=20, required=False)
    postcode = forms.CharField(
        label="NPA",
        max_length=10,
        required=False,
        help_text="Quatre chiffres en Suisse.",
    )
    city = forms.CharField(label="Localité", max_length=100, required=False)
    mail = forms.EmailField(label="E-mail", required=False)
    phone = PhoneField(label="Téléphone", max_length=50, required=False)
    confirm = forms.BooleanField(
        label="Créer quand même : aucun de ces contacts n'est le bon",
        required=False,
    )

    def offer_confirm(self, homonyms) -> None:
        """« Créer quand même » seulement sous des homonymes montrés (QA du kit, 22.12.2026)."""
        if not homonyms:
            del self.fields["confirm"]
