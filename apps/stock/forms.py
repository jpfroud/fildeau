"""Formulaires du dépôt (spec 017) : quantités lues comme la ligne de matériel de la V1
(``parse_quantity``), aucun champ de prix (D-106)."""

from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.html import format_html

from apps.core.seen import SeenMixin
from apps.core.submissions import OnceForm
from apps.interventions.forms_field import (
    INCOMPLETE,
    NOT_A_NUMBER,
    TOO_PRECISE,
    FieldForm,
    parse_quantity,
)

from . import display, services
from .models import (
    MAX_FAMILY,
    MAX_LOCATION,
    MAX_NAME,
    MAX_NOTE,
    MAX_UNIT,
    UNITS,
    Article,
    Family,
)

CHOOSE_ARTICLE = "Choisissez un article."
CHOOSE_TARGET = "Choisissez pour quoi : une intervention, un chantier ou rien de précis."

# « Pour » d'une prise : « rien », « intervention-<numéro> » ou « chantier-<numéro> ».
NOTHING = "rien"
NOTHING_LABEL = "Rien de précis"
FOR_INTERVENTION = "intervention"
FOR_WORKSITE = "chantier"


def read_quantity(text: str, unit: str, *, allow_zero: bool = False) -> Decimal:
    """Une quantité saisie dans cette unité : lue comme la ligne de matériel, et un nombre entier
    pour ce qui se compte (D-690). « 1,5 » ou « deux » boîtes ont alors la même réponse : l'exemple
    du message commun, « 2 ou 1,5 », n'irait pas."""
    whole = display.whole_only(unit)
    try:
        value = parse_quantity(text, allow_zero=allow_zero)
    except ValidationError as error:
        if whole and error.message in (NOT_A_NUMBER, TOO_PRECISE):
            raise ValidationError(whole) from None
        raise
    if display.whole_refusal(value, unit):
        raise ValidationError(whole)
    return value


def _suit(field: forms.Field, unit: str) -> None:
    """Le clavier du téléphone et la réponse à un champ vide suivent l'unité (D-690)."""
    whole = display.whole_only(unit)
    field.widget.attrs["inputmode"] = "numeric" if whole else "decimal"
    field.error_messages["required"] = whole or NOT_A_NUMBER


class TakeForm(FieldForm):
    """« J'ai pris » (FR-008) : l'article choisi et son unité vue à l'ouverture (revue R3), la
    quantité, et pour quoi ; un jeton neuf à chaque affichage (FR-013)."""

    article = forms.IntegerField(
        widget=forms.HiddenInput,
        error_messages={"required": CHOOSE_ARTICLE, "invalid": CHOOSE_ARTICLE},
    )
    unit = forms.CharField(
        widget=forms.HiddenInput,
        max_length=20,
        error_messages={"required": INCOMPLETE, "max_length": INCOMPLETE},
    )
    quantity = forms.CharField(
        label="Quantité",
        max_length=12,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        error_messages={"required": NOT_A_NUMBER},
    )
    pour = forms.CharField(max_length=40, required=True, error_messages={"required": CHOOSE_TARGET})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _suit(self.fields["quantity"], str(self["unit"].value() or ""))

    def show(self, unit: str) -> None:
        """La page affiche et renvoie l'unité actuelle de l'article : changée pendant la saisie,
        le refus le dit une fois, et l'envoi suivant porte la nouvelle (revue R3)."""
        changed = self.is_bound and self.data.get("unit") not in ("", None, unit)
        if changed and services.UNIT_CHANGED not in self.errors.get("quantity", ()):
            # Même à côté d'une autre erreur, sinon l'envoi suivant passerait sans le dire (D-891).
            self.add_error("quantity", services.UNIT_CHANGED)
        self["quantity"].label = f"Quantité ({display.unit_text(2, unit)})"
        _suit(self.fields["quantity"], unit)
        if self.is_bound:
            self.data = self.data.copy()
            self.data["unit"] = unit

    def clean_quantity(self) -> Decimal:
        return read_quantity(self.cleaned_data["quantity"], self.cleaned_data.get("unit", ""))

    def clean_pour(self) -> tuple[str, str]:
        value = self.cleaned_data["pour"]
        if value == NOTHING:
            return NOTHING, ""
        kind, _, number = value.partition("-")
        if kind not in (FOR_INTERVENTION, FOR_WORKSITE) or not number:
            raise ValidationError(CHOOSE_TARGET)
        return kind, number


# Bureau (US2 ; R8) --------------------------------------------------------------------------

