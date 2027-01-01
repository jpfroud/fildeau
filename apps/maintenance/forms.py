"""Saisie d'un entretien (US1, US3 ; FR-001 à FR-004, FR-019 ; revue technique R13).

- Lieu : un lieu du répertoire, choisi depuis sa fiche (``?lieu=``) ou par la recherche de la
  page ; sinon une adresse et un lieu saisis avec les champs et les contrôles de la saisie d'une
  demande (« Ajouter cette adresse », D-431), repris s'ils sont connus, créés à l'enregistrement.
- Demandeur : choisi dans les propositions, ou saisi, comme la saisie d'une demande de la V1
  (repris s'il est connu, sinon créé à l'enregistrement, D-023) ; la régie de l'immeuble est
  proposée d'avance.
- Rythme (« mois » au départ, D-431), prochaine échéance (aujourd'hui ou plus tard quand elle
  change), fin, délai, intervenants habituels (comptes actifs du terrain).

Rythme changé (R08-2, D-776) : la prochaine échéance se recompte depuis la dernière servie, tant
que personne n'en a écrit une autre (``next_due``) ; changée à la main, elle vaut.

Chaque erreur est écrite en français simple, à côté de son champ, jamais une erreur de la base.
"""

from dataclasses import dataclass, replace
from datetime import date

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.submissions import OnceForm
from apps.directory import normalize, pickers
from apps.directory import services as directory
from apps.directory.forms import PhoneField
from apps.directory.models import Building, Location, LocationKind, Requester, RequesterKind
from apps.interventions.forms import DirectoryChoices, RequestForm
from apps.interventions.models import MAX_SUBJECT
from apps.interventions.planning import name_order
from apps.interventions.text import squeeze

from . import schedule, services
from .models import DEFAULT_LEAD_DAYS, MAX_EVERY, MAX_LEAD_DAYS, Unit

KIND_CHOICES = [("", "Choisir…"), *RequesterKind.choices]
REQUESTER_DETAILS = ("name", "kind", "phone", "email")
GONE = "Ce demandeur n'est plus dans le répertoire : recherchez-le à nouveau."
LOCATION_MISSING = "Choisissez le lieu de l'entretien."
# La même phrase dans l'aperçu et au refus (R08-7).
PAST_DUE = "Cette date est passée : mettez aujourd'hui pour une visite en retard."
# Paramètre de « Ajouter cette adresse » dans l'adresse de la page, puis champ caché (D-431).
NEW_PLACE = "nouvelle"
# Unités dans l'ordre d'usage : un entretien revient le plus souvent tous les 6 ou 12 mois ;
# « mois » au départ, pour qu'un « 6 » tapé seul ne donne jamais une demande tous les 6 jours.
UNITS = [(unit.value, unit.label) for unit in (Unit.MONTH, Unit.YEAR, Unit.WEEK, Unit.DAY)]
# Clés lues par l'aperçu du rythme, et seulement elles (revue technique R15).
PREVIEW_FIELDS = ("every", "unit", "next_due", "ends_on", "lead_days")
# Champ caché de la modification : la date que Fildeau a écrite lui-même dans « Prochaine
# échéance ». Encore la même à l'envoi, personne ne l'a changée : elle suit le rythme (D-776).
PROPOSED = "proposed_due"


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class WorkerField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, worker):
        return worker.display_name


