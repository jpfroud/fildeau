"""Filtres des tableaux (lot F15, contracts/routes.md, FR-009) et envoi d'un fichier à importer.

Les filtres sont lus dans l'adresse (GET), champ par champ : une valeur inconnue ou mal écrite
est ignorée et le champ prend sa valeur par défaut, sans message ni erreur 500. Chaque tableau
ajoute ses champs à la recherche simple commune.
"""

from django import forms

SEARCH_LENGTH = 100


class FilterForm(forms.Form):
    """Filtres communs : la recherche simple de chaque tableau."""

    q = forms.CharField(label="Rechercher", required=False, max_length=SEARCH_LENGTH)
    # Aide de la recherche, propre à chaque tableau.
    search_help = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["q"].help_text = self.search_help
        # La recherche après les filtres du tableau, comme sur la page de suivi.
        self.fields["q"] = self.fields.pop("q")

    def filters(self) -> dict:
        """Valeurs des filtres : celles de l'adresse qui sont valables ; un filtre absent de
        l'adresse ou mal écrit prend sa valeur par défaut (« Tous » choisi reste « Tous »)."""
        self.is_valid()
        values = {}
        for name, field in self.fields.items():
            given = name in self.data and name not in self.errors and name in self.cleaned_data
            if given:
                values[name] = self.cleaned_data[name]
            else:
                values[name] = field.initial if field.initial is not None else ""
        values["q"] = " ".join((values.get("q") or "").split())
        return values

    @classmethod
    def shown(cls, filters: dict) -> FilterForm:
        """Le formulaire montré : les valeurs appliquées, sans aucun message d'erreur."""
        return cls(initial=filters)


def choice(label: str, choices, default: str = "") -> forms.ChoiceField:
    """Liste de choix d'un filtre ; ``default`` est la valeur d'une adresse sans ce filtre."""
    return forms.ChoiceField(label=label, choices=choices, required=False, initial=default)
