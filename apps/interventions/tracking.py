"""Vue de suivi : filtre et colonnes, partagés avec l'export de L5 (US5-7, FR-046, D-050).

L'export de la liste filtrée (L5) reprend ``TrackingForm``, ``filter_interventions``,
``COLUMNS`` et ``row`` : le fichier aura exactement la liste et les colonnes affichées (CA-8).
Casse, accents et abréviations des rues ne comptent pas (D-023).
"""

import functools
import operator
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import (
    Case,
    DateField,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Greatest, TruncDate
from django.utils import timezone
from django.utils.choices import flatten_choices

from apps.accounts.models import here_q
from apps.core import search
from apps.directory import normalize
from apps.directory.models import Building, Location, Occupancy, Person, Requester
from apps.directory.search import (
    Word,
    at_address,
    phone_matches,
    starting_the_street,
    starting_with,
    street_first,
    typed_words,
)

from . import overdue
from .models import (
    OFFICE_STATES,
    Assignment,
    Intervention,
    OnsiteContact,
    Priority,
    Status,
    TimeEntry,
    Visit,
)

TO_PROCESS = "a_traiter"
ALL = "toutes"
# « À suivre » : tout sauf ce qui est clos (D-050), les terminées pas encore facturées comprises
# (R06-10, D-808) ; la page dit ce qui est masqué. La valeur de l'adresse reste « a_traiter »
# (liens et favoris gardés).
HIDDEN_BY_DEFAULT = (Status.FACTUREE, Status.NON_FACTURABLE, Status.ANNULEE)
# « Date passée » suit « En cours » : les deux états qu'elle concerne (N-B1, D-440).
_SPLIT = [value for value, _ in OFFICE_STATES].index(Status.EN_COURS) + 1
STATES = [
    (TO_PROCESS, "À suivre"),
    (ALL, "Toutes"),
    *OFFICE_STATES[:_SPLIT],
    (overdue.STATE, overdue.LABEL),
    *OFFICE_STATES[_SPLIT:],
]
UNKNOWN_CHOICE = "Ce choix n'existe pas : choisissez dans la liste."
BAD_DATE = "Date : jj.mm.aaaa, par exemple 14.12.2026."
DATE_FORMATS = ["%Y-%m-%d", "%d.%m.%Y"]
PLACE_GONE = "Cet immeuble ou ce lieu n'existe plus : effacez les filtres."
PERSON_GONE = "Cette personne n'est plus au répertoire : effacez les filtres."

# Filtres repliés sous « Plus de filtres » au bureau (N-G11) : ouverts dès que l'un a une valeur
# ou une erreur.
MORE_FIELDS = ("intervenant", "demandeur", "adresse", "priorite")

# « Objet » : le titre de l'intervention (F1, FR-002, FR-029), neutralisé dans les exports.
COLUMNS = (
    "Numéro",
    "Date",
    "Objet",
    "Demandeur",
    "Adresse et lieu",
    "État",
    "Référence de facture",
)
# Colonnes de la page (N-G11) : « Intervenant » à la place de « Référence de facture », qui
# restait vide tant que les facturées sont masquées. Les exports gardent ``COLUMNS`` et la
# référence (rapprochement mensuel avec bexio, SC-011, D-053) ; la fiche la montre aussi.
PAGE_COLUMNS = (*COLUMNS[:-1], "Intervenant")

# Date de l'intervention : premier jour du rendez-vous, sinon jour de réception à Zurich.
INTERVENTION_DATE = Coalesce("appointment_start_date", TruncDate("created_at"))
# Urgentes d'abord (D-049) : listes du bureau, « À facturer » et son tableau (lot F15).
URGENT_FIRST = Case(
    When(priority=Priority.URGENT, then=Value(0)), default=Value(1), output_field=IntegerField()
)


def workers() -> list:
    """Le choix « Intervenant » (R22-1, D-796) : l'équipe du terrain, et quiconque est prévu ou a
    des heures sur une intervention ; à la fin, sous « Partis », ceux dont le compte est fermé. Un
    sous-traitant ne travaille que sur les chantiers : il n'y est que s'il a une intervention."""
    planned = Assignment.objects.filter(worker=OuterRef("pk"))
    timed = TimeEntry.objects.filter(worker=OuterRef("pk"), removed_at__isnull=True)
    people = get_user_model().objects.filter(
        (here_q() & Q(is_field_worker=True)) | Exists(planned) | Exists(timed)
    )
    here, left = [], []
    for worker in people.order_by("last_name", "first_name", "username"):
        still_here = worker.still_here()
        (here if still_here else left).append((worker.pk, worker.display_name))
    return [("", "Tous"), *here, *([("Partis", left)] if left else [])]


def of_worker(worker) -> Q:
    """Les travaux d'une personne : elle y est prévue, ou y a des heures."""
    planned = Assignment.objects.filter(worker=worker).values("intervention")
    timed = TimeEntry.objects.filter(worker=worker, removed_at__isnull=True).values("intervention")
    return Q(pk__in=planned) | Q(pk__in=timed)


def _date_field(label):
    return forms.DateField(
        label=label,
        required=False,
        input_formats=DATE_FORMATS,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        error_messages={"invalid": BAD_DATE},
    )


class TrackingForm(forms.Form):
    """Filtres de la vue de suivi ; tous facultatifs, lus dans l'adresse de la page."""

    etat = forms.ChoiceField(
        label="État",
        choices=STATES,
        required=False,
        error_messages={"invalid_choice": UNKNOWN_CHOICE},
    )
    intervenant = forms.ChoiceField(
        label="Intervenant",
        required=False,
        error_messages={"invalid_choice": UNKNOWN_CHOICE},
    )
    demandeur = forms.CharField(label="Demandeur", required=False, max_length=100)
    du = _date_field("Du")
    au = _date_field("Au")
    priorite = forms.ChoiceField(
        label="Priorité",
        choices=[("", "Toutes"), *Priority.choices],
        required=False,
        error_messages={"invalid_choice": UNKNOWN_CHOICE},
    )
    adresse = forms.CharField(
        label="Adresse",
        required=False,
        max_length=200,
        help_text="Une partie de l'adresse de l'immeuble.",
    )
    q = forms.CharField(
        label="Rechercher",
        required=False,
        max_length=100,
        help_text="Numéro, adresse, demandeur, occupant, contact sur place, personne qui a signé, "
        "téléphone, objet, description, référence du bon ou de la facture.",
    )
    # Lot L5 (I-4) : « Voir toutes » de la fiche d'un immeuble, d'un lieu ou d'une personne
    # (R09-6). Filtre exact (le champ « Adresse » prend aussi les numéros voisins, un nom ses
    # homonymes), gardé en champ caché et écrit au-dessus de la liste.
    immeuble = forms.ModelChoiceField(
        queryset=Building.objects.all(),
        label="Immeuble",
        required=False,
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": PLACE_GONE},
    )
    lieu = forms.ModelChoiceField(
        queryset=Location.objects.select_related("building"),
        label="Lieu",
        required=False,
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": PLACE_GONE},
    )
    personne = forms.ModelChoiceField(
        queryset=Person.objects.all(),
        label="Personne",
        required=False,
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": PERSON_GONE},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["intervenant"].choices = workers()

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("du"), cleaned.get("au")
        if start and end and end < start:
            self.add_error("au", "La fin de la période doit suivre son début.")
        return cleaned


# Encore à faire, en partie ou en entier : ce sera chez qui habite là aujourd'hui.
_OPEN = (Status.A_PLANIFIER, Status.PLANIFIEE, Status.EN_COURS, Status.A_POURSUIVRE)


def _at_home(people):
    """Celles du logement d'une de ces personnes, pendant qu'elle y habitait (R22-4, D-794) : les
    jours du rendez-vous, sinon celui de la réception ; encore ouverte, jusqu'à aujourd'hui. Pas
    celles de l'occupant d'avant : « nous sommes déjà venus chez elle » serait faux."""
    end = Coalesce("appointment_end_date", TruncDate("created_at"))
    until_today = Greatest(end, Value(timezone.localdate(), output_field=DateField()))
    dated = Intervention.objects.alias(
        first_day=INTERVENTION_DATE,
        last_day=Case(When(status__in=_OPEN, then=until_today), default=end),
    )
    stays = Occupancy.objects.during(OuterRef("first_day"), OuterRef("last_day"))
    theirs = stays.filter(location=OuterRef("location"), person__in=people)
    return dated.filter(Exists(theirs)).values("pk")


def _of_people(people) -> Q:
    """Celles où l'une de ces personnes est un contact sur place, et celles de leur logement."""
    others = OnsiteContact.objects.filter(person__in=people).values("intervention")
    return Q(onsite_contact__in=people) | Q(pk__in=others) | Q(pk__in=_at_home(people))


def of_person(person) -> Q:
    """Celles d'une personne : sa fiche (R09-6) et « Voir toutes »."""
    return _of_people(Person.objects.filter(pk=person.pk))


# Ce que la recherche lit dans l'intervention elle-même, par début de mot et sans accents.
_READ = ("subject", "description", "work_order_ref", "invoice_ref")


def dashed(typed: str) -> str:
    """Un numéro d'intervention tapé sans son tiret, que le clavier à chiffres d'un téléphone n'a
    pas : « 20260309 » est « 2026-0309 » (P43-8). Tout autre texte revient tel quel."""
    whole = len(typed) > 4 and typed.isascii() and typed.isdigit()
    return f"{typed[:4]}-{typed[4:]}" if whole else typed


def _outside_the_address(text: str) -> list[tuple[Word, Q]]:
    """Chaque mot tapé, et où il se trouve hors de l'adresse : le nom du demandeur, du contact sur
    place, de l'occupant ou de qui a signé (R60-3), l'objet, la description, une référence ; un
    nombre d'au moins quatre chiffres, aussi un morceau du numéro. Les petits mots sont ignorés dès
    qu'un autre est tapé. Le plus long d'abord : le plus rare, il épargne aux autres presque toutes
    les lignes."""
    typed = typed_words(text)
    read = [word.text for word in typed]
    written = search.each_matching(search.full_text(*_READ), read)
    signed = search.each_matching("signer_name", read)
    found = []
    for word, in_text, signer in zip(typed, written, signed, strict=True):
        named = Q(name_key__regex=word.name)
        places = Q(requester__in=Requester.objects.filter(named)) | in_text
        places |= Q(pk__in=Visit.objects.filter(signer).values("intervention"))
        places |= _of_people(Person.objects.filter(named))
        if len(word.text) >= 4 and word.text.isdigit():
            places |= Q(number__contains=word.text) | Q(number__startswith=dashed(word.text))
        found.append((word, places))
    kept = [item for item in found if not item[0].small] or found
    return sorted(kept, key=lambda item: -len(item[0].text))


def _at(**address) -> Q:
    return Q(location__building__in=Building.objects.filter(**address))


# Un numéro d'intervention tapé avec son tiret est une seule chose, jamais deux mots : « 2016 » et
# « 0001 » trouvaient chaque travail de 2016 dont la facture commence par « RE-0001 ».
_NUMBER = re.compile(r"(?<![\w-])[0-9]{4}-[0-9]+(?![\w-])")


def _with_number(number: str) -> Q:
    """L'intervention de ce numéro, ou celles dont un texte ou une référence le cite."""
    cited = (Q(**{f"{name}__icontains": number}) for name in _READ)
    return functools.reduce(operator.or_, cited, Q(number__startswith=number))


def _number_first(text: str) -> list:
    """Le numéro entier tapé : l'intervention qui le porte passe avant celles qui le citent."""
    number = dashed("".join(text.split()))
    if not _NUMBER.fullmatch(number):
        return []
    return [Case(When(number=number, then=0), default=1, output_field=IntegerField())]


def _each_word(text: str) -> Q:
    """Chaque mot tapé commence un mot quelque part dans l'intervention, adresse comprise (R22-3,
    D-793) : « Truelle avenue des Démos 12 » trouve le travail de cette personne à cette adresse."""
    each = [_with_number(number) for number in _NUMBER.findall(text)]
    rest = _NUMBER.sub(" ", text)
    if normalize.tokens(rest):
        each += [
            places | _at(normalized_key__regex=word.address)
            for word, places in _outside_the_address(rest)
        ]
    return functools.reduce(operator.and_, each)


def _street_first(text: str) -> list:
    """La rue tapée d'abord (R22-2, D-795) ; à la fin, ce que seule la commune a fait trouver : ni
    la rue, ni un nom, ni l'objet. Un nom ou un objet sans commune ne change rien à l'ordre."""
    by_town = []
    for word, places in _outside_the_address(text):
        if word.street:
            towns = Building.objects.filter(normalized_key__regex=word.address)
            towns = towns.exclude(normalized_key__regex=word.street)
            elsewhere = Case(When(places, then=0), default=1, output_field=IntegerField())
            by_town.append(Case(When(location__building__in=towns, then=elsewhere), default=0))
    order = starting_the_street("location__building__normalized_key", text)
    return [*order, *([functools.reduce(operator.add, by_town)] if by_town else [])]


def _search(text: str) -> Q:
    """Le prédicat des listes et du groupe « Interventions » de la recherche globale (revue
    technique, R5) : un morceau du numéro ou d'une référence, un numéro de téléphone (D-781), ou
    chaque mot tapé, où qu'il soit (``_each_word``)."""
    condition = (
        Q(number__icontains=text)
        | Q(work_order_ref__icontains=text)
        | Q(invoice_ref__icontains=text)
        | phone_matches("requester__phone", text)
    )
    if normalize.phone_parts(text):
        condition |= _of_people(Person.objects.filter(phone_matches("phone", text)))
    if normalize.tokens(text):
        condition |= _each_word(text)
    return condition


def _found(queryset, text: str):
    """La liste réduite à ce qui est cherché. ``signed_by`` : qui a signé, quand son nom a un des
    mots tapés ; la ligne trouvée le dit (« Signé par … »), les autres n'en disent rien (D-797)."""
    found = queryset.filter(_search(text))
    words = [word.text for word in typed_words(text) if not word.small]
    if not words:
        return found
    named = functools.reduce(operator.or_, search.each_matching("signer_name", words))
    signed = Visit.objects.filter(named, intervention=OuterRef("pk"))
    last = signed.order_by("-recorded_at", "-pk").values("signer_name")[:1]
    return found.annotate(signed_by=Subquery(last))


def searched(queryset, params) -> tuple:
    """Liste réduite à la recherche « q » (M5, D-140) : la même recherche que le suivi."""
    text = (params.get("q") or "").strip()[:100]
    return (_found(queryset, text) if text else queryset), text


def search_context(text: str) -> dict:
    """Texte cherché, pour le champ, et paramètre que gardent les liens des pages suivantes."""
    return {"search": text, "query": urlencode({"q": text}) if text else ""}


def today_first(today: date) -> tuple:
    """Ordre du suivi (décision 27) : les interventions du jour (un rendez-vous de plusieurs jours
    commencé avant compte aussi pour aujourd'hui), puis les jours suivants, la plus proche
    d'abord, puis les plus anciennes, la plus récente d'abord ; à date égale, la dernière reçue
    d'abord. L'écran, l'export et la recherche suivent cet ordre."""
    period = Case(
        When(intervention_date=today, then=Value(0)),
        When(appointment_start_date__lt=today, appointment_end_date__gte=today, then=Value(0)),
        When(intervention_date__gt=today, then=Value(1)),
        default=Value(2),
        output_field=IntegerField(),
    )
    upcoming = Case(
        When(intervention_date__gt=today, then=F("intervention_date")),
        default=Value(None),
        output_field=DateField(),
    )
    return (
        period.asc(),
        upcoming.asc(nulls_last=True),
        F("intervention_date").desc(),
        F("created_at").desc(),
        F("pk").desc(),
    )


def filter_interventions(queryset, filters: dict):
    """La liste de la vue de suivi, aujourd'hui d'abord (``today_first``) ; la rue cherchée, avant
    les autres (D-795). Une seule fonction pour l'écran, l'export et la recherche (CA-8)."""
    state = filters.get("etat") or TO_PROCESS
    found = queryset.annotate(intervention_date=INTERVENTION_DATE)
    if state == TO_PROCESS:
        found = found.exclude(status__in=HIDDEN_BY_DEFAULT)
    elif state == overdue.STATE:
        found = overdue.of(found)
    elif state != ALL:
        found = found.filter(status=state)
    if worker := filters.get("intervenant"):
        found = found.filter(of_worker(worker))
    if words := normalize.tokens(filters.get("demandeur")):
        found = found.filter(starting_with("requester__name_key", words))
    if start := filters.get("du"):
        found = found.filter(intervention_date__gte=start)
    if end := filters.get("au"):
        found = found.filter(intervention_date__lte=end)
    if priority := filters.get("priorite"):
        found = found.filter(priority=priority)
    order = []
    if address := filters.get("adresse"):
        found = found.filter(at_address("location__building__normalized_key", address))
        order += street_first("location__building__normalized_key", address)
    if building := filters.get("immeuble"):
        found = found.filter(location__building=building)
    if location := filters.get("lieu"):
        found = found.filter(location=location)
    if person := filters.get("personne"):
        found = found.filter(of_person(person))
    if text := (filters.get("q") or "").strip():
        found = _found(found, text)
        order += _number_first(text) or _street_first(text)
    order += today_first(timezone.localdate())
    return found.select_related("requester", "location__building").order_by(*order)


def row(intervention) -> tuple[str, ...]:
    """Valeurs d'une ligne, dans l'ordre de ``COLUMNS`` : affichées, puis exportées (L5)."""
    location = intervention.location
    return (
        intervention.number,
        f"{intervention.intervention_date:%d.%m.%Y}",
        intervention.title,
        intervention.requester.name,
        "\n".join(part for part in (str(location.building), location.place) if part),
        intervention.office_label,
        intervention.invoice_ref,
    )


@dataclass(frozen=True)
class Shown:
    """Un filtre choisi, écrit au-dessus de la liste ; le toucher mène à ``without``, la même
    page sans lui (relecture du Safari d'iPhone, R-20). ``label`` : « État : », « Du »."""

    label: str
    value: str
    without: str
    hidden: bool = False  # venu d'une fiche (« Voir toutes »), sans champ dans le formulaire


@dataclass(frozen=True)
class Tracking:
    """Filtres lus, et la liste ; aucune liste si un filtre est invalide (D-050). ``active`` :
    nombre de filtres choisis, sur le bouton « Filtrer » du téléphone (D-354)."""

    form: TrackingForm
    interventions: object = None
    hides_closed: bool = False
    active: int = 0
    # « Filtrer (n) » du téléphone : les filtres sous le pli, sans la recherche, qui est dans la
    # barre de la liste (liste t1, V8) ; et l'adresse sans la recherche, pour son « Effacer ».
    folded: int = 0
    search_clear: str | None = None
    # Chaque filtre choisi, sur sa ligne (R-20) ; l'immeuble ou le lieu de « Voir toutes » d'une
    # fiche (I-4) en est un.
    shown: tuple = ()
    # « Plus de filtres » (N-G11) : nombre de ses filtres choisis, et s'il s'ouvre à l'affichage.
    more: int = 0
    more_open: bool = False


def active_filters(params) -> int:
    """Filtres remplis dans l'adresse ; l'état par défaut (« À suivre ») ne compte pas, et
    la période (« Du », « Au ») compte pour un, comme son étiquette (R22-11)."""
    filled = {name for name in TrackingForm.base_fields if (params.get(name) or "").strip()}
    if (params.get("etat") or "").strip() == TO_PROCESS:
        filled.discard("etat")
    if "du" in filled:
        filled.discard("au")
    return len(filled)


def _period(start: date | None, end: date | None) -> tuple[str, str]:
    """« Du » et « 01.12 au 21.12.2026 » : la période en une seule étiquette, l'année une seule
    fois quand elle ne change pas (recette, R22-11) ; « Dès le » ou « Jusqu'au » avec une seule
    des deux dates."""
    if start is None:
        return "Jusqu'au", f"{end:%d.%m.%Y}"
    if end is None:
        return "Dès le", f"{start:%d.%m.%Y}"
    if start == end:
        return "Le", f"{start:%d.%m.%Y}"
    first = f"{start:%d.%m}" if start.year == end.year else f"{start:%d.%m.%Y}"
    return "Du", f"{first} au {end:%d.%m.%Y}"


def shown_filters(form: TrackingForm, params) -> list[Shown]:
    """Chaque filtre choisi d'un formulaire valide, dans son ordre, avec sa valeur en clair
    (relecture du Safari d'iPhone, R-20) : « Filtrer (2) » ne disait pas lesquels, et le nom
    d'une régie venue par « Voir toutes » n'était écrit nulle part. L'état par défaut
    (« À suivre ») n'en est pas un, comme pour ``active_filters`` ; la recherche non
    plus : elle reste écrite dans la barre de la liste (liste t1, V8)."""
    shown = []
    start, end = form.cleaned_data.get("du"), form.cleaned_data.get("au")
    for name, field in form.fields.items():
        raw = (params.get(name) or "").strip()
        if not raw or name == "q" or (name == "etat" and raw == TO_PROCESS):
            continue
        label, value, dropped = f"{field.label} :", form.cleaned_data.get(name), (name, "page")
        if isinstance(value, date):
            if name == "au" and start:
                continue  # écrite avec « du »
            label, text = _period(start, end)
            dropped = ("du", "au", "page")
        elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
            chosen = {str(value): label for value, label in flatten_choices(field.choices)}
            text = str(chosen.get(raw, raw))
        else:
            text = str(value)
        rest = params.copy()
        for gone in dropped:
            rest.pop(gone, None)
        shown.append(Shown(label, text, rest.urlencode(), field.widget.is_hidden))
    return shown


def tracked(params, *, queryset) -> Tracking:
    form = TrackingForm(params)
    active = active_filters(params)
    search_clear = None
    if searching := bool((params.get("q") or "").strip()):
        rest = params.copy()
        for gone in ("q", "page"):
            rest.pop(gone, None)
        search_clear = rest.urlencode()
    kept = {"folded": active - searching, "search_clear": search_clear}
    more = sum(1 for name in MORE_FIELDS if (params.get(name) or "").strip())
    if not form.is_valid():
        more_open = bool(more) or any(name in form.errors for name in MORE_FIELDS)
        return Tracking(form, active=active, more=more, more_open=more_open, **kept)
    state = form.cleaned_data.get("etat") or TO_PROCESS
    return Tracking(
        form,
        filter_interventions(queryset, form.cleaned_data),
        hides_closed=state == TO_PROCESS,
        active=active,
        shown=tuple(shown_filters(form, params)),
        more=more,
        more_open=bool(more),
        **kept,
    )