# Unités du dépôt, en liste (F8) : plus de « pce », « pièce » et « pcs » pour la même chose.
# Un article ancien garde la sienne si elle n'y est pas (ArticleEditForm).
UNIT_LABELS = {"pce": "pce (pièces)", "m": "m (mètres)", "kg": "kg (kilos)", "l": "l (litres)"}
UNIT_CHOICES = [
    ("", "Choisissez l'unité"),
    *((unit, UNIT_LABELS.get(unit, unit)) for unit in UNITS),
]


LOW_AT = "Quand le stock descend à ce nombre, l'article passe « À racheter »."


def _no_money(value: str) -> str:
    """Nom, famille, unité et emplacement sont lus par le terrain (D-290)."""
    if services.has_money(value):
        raise ValidationError(services.MONEY)
    return value


class FamilyForm(forms.Form):
    name = forms.CharField(
        label="Nom de la famille",
        max_length=MAX_FAMILY,
        widget=forms.TextInput(attrs={"placeholder": "Nom de la famille"}),
        error_messages={
            "required": "Indiquez le nom.",
            "max_length": f"Le nom de la famille fait {MAX_FAMILY} caractères au plus.",
        },
    )

    def clean_name(self) -> str:
        return _no_money(self.cleaned_data["name"])


class FamilyRenameForm(SeenMixin, FamilyForm):
    """Renommer une famille : la deuxième personne n'efface pas le nom de la première (D-661)."""


class ArticleForm(forms.Form):
    """Article du bureau (FR-002, FR-003) : famille, nom, unité, stock de départ, seuil,
    emplacement ; aucun prix (D-106)."""

    optional_fields = ("threshold", "location")

    family = forms.ModelChoiceField(
        label="Famille",
        queryset=Family.objects.order_by("name"),
        empty_label="Choisissez une famille",
        error_messages={
            "required": "Choisissez une famille.",
            "invalid_choice": "Choisissez une famille de la liste.",
        },
    )
    name = forms.CharField(
        label="Nom",
        max_length=MAX_NAME,
        error_messages={
            "required": "Indiquez le nom.",
            "max_length": f"Le nom de l'article fait {MAX_NAME} caractères au plus.",
        },
    )
    unit = forms.ChoiceField(
        label="Unité",
        choices=UNIT_CHOICES,
        error_messages={
            "required": "Choisissez l'unité.",
            "invalid_choice": "Choisissez une unité de la liste.",
        },
    )
    quantity = forms.CharField(
        label="Stock de départ",
        max_length=12,
        initial="0",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        error_messages={"required": NOT_A_NUMBER},
    )
    threshold = forms.CharField(
        label="Seuil d'alerte",
        required=False,
        max_length=12,
        help_text=LOW_AT,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
    )
    location = forms.CharField(
        label="Emplacement",
        required=False,
        max_length=MAX_LOCATION,
        help_text="Par exemple « Étagère 3 ».",
        error_messages={
            "max_length": f"L'emplacement fait {MAX_LOCATION} caractères au plus.",
        },
    )

    def clean_name(self) -> str:
        return _no_money(self.cleaned_data["name"])

    def clean_location(self) -> str:
        return _no_money(self.cleaned_data["location"])

    def clean_quantity(self) -> Decimal:
        return self._read(self.cleaned_data["quantity"])

    def clean_threshold(self) -> Decimal | None:
        text = self.cleaned_data["threshold"]
        return self._read(text) if text.strip() else None

    def _read(self, text: str) -> Decimal:
        """Dans l'unité choisie juste au-dessus."""
        return read_quantity(text, self.cleaned_data.get("unit", ""), allow_zero=True)


