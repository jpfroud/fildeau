"""Formulaires du terrain (L3) : heures, matériel, photos, compte rendu et fin signée (F1).

Chacun porte un jeton d'envoi à usage unique (D-040) : un formulaire renvoyé après une réponse
perdue n'enregistre rien deux fois. Les règles métier sont revérifiées par ``fieldwork``.
"""

from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.core.durations import DurationField
from apps.core.seen import reopen
from apps.core.submissions import OnceForm
from apps.core.uploads import size_attrs

from . import attachments, photos
from .counted import parse_minutes
from .fieldwork import (
    MAX_QUANTITY,
    MAX_REASON,
    MAX_REPORT,
    OUTCOME_REQUIRED,
    OUTSIDE_NEEDS_DURATION,
    PROOF_REQUIRED,
    clean_report,
    continue_problems,
    proof_problems,
)
from .forms import MultipleFileField, MultipleFileInput
from .models import (
    MAX_ATTACHMENT_SIZE,
    MAX_DAY_MINUTES,
    MAX_REMARK,
    MAX_SIGNER_NAME,
    ContinueAccess,
    ContinueReason,
    VisitOutcome,
    VisitProof,
)
from .planning import short_date

UNITS = ("pce", "m", "m²", "kg", "l", "boîte", "rouleau", "lot")
# JPEG d'abord : l'iPhone convertit ses photos HEIC dans le premier type proposé (D-038).
PHOTO_TYPES = "image/jpeg,image/png,image/webp"
INCOMPLETE = reopen("Ce formulaire est incomplet : recommencez depuis sa dernière version.")
DURATION_RANGE = "Durée : entre 1 minute et 24 heures."
CENTS = Decimal("0.01")


class FieldForm(OnceForm):
    """Formulaire du terrain : un jeton d'envoi neuf à chaque affichage, exigé."""

    token = forms.UUIDField(
        widget=forms.HiddenInput,
        error_messages={"required": INCOMPLETE, "invalid": INCOMPLETE},
    )


class StartForm(FieldForm):
    pass


class WorkerField(forms.ModelMultipleChoiceField):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def label_from_instance(self, worker):
        return f"{worker.display_name} (vous)" if worker == self.user else worker.display_name


def _time_input():
    return forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class HoursForm(forms.Form):
    """Heures d'un jour : un début et une fin, ou une durée (FR-037, D-036).

    Commun au terrain et aux corrections du bureau (D-047) ; les règles métier sont revérifiées
    par les services.
    """

    day = forms.DateField(
        label="Jour",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"required": "Indiquez le jour."},
        # Sous « Jour », dont elle parle : elle était sous « En dehors des heures de travail »
        # (relecture du Safari d'iPhone, R-24).
        help_text=(
            "Si vous notez seulement une durée (par exemple une urgence de nuit), choisissez le "
            "jour où le travail a commencé."
        ),
    )
    start_time = forms.TimeField(label="Début", required=False, widget=_time_input())
    end_time = forms.TimeField(label="Fin", required=False, widget=_time_input())
    duration = DurationField(
        label="Ou une durée", required=False, help_text="Seulement sans début ni fin."
    )
    # Lot F6 (FR-004, D-260) : une durée seule ne compte en plus de la journée de base que si
    # elle est marquée ainsi ; une intervention de nuit se note en une durée marquée, au jour
    # de son début. Avec un début et une fin, la journée se compte seule : pas de marque.
    outside_hours = forms.BooleanField(label="En dehors des heures de travail", required=False)
    # Recette R10-6 : la pause de midi comprise dans la plage, retirée si la case est cochée ; la
    # page la montre et la coche d'elle-même quand la plage contient toute la pause (hours.js).
    remove_break = forms.BooleanField(label="Retirer la pause", required=False)

    def clean_duration(self) -> int | None:
        return parse_minutes(
            self.cleaned_data["duration"], maximum=MAX_DAY_MINUTES, step=1, invalid=DURATION_RANGE
        )

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        duration = cleaned.get("duration")
        if {"start_time", "end_time", "duration"} & set(self.errors):
            return cleaned
        if start is not None or end is not None:
            if start is None or end is None:
                raise ValidationError("Indiquez le début et la fin, ou une durée.")
            if duration is not None:
                raise ValidationError("Indiquez le début et la fin, ou une durée, pas les deux.")
            if end <= start:
                self.add_error(
                    "end_time",
                    "La fin doit suivre le début. Pour un travail de nuit, saisissez une durée.",
                )
            if cleaned.get("outside_hours"):
                self.add_error("outside_hours", OUTSIDE_NEEDS_DURATION)
        elif duration is None:
            raise ValidationError("Indiquez le début et la fin, ou une durée.")
        return cleaned

    def times(self) -> dict:
        """Jour et heures, tels que les services les attendent."""
        data = self.cleaned_data
        return {
            "day": data["day"],
            "start_time": data["start_time"],
            "end_time": data["end_time"],
            "duration_minutes": data["duration"],
            "outside_hours": data["outside_hours"],
            "remove_break": data["remove_break"],
        }