class RuleForm(DirectoryChoices, forms.Form):
    optional_fields = ("ends_on", "usual_workers")
    location = forms.ModelChoiceField(
        queryset=Location.objects.select_related("building"),
        required=False,  # exigé sans adresse saisie (``clean``)
        widget=forms.HiddenInput,
        error_messages={
            "invalid_choice": "Ce lieu n'est plus dans le répertoire : choisissez-en un autre.",
        },
    )
    # Adresse et lieu saisis (D-431) : mêmes champs que la saisie d'une demande.
    building_id = forms.IntegerField(required=False, min_value=1)
    street = forms.CharField(required=False, max_length=200)
    number = forms.CharField(required=False, max_length=20)
    postal_code = forms.CharField(required=False, max_length=10)
    city = forms.CharField(required=False, max_length=100)
    location_id = forms.IntegerField(required=False, min_value=1)
    location_kind = forms.ChoiceField(required=False, choices=LocationKind.choices)
    floor = forms.CharField(required=False, max_length=50)
    designation = forms.CharField(required=False, max_length=100)
    requester_id = forms.IntegerField(required=False, min_value=1)
    requester_name = forms.CharField(required=False, max_length=200)
    requester_kind = forms.ChoiceField(required=False, choices=KIND_CHOICES)
    requester_phone = PhoneField(required=False, max_length=50)
    requester_email = forms.EmailField(required=False)
    subject = forms.CharField(
        label="Objet",
        max_length=200,
        help_text=f"{MAX_SUBJECT} caractères au plus : il devient l'objet de chaque demande.",
        error_messages={"required": "Indiquez l'objet de l'entretien."},
    )
    description = forms.CharField(
        label="Description",
        max_length=5000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Reprise dans chaque demande créée.",
        error_messages={"required": "Décrivez l'entretien."},
    )
    every = forms.IntegerField(
        label="Tous les",
        min_value=1,
        max_value=MAX_EVERY,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
        error_messages={
            "required": "Indiquez le rythme.",
            "invalid": "Indiquez un nombre entier.",
            "min_value": f"Indiquez un nombre de 1 à {MAX_EVERY}.",
            "max_value": f"Indiquez un nombre de 1 à {MAX_EVERY}.",
        },
    )
    unit = forms.ChoiceField(
        label="Unité",
        choices=UNITS,
        initial=Unit.MONTH,
        error_messages={"required": "Choisissez l'unité.", "invalid_choice": "Choisissez l'unité."},
    )
    next_due = forms.DateField(
        label="Prochaine échéance",
        widget=_date_input(),
        error_messages={
            "required": "Indiquez la prochaine échéance.",
            "invalid": "Indiquez une date, par exemple 31.08.2027.",
        },
    )
    ends_on = forms.DateField(
        label="Fin",
        required=False,
        widget=_date_input(),
        help_text="Aucune échéance après cette date.",
        error_messages={"invalid": "Indiquez une date, par exemple 31.12.2030."},
    )
    lead_days = forms.IntegerField(
        # R-94 : la question que se pose le bureau, plutôt que « Délai d'avance ».
        label="Créer la demande combien de jours avant ?",
        min_value=0,
        max_value=MAX_LEAD_DAYS,
        initial=DEFAULT_LEAD_DAYS,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
        help_text="La demande est créée ce nombre de jours avant l'échéance.",
        error_messages={
            "required": "Indiquez combien de jours avant l'échéance créer la demande.",
            "invalid": "Indiquez un nombre entier.",
            "min_value": f"Indiquez un délai de 0 à {MAX_LEAD_DAYS} jours.",
            "max_value": f"Indiquez un délai de 0 à {MAX_LEAD_DAYS} jours.",
        },
    )
    usual_workers = WorkerField(
        label="Intervenants habituels",
        required=False,
        queryset=get_user_model().objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={"class": "pick-list"}),
        help_text="Cochés d'avance quand le bureau planifie l'intervention.",
        error_messages={"invalid_choice": "Choisissez des intervenants actifs du terrain."},
    )
    version = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, rule=None, today: date | None = None, new_place=False, **kwargs):
        self.rule = rule
        self.today = today or timezone.localdate()
        super().__init__(*args, **kwargs)
        # Adresse saisie : demandée par la page (``?nouvelle=1``), puis envoyée avec le formulaire.
        self.new_place = bool(self.data.get(NEW_PLACE)) if self.is_bound else new_place
        # Terminé, il n'a plus d'échéance : son texte se corrige sans en inventer une (D-901).
        self.ended = rule is not None and self.initial.get("next_due") is None
        self.fields["next_due"].required = not self.ended
        workers = get_user_model().objects.reachable().filter(is_field_worker=True)
        # Le même ordre que la page « Employés » (R45-7, D-824).
        self.fields["usual_workers"].queryset = workers.order_by(
            "last_name", "first_name", "username"
        )

    @classmethod
    def initial_for(cls, rule, *, next_due: date | None) -> dict:
        """Valeurs d'un entretien à modifier : la prochaine échéance calculée, jamais le départ
        de la série tel quel (data-model.md, transitions)."""
        return {
            "location": rule.location_id,
            "requester_id": rule.requester_id,
            "subject": rule.subject,
            "description": rule.description,
            "every": rule.every,
            "unit": rule.unit,
            "next_due": next_due,
            "ends_on": rule.ends_on,
            "lead_days": rule.lead_days,
            "usual_workers": sorted(
                (worker.pk for worker in rule.usual_workers.all() if worker.still_here()),
            ),
            "version": rule.version,
        }

    # Contrôles -----------------------------------------------------------------------------

    def clean_subject(self) -> str:
        subject = squeeze(self.cleaned_data.get("subject"))
        if not subject:
            raise ValidationError("Indiquez l'objet de l'entretien.")
        if len(subject) > MAX_SUBJECT:
            raise ValidationError(f"L'objet fait {MAX_SUBJECT} caractères au plus.")
        return subject

    def clean_description(self) -> str:
        description = self.cleaned_data.get("description", "").strip()
        if not description:
            raise ValidationError("Décrivez l'entretien.")
        return description

    def _rhythm_changed(self, cleaned) -> bool:
        if self.rule is None:
            return True
        initial = self.initial
        return (
            cleaned.get("every") != initial.get("every")
            or cleaned.get("unit") != initial.get("unit")
            or cleaned.get("next_due") != initial.get("next_due")
        )

    def clean(self):
        cleaned = super().clean()
        self._clean_requester(cleaned)
        if self.new_place:
            self._clean_place()
        elif cleaned.get("location") is None and "location" not in self.errors:
            self.add_error("location", LOCATION_MISSING)
        next_due = cleaned.get("next_due")
        if next_due is None:
            if self.ended and "next_due" not in self.errors:
                self._clean_ended(cleaned)
            return cleaned
        changed = self._rhythm_changed(cleaned)
        if changed and next_due < self.today:
            self.add_error("next_due", PAST_DUE)
            return cleaned
        ends_on = cleaned.get("ends_on")
        # Fin comparée à la prochaine échéance effective, nouvelle comprise (revue technique
        # R13) : jamais l'erreur de la contrainte en base. Rythme inchangé : cette échéance est
        # celle de la série, au plus tôt son départ, donc la contrainte tient aussi.
        if ends_on is not None and ends_on < next_due:
            self.add_error(
                "ends_on",
                f"La fin est le {next_due:%d.%m.%Y} ou plus tard (prochaine échéance).",
            )
        return cleaned

    def _clean_ended(self, cleaned) -> None:
        """Entretien terminé, sans nouvelle échéance : ni le rythme ne change, ni sa fin ne le fait
        repartir (les échéances passées depuis deviendraient des demandes)."""
        rhythm = replace(schedule.Rhythm.of(self.rule), ends_on=cleaned.get("ends_on"))
        served = services.served_dates(self.rule)
        again = schedule.next_due(rhythm, self.rule.counts_from, served) is not None
        if again or self._rhythm_changed(cleaned):
            self.add_error("next_due", self.fields["next_due"].error_messages["required"])
        elif (ends_on := cleaned.get("ends_on")) and ends_on < self.rule.first_due:
            self.add_error("ends_on", f"La fin est le {self.rule.first_due:%d.%m.%Y} ou plus tard.")

    # Même lieu que la saisie d'une demande (D-431) : mêmes contrôles, mêmes messages.
    _clean_place = RequestForm._clean_place
    _clean_new_location = RequestForm._clean_new_location

    def _clean_requester(self, cleaned) -> None:
        """Comme la saisie d'une demande (D-023) : choisi, sinon saisi (nom et type)."""
        pk = cleaned.get("requester_id")
        cleaned["requester"] = Requester.objects.filter(pk=pk).first() if pk else None
        if pk and cleaned["requester"] is None:
            self.add_error("requester_id", GONE)
            return
        if cleaned["requester"] or self._typed("requester_id"):
            return
        name = cleaned.get("requester_name", "")
        if not normalize.text(name):
            self.add_error("requester_name", "Indiquez le demandeur.")
            return
        kind = cleaned.get("requester_kind")
        if not kind:
            self.add_error("requester_kind", "Choisissez le type de demandeur.")
        elif directory.namesakes(kind, name) > 1:
            self.add_error("requester_name", directory.NAMESAKES)

    def requester(self, *, actor):
        """Demandeur choisi, repris ou créé à l'enregistrement (D-023)."""
        data = self.cleaned_data
        if data["requester"] is not None:
            return data["requester"]
        return directory.find_or_create_requester(
            kind=data["requester_kind"],
            name=data["requester_name"],
            phone=data["requester_phone"],
            email=data["requester_email"],
            actor=actor,
        )[0]

    def place(self, *, actor, requester):
        """Lieu choisi, ou repris ou créé à l'enregistrement comme pour une demande (D-431) ;
        un nouvel immeuble demandé par une régie est géré par elle (D-025)."""
        data = self.cleaned_data
        if data["location"] is not None:
            return data["location"]
        building = (
            data["building"]
            or directory.find_or_create_building(
                street=data["street"],
                number=data["number"],
                postal_code=data["postal_code"],
                city=data["city"],
                managing_agency=requester if requester.kind == RequesterKind.REGIE else None,
                actor=actor,
            )[0]
        )
        return directory.find_or_create_location(
            building=building,
            kind=data["location_kind"],
            floor=data["floor"],
            designation=data["designation"],
            actor=actor,
        )[0]

    def chosen_workers(self) -> list:
        return sorted(self.cleaned_data["usual_workers"], key=name_order)

    # Affichage -----------------------------------------------------------------------------

    def place_pickers(self) -> dict:
        """Immeuble et lieu saisis, avec les sélecteurs de la saisie d'une demande."""
        building = self._chosen(Building.objects.select_related("managing_agency"), "building_id")
        location = self._chosen(Location.objects.select_related("building"), "location_id")
        if location and building and location.building_id != building.pk:
            location = None
        return {
            "building": self._building_picker(building),
            "location": pickers.location_picker(
                written=True,
                building=building,
                selected=location,
                values={
                    "kind": self._submitted("location_kind"),
                    "floor": self._submitted("floor"),
                    "designation": self._submitted("designation"),
                },
                errors=self._picker_errors(
                    id="location_id", kind="location_kind", floor="floor", designation="designation"
                ),
            ),
        }

    def requester_picker(self):
        pk = pickers.parse_id(self._submitted("requester_id"))
        errors = {}
        if self.is_bound:
            errors = {
                "id": self.errors.get("requester_id", []),
                **{name: self.errors.get(f"requester_{name}", []) for name in REQUESTER_DETAILS},
            }
        return pickers.requester_picker(
            "requester",
            selected=Requester.objects.filter(pk=pk).first() if pk else None,
            values={name: self._submitted(f"requester_{name}") for name in REQUESTER_DETAILS},
            errors=errors,
        )


