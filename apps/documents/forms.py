"""Formulaires de la rubrique « Documents » (lot F8 ; FR-004 à FR-008, D-285, D-289).

Le rattachement se choisit parmi des choix proposés par la page : depuis une fiche, l'objet et
ses parents ; depuis la rubrique, « Notre entreprise », ou une intervention, un chantier ou un
immeuble trouvé en tapant (``places``, D-692), relu ici sous les droits de la personne. Le
service refait chaque contrôle.
"""

from django import forms

from apps.interventions.forms import MultipleFileField, MultipleFileInput
from apps.interventions.models import Intervention
from apps.worksites.models import Worksite

from . import places as search
from . import targets
from .files import ACCEPT
from .models import MAX_LABEL
from .services import PRICES_STAY_IN_OFFICE

OFFICE_ONLY = "bureau"
TEAM = "equipe"
VISIBILITY = [(OFFICE_ONLY, "Bureau seulement"), (TEAM, "Montré à l'équipe")]
# Qui verra un document montré à l'équipe (lot L5, C-G2, FR-034 ; règles de ``access``).
# Une phrase selon le rattachement possible (R-64) : la rubrique, une adresse (immeuble, lieu),
# une intervention et son adresse.
WHO_SEES = (
    "Montré à l'équipe : pour notre entreprise, tous les techniciens ; sinon, ceux qui "
    "travaillent à cet endroit."
)
WHO_SEES_PLACE = "Montré à l'équipe : les techniciens qui travaillent à cette adresse."
WHO_SEES_JOB = (
    "Montré à l'équipe : les techniciens de cette intervention ; sur l'immeuble ou le lieu, "
    "ceux qui travaillent à cette adresse."
)
# Une ligne, même au téléphone (R-63, D-409) : ce qui se choisit et la limite qu'on dépasse le plus
# souvent. Les autres limites sont dites par le message de refus (``files``, ``services``).
FILES_HINT = "PDF, photo, tableur, ou vidéo de 50 Mo au plus."


def rubric_choices(label: str) -> list:
    """Depuis la rubrique : l'entreprise, ou un objet trouvé en tapant (``label``)."""
    # « Notre entreprise » (C-G12, décision 23) : ailleurs, « Entreprise » est une autre société.
    return [(targets.COMPANY, "Notre entreprise"), (targets.SEARCH, label)]