class TimeEntryForm(FieldForm, HoursForm):
    """Heures du terrain, pour soi et des collègues affectés (FR-037, D-036)."""

    workers = WorkerField(
        label="Pour",
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
        error_messages={"required": "Choisissez au moins un intervenant."},
    )
    from_timer = forms.BooleanField(required=False, widget=forms.HiddenInput)
    # Chronomètre commun (lot F6, R4) : l'affectation et l'heure du démarrage repris.
    timer = forms.CharField(required=False, max_length=80, widget=forms.HiddenInput)
    # Ceux que la page disait déjà notés ce jour-là (T2c-1, D-854) : recochés, c'est voulu.
    told = forms.CharField(required=False, max_length=400, widget=forms.HiddenInput)

    def __init__(self, *args, intervention, user, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["workers"]
        # Les intervenants affectés qui travaillent encore sur le terrain (D-036).
        field.queryset = (
            get_user_model()
            .objects.filter(
                assignments__intervention=intervention, is_active=True, is_field_worker=True
            )
            .order_by("last_name", "first_name", "username")
        )
        field.user = user

    def hours(self) -> dict:
        data = self.cleaned_data
        return {
            **self.times(),
            "workers": list(data["workers"]),
            "from_timer": data["from_timer"],
            "timer": data["timer"],
        }


NOT_A_NUMBER = "Quantité : un nombre, par exemple 2 ou 1,5."
NOT_POSITIVE = "La quantité doit être plus grande que 0."
NEGATIVE = "La quantité doit être 0 ou plus."
TOO_LARGE = "Cette quantité est trop grande."
TOO_PRECISE = "Quantité : deux décimales au plus."


def parse_quantity(text, *, allow_zero: bool = False) -> Decimal:
    """Lecture d'une quantité saisie, celle de la ligne de matériel (D-037, revue R6 du lot F9).

    « 1,5 » et « 1.5 », espaces et apostrophes de milliers retirés (« 1'000 », « 1 000 ») ;
    un nombre fini, deux décimales au plus, sous la borne de la ligne de matériel. Plus grande
    que 0, ou ``allow_zero`` : 0 permis, jamais négative (inventaire, stock de départ, seuil du
    dépôt). Chaque appelant garde sa règle de signe ; « -0 » se lit 0.
    """
    cleaned = str(text).strip().replace(",", ".").replace("'", "")
    try:
        value = Decimal(cleaned.replace(" ", ""))
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite():
        raise ValidationError(NOT_A_NUMBER)
    if allow_zero:
        if value < 0:
            raise ValidationError(NEGATIVE)
    elif value <= 0:
        raise ValidationError(NOT_POSITIVE)
    if value > MAX_QUANTITY:
        raise ValidationError(TOO_LARGE)
    if value != value.quantize(CENTS):
        raise ValidationError(TOO_PRECISE)
    return value.copy_abs() if value.is_zero() else value


class MaterialFields(forms.Form):
    """Une ligne de matériel, jamais de prix (FR-038, D-037) ; commune au terrain et au bureau.

    Le nom de la pièce d'abord, puis la quantité et l'unité (T-A28, D-369) : on pense d'abord à
    la pièce."""

    label = forms.CharField(
        label="Article",
        max_length=200,
        widget=forms.TextInput(attrs={"list": "libelles", "autocomplete": "off"}),
        error_messages={"required": "Indiquez l'article."},
    )
    quantity = forms.CharField(
        label="Quantité",
        max_length=12,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"}),
        error_messages={"required": "Indiquez la quantité."},
    )
    unit = forms.CharField(
        label="Unité",
        max_length=20,
        initial=UNITS[0],
        widget=forms.TextInput(attrs={"list": "unites", "autocomplete": "off"}),
    )

    def clean_quantity(self) -> Decimal:
        return parse_quantity(self.cleaned_data["quantity"])


class MaterialForm(FieldForm, MaterialFields):
    """Matériel noté sur le terrain."""


# ``hx-preserve`` : quand la page revient avec un refus, HTMX y garde le champ et ses fichiers.
PHOTO_ATTRS = {
    "accept": PHOTO_TYPES,
    "data-reduce": "",
    **size_attrs(MAX_ATTACHMENT_SIZE, images_only=True),
}
_PHOTOS = {**PHOTO_ATTRS, "hx-preserve": "true"}


class PhotoForm(FieldForm):
    """Photos de l'appareil photo (une à la fois) ou de la galerie (plusieurs) (D-038).

    Comme celles d'un chantier (D-682, D-819), la page les montre avant l'envoi et les garde après
    un refus (core/photo_pick.js) ; ``refused_photos`` : le rang des refusées dans l'envoi."""

    refused_photos: tuple[int, ...] = ()

    camera = forms.FileField(
        label="Prendre une photo",
        required=False,
        widget=forms.FileInput(attrs={**_PHOTOS, "capture": "environment"}),
    )
    gallery = MultipleFileField(
        label="Choisir des photos",
        required=False,
        widget=MultipleFileInput(attrs=dict(_PHOTOS)),
    )
    # F1 (D-197, FR-023) : facultative, la même pour les photos de cet envoi.
    label = forms.ChoiceField(
        label="Étiquette",
        choices=list(attachments.LABELS.items()),
        required=False,
        initial="",
        # Une rangée de quatre boutons de 44 px au moins (T-A3, D-369) : avec un gant, on ne
        # touche plus le choix voisin.
        widget=forms.RadioSelect(attrs={"class": "choice-row"}),
    )

    def clean(self):
        cleaned = super().clean()
        uploads = [("camera", cleaned["camera"])] if cleaned.get("camera") else []
        uploads += [("gallery", uploaded) for uploaded in cleaned.get("gallery", [])]
        if not uploads:
            if not self.errors:
                raise ValidationError("Choisissez au moins une photo.")
            return cleaned
        if len(uploads) > attachments.MAX_FILES:
            raise ValidationError(f"Envoyez {attachments.MAX_FILES} photos au plus à la fois.")
        for rank, (name, uploaded) in enumerate(uploads, 1):
            try:
                photos.check(uploaded)  # contenu et en-tête seulement : rien n'est décodé
            except ValidationError as error:
                self.refused_photos += (rank,)
                self.add_error(name, error)
        cleaned["uploads"] = uploads
        return cleaned

    def reduce(self) -> list[photos.ReducedPhoto]:
        """Photos réduites ; décodées seulement ici, une fois le jeton d'envoi et le contrôle
        « intervention ouverte » passés (revue de sécurité de L6, M1, D-065).

        Une photo illisible : ValidationError par champ, que la vue remet sous ce champ. Serveur
        occupé (un décodage à la fois, D-065) : les photos suivantes ne sont pas essayées.
        """
        reduced, errors = [], {}
        for rank, (name, uploaded) in enumerate(self.cleaned_data["uploads"], 1):
            try:
                reduced.append(photos.reduce(uploaded))
            except ValidationError as error:
                errors.setdefault(name, []).extend(error.error_list)
                if getattr(error, "code", None) == photos.BUSY:
                    break  # serveur occupé : chaque photo suivante attendrait autant
                self.refused_photos += (rank,)
        if errors:
            raise ValidationError(errors)
        return reduced


class ReportForm(FieldForm):
    """Compte rendu commun ; « base » est l'empreinte du texte affiché à l'ouverture (D-039)."""

    text = forms.CharField(
        label="Compte rendu",
        required=False,
        max_length=MAX_REPORT,
        strip=False,
        widget=forms.Textarea(attrs={"rows": 10}),
        # La dictée est dite à côté du bouton « Dicter » (T-A5), pas redite ici.
        # Phrases simples (relecture du Safari d'iPhone, R-102).
        help_text="Un seul texte pour toute l'équipe.",
    )
    base = forms.CharField(
        widget=forms.HiddenInput,
        max_length=64,
        error_messages={"required": INCOMPLETE},
    )


# Sous la légende « Signature du client » de l'écran : « Le client signe » plutôt que la redire.
PROOF_CHOICES = (
    (VisitProof.SIGNATURE, "Le client signe"),
    (VisitProof.ABSENT, VisitProof.ABSENT.label),
    (VisitProof.REFUS, VisitProof.REFUS.label),
)


class VisitForm(FieldForm):
    """« Terminer et envoyer le rapport » (F1, US1, D-191, D-194) : issue, motif de T1, preuve.

    Règles : celles de ``fieldwork`` (``continue_problems``, ``proof_problems``), revérifiées à
    l'écriture ; ici sans dessiner l'image. ``shown`` : empreinte du récapitulatif montré au
    client (D-193). La photo facultative du motif suit le parcours des photos : en-tête contrôlé
    ici, décodée seulement après le jeton d'envoi et le contrôle « intervention ouverte »
    (``reduce``, D-065).
    """

    optional_fields = ("photo", "remark")

    # Bandeau d'un envoi refusé : chaque faute, avec un lien vers sa carte (relecture du Safari
    # d'iPhone, R-97) ; le jeton et l'affichage gardent leurs lignes.
    CARDS = (
        ("heures-rapport", ("hours_start", "hours_end")),
        ("resultat", ("outcome", "kind", "access", "reason", "photo")),
        ("signature", ("proof", "strokes", "signer_name", "remark")),
    )

    def error_links(self) -> list[tuple[str, str, str]]:
        """La carte où mène chaque faute, son champ (le lien part avec elle, R13-2), sa phrase."""
        return [
            (anchor, name, str(error))
            for anchor, names in self.CARDS
            for name in names
            for error in self.errors.get(name, ())
        ]

    outcome = forms.ChoiceField(
        label="Résultat",
        choices=[choice for choice in VisitOutcome.choices if choice[0] != VisitOutcome.CONTINUE],
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        error_messages={"required": OUTCOME_REQUIRED, "invalid_choice": OUTCOME_REQUIRED},
    )
    kind = forms.ChoiceField(
        label="Motif",
        required=False,
        choices=ContinueReason.choices,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
    )
    access = forms.ChoiceField(
        label="Pourquoi l'accès est impossible",
        required=False,
        choices=ContinueAccess.choices,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
    )
    reason = forms.CharField(
        label="Précision",
        required=False,
        max_length=MAX_REASON,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=(
            "« Pièce manquante » : décrivez la pièce. Obligatoire aussi pour un autre motif ; "
            "facultative sinon."
        ),
    )
    photo = forms.FileField(
        label="Photo",
        required=False,
        widget=forms.FileInput(attrs=dict(PHOTO_ATTRS)),
        help_text="Par exemple la pièce à commander, ou l'accès fermé.",
    )
    proof = forms.ChoiceField(
        label="Preuve du client",
        choices=PROOF_CHOICES,
        widget=forms.RadioSelect(attrs={"class": "radios"}),
        error_messages={"required": PROOF_REQUIRED, "invalid_choice": PROOF_REQUIRED},
    )
    signer_name = forms.CharField(
        label="Nom de la personne qui signe",
        required=False,
        strip=False,
        widget=forms.TextInput(attrs={"maxlength": MAX_SIGNER_NAME, "autocomplete": "off"}),
    )
    remark = forms.CharField(
        label="Remarque",
        required=False,
        strip=False,
        widget=forms.Textarea(attrs={"rows": 2, "maxlength": MAX_REMARK}),
        help_text="Par exemple : avis laissé dans la boîte aux lettres.",
    )
    # Traits du doigt, normalisés par core/signature.js ; lus strictement par le serveur (R4).
    # « data-kept » : la signature reste gardée sur l'appareil tant que l'onglet vit (R10-3, D-662).
    strokes = forms.CharField(
        required=False, strip=False, widget=forms.HiddenInput(attrs={"data-kept": ""})
    )
    shown = forms.CharField(
        widget=forms.HiddenInput,
        max_length=64,
        error_messages={"required": INCOMPLETE, "max_length": INCOMPLETE},
    )
    # Heures du travail encore en marche (recette R10-5) : déjà remplies depuis « Démarrer »,
    # corrigeables, enregistrées avec le rapport. Le champ ``hours_timer`` ne vient que quand
    # la page les montre ; alors le début et la fin sont obligatoires.
    # Dans la carte « Heures » du récapitulatif, hors de la balise du formulaire : ``form``.
    hours_timer = forms.CharField(
        required=False, max_length=80, widget=forms.HiddenInput(attrs={"form": "rapport"})
    )
    hours_start = forms.TimeField(
        label="Début",
        required=False,
        widget=forms.TimeInput(attrs={"type": "time", "form": "rapport"}, format="%H:%M"),
    )
    hours_end = forms.TimeField(
        label="Fin",
        required=False,
        widget=forms.TimeInput(attrs={"type": "time", "form": "rapport"}, format="%H:%M"),
    )
    hours_break = forms.BooleanField(
        label="Retirer la pause",
        required=False,
        widget=forms.CheckboxInput(attrs={"form": "rapport"}),
    )

    def __init__(self, *args, next_day=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Travail prévu sur plusieurs jours, avant le dernier (recette R14-1, D-756) : premier
        # choix, coché d'avance, « Continue mardi 05.01, comme prévu », sans motif demandé.
        if next_day is not None:
            self.fields["outcome"].choices = [
                (VisitOutcome.CONTINUE, f"Continue {short_date(next_day)}, comme prévu"),
                *self.fields["outcome"].choices,
            ]
            self.initial.setdefault("outcome", VisitOutcome.CONTINUE)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("hours_timer"):
            for field in ("hours_start", "hours_end"):
                if cleaned.get(field) is None and field not in self.errors:
                    self.add_error(field, "Indiquez l'heure, ou corrigez-la.")
        if cleaned.get("outcome") == VisitOutcome.A_POURSUIVRE:
            kind = cleaned.get("kind", "")
            if kind != ContinueReason.ACCES_IMPOSSIBLE:
                cleaned["access"] = ""  # choisie puis motif changé : ignorée
            reason = clean_report(cleaned.get("reason", ""))
            for field, message in continue_problems(
                kind, cleaned.get("access", ""), reason
            ).items():
                if field not in self.errors:
                    self.add_error(field, message)
            if cleaned.get("photo"):
                try:
                    photos.check(cleaned["photo"])  # contenu et en-tête seulement
                except ValidationError as error:
                    self.add_error("photo", error)
            if cleaned.get("access") == ContinueAccess.OCCUPANT_ABSENT:
                self._occupant_absent(cleaned)
        if "proof" in cleaned:
            problems, _ = proof_problems(
                cleaned["proof"],
                cleaned.get("signer_name", ""),
                cleaned.get("remark", ""),
                cleaned.get("strokes", ""),
                draw=False,
            )
            for field, message in problems.items():
                if field not in self.errors:
                    self.add_error(field, message)
        return cleaned

    def _occupant_absent(self, cleaned) -> None:
        """« Occupant absent » vaut « Client absent » (recette R13-5, D-810) : la signature n'est
        pas redemandée ; ce qui en restait à l'écran n'est pas enregistré."""
        for field in ("proof", "signer_name", "strokes"):
            self.errors.pop(field, None)
        cleaned |= {"proof": VisitProof.ABSENT, "signer_name": "", "strokes": ""}

    def reduce(self) -> photos.ReducedPhoto | None:
        """Photo du motif réduite, ou None ; ValidationError sous le champ si elle est illisible
        ou si le serveur est occupé (un décodage à la fois, D-065)."""
        photo = self.cleaned_data.get("photo")
        if not photo:
            return None
        try:
            return photos.reduce(photo)
        except ValidationError as error:
            raise ValidationError({"photo": error.error_list}) from error

    @property
    def sent_files(self) -> bool:
        """Une photo a été envoyée : le navigateur ne la garde pas si la page revient."""
        return self.is_bound and bool(self.files)