class NewRuleForm(OnceForm, RuleForm):
    """« Nouvel entretien » : envoyé deux fois, un seul entretien, donc une seule série de
    demandes (D-906)."""


@dataclass(frozen=True)
class NextDue:
    """« Prochaine échéance » de la page de modification."""

    value: date | None  # ce que le champ doit montrer ; vide : l'entretien est terminé
    proposed: date | None  # la dernière date écrite par Fildeau (``PROPOSED``)
    moved: bool = False  # le champ montre encore l'ancienne date : à remplacer
    note: str = ""  # « 3 mois après celle du 10.01.2027 »


def _read(values, name: str, field: str):
    """Une valeur envoyée, lue comme son champ la lirait ; absente ou fausse : ``None``."""
    try:
        return RuleForm.base_fields[field].clean(values.get(name))
    except ValidationError:
        return None


def next_due(values, rule, *, today: date) -> NextDue:
    """La prochaine échéance suit le rythme changé tant qu'elle n'a pas été touchée (D-776).

    Une page sans le champ caché (ouverte avant la mise à jour, D-071) : la date est encore celle
    de l'entretien, donc intacte."""
    current = services.next_due(rule)
    typed = _read(values, "next_due", "next_due")
    proposed = _read(values, PROPOSED, "next_due") or current
    every, unit = _read(values, "every", "every"), _read(values, "unit", "unit")
    if typed is None or typed != proposed or every is None or unit is None:
        return NextDue(typed, proposed)
    found = services.restart(rule, every=every, unit=unit, today=today)
    due = found.due if found else current
    return NextDue(due, due, moved=due != typed, note=found.note if found else "")


def with_next_due(values, due: NextDue):
    """Les valeurs envoyées, avec la prochaine échéance recomptée s'il le faut."""
    if not due.moved:
        return values
    values = values.copy()
    values["next_due"] = due.value.isoformat() if due.value else ""
    return values


def preview_values(query) -> dict | None:
    """Les cinq valeurs de l'aperçu (revue technique R15) ; ``None`` si l'une manque ou est
    fausse : l'aperçu dit alors simplement ce qu'il attend."""
    form = forms.Form(query)
    form.fields.update(
        {name: RuleForm.base_fields[name] for name in PREVIEW_FIELDS},
    )
    if not form.is_valid():
        return None
    values = {name: form.cleaned_data[name] for name in PREVIEW_FIELDS}
    if values["lead_days"] is None:
        values["lead_days"] = DEFAULT_LEAD_DAYS
    return values


def describe(cleaned) -> str:
    return schedule.describe(cleaned["every"], cleaned["unit"])