class DocumentForm(forms.Form):
    optional_fields = ("libelle",)
    rattachement = forms.ChoiceField(
        label="Rattaché à",
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        error_messages={"required": "Choisissez où ranger le document."},
    )
    # « Rattaché à » en tapant (D-692) : la clé de la ligne touchée, ou le texte tapé. Le gabarit
    # ``_place.html`` dessine les deux.
    recherche = forms.CharField(
        label="Numéro, rue ou nom", required=False, max_length=search.MAX_TYPED
    )
    choix = forms.CharField(required=False, max_length=40, widget=forms.HiddenInput)
    # Ordre et mots communs avec le formulaire d'un chantier (C-G11) : fichiers, plan ou
    # document, titre, contient des prix, qui le voit ; « Rattaché à » reste ici (D-538).
    plan = forms.BooleanField(
        label="C'est un plan", required=False, help_text="Pour un PDF ou une image."
    )
    libelle = forms.CharField(
        label="Titre",  # une seule règle, « Titre » (R-65)
        required=False,
        max_length=MAX_LABEL,
        help_text="Sinon, le nom du fichier sert de titre.",
    )
    prix = forms.BooleanField(
        label="Contient des prix",
        required=False,
        help_text="Un document qui contient des prix reste au bureau.",
        # Coché, « Bureau seulement » est choisi tout de suite (core/field.js).
        widget=forms.CheckboxInput(attrs={"data-office-only": "visibilite"}),
    )
    visibilite = forms.ChoiceField(
        label="Visibilité",
        choices=VISIBILITY,
        initial=OFFICE_ONLY,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        help_text=WHO_SEES,
    )

    # « Ajouter » range aussi dans un chantier ; un document déjà rangé n'y passe pas (D-289).
    worksites = True

    def __init__(self, *args, user, places=None, rubric=None, **kwargs):
        """``user`` : la personne, dont les droits limitent la recherche ; ``places`` : l'objet
        d'une fiche et ses parents (``targets.with_parents``) ; ``rubric`` : ajoute « Notre
        entreprise » et la recherche (par défaut, seulement sans ``places``). Le premier choix est
        coché d'emblée, sauf valeur initiale donnée."""
        super().__init__(*args, **kwargs)
        self.user = user
        self.places = {targets.key(place): place for place in places or []}
        rubric = not self.places if rubric is None else rubric
        choices = [(key, targets.label(place)) for key, place in self.places.items()]
        if rubric:
            offered = rubric_choices(self.search_label())
            choices += [choice for choice in offered if choice[0] not in self.places]
        self.fields["rattachement"].choices = choices
        self.fields["rattachement"].initial = self.initial.get("rattachement", choices[0][0])
        # Un seul rattachement possible (A-F24) : une phrase le dit au lieu d'un rond déjà coché ;
        # la valeur part en champ caché et reste contrôlée comme un choix.
        self.single_place = choices[0][1] if len(choices) == 1 else ""
        if self.single_place:
            self.fields["rattachement"].widget = forms.HiddenInput()
        if not rubric:
            del self.fields["recherche"], self.fields["choix"]
        if self.places:
            jobs = any(isinstance(place, Intervention) for place in self.places.values())
            self.fields["visibilite"].help_text = WHO_SEES_JOB if jobs else WHO_SEES_PLACE

    def search_label(self) -> str:
        return "Intervention, chantier ou immeuble"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("visibilite") == TEAM and cleaned.get("prix"):
            self.add_error("prix", PRICES_STAY_IN_OFFICE)
        choice = cleaned.get("rattachement")
        if choice in self.places:
            cleaned["target"] = self.places[choice]
        elif choice == targets.COMPANY:
            cleaned["target"] = None
        elif choice == targets.SEARCH and "recherche" in cleaned:
            target, refusal = search.read(
                self.user,
                key=cleaned.get("choix", ""),
                typed=cleaned["recherche"],
                worksites=self.worksites,
            )
            if refusal:
                self.add_error("recherche", refusal)
            cleaned["target"] = target
        return cleaned

    @property
    def picker(self):
        """« Rattaché à » en tapant, tel que la page le montre : la ligne touchée reste après un
        refus ailleurs dans le formulaire ; sinon le texte tapé, ses lignes et le refus."""
        errors = self.errors.get("recherche", [])
        key = self["choix"].value() if self.is_bound else ""
        target = search.find(self.user, key) if key else None
        if isinstance(target, Worksite) and not self.worksites:
            target = None
        return search.picker(
            self.user,
            target=target,
            typed=self["recherche"].value() if self.is_bound else "",
            errors=errors,
            worksites=self.worksites,
        )

    @property
    def team_visible(self) -> bool:
        return self.cleaned_data.get("visibilite") == TEAM


class AddForm(DocumentForm):
    fichiers = MultipleFileField(
        label="Choisir des fichiers",
        help_text=FILES_HINT,
        error_messages={"required": "Choisissez au moins un fichier."},
        widget=MultipleFileInput(attrs={"accept": ACCEPT, "class": "upload-files"}),
    )

    field_order = ["fichiers", "rattachement", "recherche", "plan", "libelle", "prix", "visibilite"]

    def clean_fichiers(self):
        files = self.cleaned_data.get("fichiers") or []
        if not files:
            raise forms.ValidationError("Choisissez au moins un fichier.")
        return files


class EditForm(DocumentForm):
    """Modifier un document (FR-008) : son rattachement, ses parents, l'entreprise, ou une autre
    intervention ou un autre immeuble trouvé en tapant ; « C'est un plan » seulement pour un PDF
    ou une image."""

    worksites = False

    def __init__(self, *args, document, **kwargs):
        current = document.target
        initial = {
            "rattachement": targets.key(current),
            "libelle": document.label,
            "plan": document.is_plan,
            "visibilite": TEAM if document.team_visible else OFFICE_ONLY,
            "prix": document.has_prices,
        }
        super().__init__(
            *args, places=targets.with_parents(current), rubric=True, initial=initial, **kwargs
        )
        if document.is_video or document.is_spreadsheet:
            del self.fields["plan"]
        if document.is_spreadsheet:
            # Un tableur reste au bureau (D-489) : un autre choix envoyé est refusé.
            self.fields["visibilite"].choices = [(OFFICE_ONLY, "Bureau seulement")]
            self.fields["visibilite"].help_text = "Un tableur n'est jamais montré à l'équipe."

    def search_label(self) -> str:
        return "Autre intervention ou immeuble" if self.places else "Intervention ou immeuble"