class ArticleEditForm(SeenMixin, ArticleForm):
    """Modification (FR-006). Le stock ne se corrige pas ici, sauf quand l'unité change (R51-5,
    D-693) : 4 mètres ne sont pas 4 rouleaux. La page redemande alors le stock et le seuil dans la
    nouvelle : aussitôt avec HTMX (``unit``, l'unité choisie), sinon à l'envoi."""

    # Le stock bouge sans cesse ; ``last_movement`` le garde, comme pour un inventaire (FR-023).
    not_seen = ("stock", "counted_in", "last_movement")

    def __init__(self, data=None, *, article: Article, unit: str = ""):
        chosen = data.get("unit", "") if data is not None else unit
        known = chosen in (*UNITS, article.unit)
        self.recount = known and chosen != article.unit and services.recounts(article)
        # Sans script, l'envoi arrive avant ces questions : son seuil est encore dans l'ancienne.
        self.unasked = self.recount and data is not None and data.get("counted_in") != chosen
        before = "" if article.threshold is None else display.quantity_text(article.threshold)
        if self.unasked:
            data = data.copy()
            data["counted_in"], data["stock"], data["threshold"] = chosen, "", ""
            data["last_movement"] = services.last_movement(article)
        super().__init__(
            data,
            initial={
                "family": article.family_id,
                "name": article.name,
                "unit": article.unit,
                "threshold": before,
                "location": article.location,
            },
        )
        del self.fields["quantity"]
        if article.unit not in UNITS:
            # Unité d'avant la liste (F8) : gardée pour cet article, sans en créer d'autres.
            old = (article.unit, article.unit)
            self.fields["unit"].choices = [*self.fields["unit"].choices, old]
        self.fields["unit"].widget.attrs |= {
            "hx-get": reverse("stock:article_edit", args=[article.pk]),
            "hx-target": "#unit-fields",
            "hx-sync": "this:replace",
        }
        _suit(self.fields["threshold"], chosen if self.recount else article.unit)
        if self.recount:
            self._ask_again(article, chosen, before)

    def _ask_again(self, article: Article, unit: str, threshold: str) -> None:
        """Le stock et le seuil, vides, avec ce qu'ils étaient. L'aide d'un champ s'écrit telle
        quelle dans la page : ``format_html`` échappe une unité venue d'une liste importée."""
        name = display.unit_name(unit)
        was = display.amount_text(article.quantity, article.unit)
        stock = self.fields["stock"] = forms.CharField(
            label=f"Stock en {name}",
            max_length=12,
            required=not self.unasked,
            help_text=format_html("Avant : {}. Comptez le stock en {}.", was, name),
            widget=forms.TextInput(attrs={"autocomplete": "off"}),
        )
        _suit(stock, unit)
        limit = self.fields["threshold"]
        limit.label = f"Seuil d'alerte en {name}"
        if threshold:
            was = display.amount_text(article.threshold, article.unit)
            limit.help_text = format_html("Avant : {}. {}", was, LOW_AT)
        self.fields["counted_in"] = forms.CharField(widget=forms.HiddenInput, initial=unit)
        self.fields["last_movement"] = forms.IntegerField(
            widget=forms.HiddenInput, min_value=0, initial=services.last_movement(article)
        )
        self.order_fields(("family", "name", "unit", "stock", "threshold", "location"))
        if not self.is_bound:
            self.initial["threshold"] = ""

    def clean_unit(self) -> str:
        if self.unasked:
            raise ValidationError(services.COUNT_AGAIN)
        return self.cleaned_data["unit"]

    def clean_stock(self) -> Decimal | None:
        return None if self.unasked else self._read(self.cleaned_data["stock"])


# Entrées et inventaires (US4) ---------------------------------------------------------------


class _MovementForm(forms.Form):
    """Quantité, note facultative et unité vue à l'ouverture de l'écran (revue R3)."""

    quantity = forms.CharField(
        max_length=12,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        error_messages={"required": NOT_A_NUMBER},
    )
    note = forms.CharField(
        label="Note",
        required=False,
        max_length=MAX_NOTE,
        error_messages={"max_length": f"La note fait {MAX_NOTE} caractères au plus."},
    )
    unit = forms.CharField(
        widget=forms.HiddenInput,
        max_length=MAX_UNIT,
        error_messages={"required": INCOMPLETE, "max_length": INCOMPLETE},
    )

    def __init__(self, *args, unit: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self.counted_in = unit
        shown = display.unit_text(2, unit)
        self.fields["quantity"].label = f"{self.quantity_label} ({shown})" if unit else ""
        _suit(self.fields["quantity"], unit)


class EntryForm(OnceForm, _MovementForm):
    """Entrée (FR-022) : plus grande que 0."""

    optional_fields = ("note",)

    quantity_label = "Quantité livrée"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["note"].help_text = "Par exemple « Livraison »."

    def clean_quantity(self) -> Decimal:
        return read_quantity(self.cleaned_data["quantity"], self.counted_in)


class CountForm(_MovementForm):
    """Inventaire (FR-023) : 0 ou plus ; le dernier mouvement vu à l'ouverture."""

    optional_fields = ("note",)

    quantity_label = "Quantité comptée"
    last_movement = forms.IntegerField(widget=forms.HiddenInput, min_value=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["note"].help_text = "Par exemple « Inventaire de fin d'année »."

    def clean_quantity(self) -> Decimal:
        return read_quantity(self.cleaned_data["quantity"], self.counted_in, allow_zero=True)


# Réglage de la Direction (US3) ----------------------------------------------------------------


class SettingsForm(SeenMixin, forms.Form):
    """Paramètres › Dépôt (FR-023, D-293)."""

    notify_each_take = forms.BooleanField(
        label="Prévenir la Direction à chaque prise",
        required=False,
        help_text=(
            "Plusieurs prises de suite\u00a0: une seule notification, tant qu'elle n'est pas lue."
        ),
    )
