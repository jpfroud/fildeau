"""Liste réunie de la rubrique « Documents » (lot F8 ; research.md R2, D-281, data-model.md).

Quatre sortes de fichiers, lues là où elles sont, jamais copiées : documents de la rubrique,
pièces jointes des interventions (V1), plans et documents des chantiers, photos des chantiers
(F5). Chaque sorte est filtrée par ses propres droits (R3) et par les filtres de la page, puis
les requêtes sont réunies (UNION ALL), triées par date, sorte et identifiant décroissants, et
coupées par page de 25. Une seule fonction construit les branches depuis une seule liste de
colonnes, toutes en annotations nommées, du même type et dans le même ordre : PostgreSQL
refuserait une réunion mal alignée et intervertirait sans bruit deux colonnes du même type.
Le nombre total est la somme des comptages des branches, avec les mêmes filtres.

Toucher une rangée ouvre le fichier lui-même, par sa fiche (``sheets``, D-696) : ``one`` lit alors
la rangée de ce seul fichier, par la même branche et donc avec les mêmes droits que la liste.
"""

import functools
import operator
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.contrib.postgres.aggregates import ArrayAgg
from django.contrib.postgres.fields import ArrayField
from django.db.models import (
    BigIntegerField,
    BooleanField,
    Case,
    CharField,
    Count,
    F,
    Func,
    Q,
    Value,
    When,
)
from django.db.models.functions import Cast, Coalesce, Concat, NullIf, Trim
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from apps.core.office_files import IMAGES, SPREADSHEETS, VIDEOS
from apps.core.uploads import PDF
from apps.directory.models import Building, Location, Requester
from apps.interventions.attachments import attachments_visible_to
from apps.interventions.models import AttachmentKind, Intervention
from apps.worksites.access import worksites_visible_to
from apps.worksites.models import Document as WorksiteDocument
from apps.worksites.models import DocumentKind as WorksiteKind
from apps.worksites.models import Photo as WorksitePhoto
from apps.worksites.models import Worksite

from . import targets
from .access import documents_visible_to
from .models import Nature

DOC, ATT, WSDOC, WSPHOTO = "doc", "att", "wsdoc", "wsphoto"
VIEW_DOCUMENTS, VIEW_ALL = "documents", "tous"
VIEWS = {VIEW_DOCUMENTS: "Documents", VIEW_ALL: "Tous les fichiers"}
NATURES = {
    Nature.DOCUMENT: "Documents",
    Nature.PLAN: "Plans",
    Nature.PHOTO: "Photos",
    Nature.VIDEO: "Vidéos",
    Nature.BON: "Bons de travail",
}
TARGETS = {
    "entreprise": "Notre entreprise",  # C-G12, décision 23
    "immeubles": "Immeubles et lieux",
    "chantiers": "Chantiers",
    "interventions": "Interventions",
}
PERIODS = {"7j": ("7 derniers jours", 7), "30j": ("30 derniers jours", 30)}
PAGE_SIZE = 25
FIRST = 500  # au-delà, une page lointaine se lit en deux fois (le nombre, puis la page)
COLUMNS = (
    "row_source",
    "row_id",
    "row_title",
    "row_name",
    "row_size",
    "row_type",
    "row_nature",
    "row_at",
    "row_author",
    "row_intervention",
    "row_worksite",
    "row_building",
    "row_location",
    "row_number",
    "row_team",
    "row_prices",
    "row_filed",
    "row_place",
)
# Nature d'une rangée : son icône (R11 : une icône par nature ; une photo a sa vignette depuis
# la relecture iOS du groupe 2, R-7, D-538) et son nom.
ICONS = {
    Nature.DOCUMENT: "i-file",
    Nature.PLAN: "i-plan",
    Nature.PHOTO: "i-image",
    Nature.VIDEO: "i-video",
    Nature.BON: "i-receipt",
}
LABELS = {
    Nature.DOCUMENT: "Document",
    Nature.PLAN: "Plan",
    Nature.PHOTO: "Photo",
    Nature.VIDEO: "Vidéo",
    Nature.BON: "Bon de travail",
}


@dataclass(frozen=True)
class Filters:
    """Vue et filtres de la page, tirés de l'adresse ; une valeur inconnue est ignorée."""

    view: str = VIEW_DOCUMENTS
    nature: str = ""
    target: str = ""
    period: str = ""
    text: str = ""

    @classmethod
    def from_query(cls, params) -> Filters:
        view = params.get("vue", "")
        view = view if view in VIEWS else VIEW_DOCUMENTS
        nature = params.get("nature", "")
        # Les bons de travail ne sont pas des documents rangés (D-281) : « Tous les fichiers ».
        if nature not in NATURES or (nature == Nature.BON and view != VIEW_ALL):
            nature = ""
        target = params.get("rattachement", "")
        period = params.get("periode", "")
        text = " ".join((params.get("q") or "").split())[: search.MAX_LENGTH]
        return cls(
            view=view,
            nature=nature,
            target=target if target in TARGETS else "",
            period=period if period in PERIODS else "",
            text=text,
        )

    def query(self, **changes) -> str:
        """Adresse de la liste avec ces filtres (et ces changements), sans la page."""
        values = {
            "vue": self.view if self.view != VIEW_DOCUMENTS else "",
            "nature": self.nature,
            "rattachement": self.target,
            "periode": self.period,
            "q": self.text,
        } | changes
        kept = {name: value for name, value in values.items() if value}
        return f"?{urlencode(kept)}" if kept else "?"

    @property
    def any(self) -> bool:
        return bool(self.nature or self.target or self.period or self.text)

    @property
    def active(self) -> int:
        """Listes choisies (nature, rattachement, période) : « Filtrer (n) » au téléphone."""
        return sum(1 for value in (self.nature, self.target, self.period) if value)


def _null() -> Cast:
    """Clé absente, typée : PostgreSQL réunit les branches deux à deux, et deux ``NULL`` sans
    type deviendraient du texte, que la branche suivante (un entier) ne rejoindrait plus."""
    return Cast(Value(None), output_field=BigIntegerField())


def _street(path: str) -> Trim:
    """Rue et numéro de l'immeuble lu par ``path`` (« Rue du Lac 12 »), comme ``street_line``."""
    return Trim(
        Concat(F(f"{path}__street"), Value(" "), F(f"{path}__number"), output_field=CharField())
    )


def _place(expression, *, place: bool):
    """Colonne ``row_place`` : le chantier ou la rue d'un fichier (« Documents récents », recette
    finale N-F4), lue avec les dernières rangées seulement ; la liste n'en a pas besoin et ne
    fait aucune jointure de plus (vide)."""
    return expression if place else Value("", output_field=CharField())


def _title(*, with_label: bool):
    if with_label:
        return Coalesce(NullIf(F("label"), Value("")), F("original_name"), output_field=CharField())
    return Coalesce(F("original_name"), Value(""), output_field=CharField())


def _aligned(queryset, **columns):
    """La branche telle que la réunion la lit : les colonnes de ``COLUMNS``, dans cet ordre,
    sans le tri propre au modèle (la réunion trie une fois, à la fin)."""
    if set(columns) != set(COLUMNS):
        raise ValueError(f"colonnes de la réunion : {sorted(set(columns) ^ set(COLUMNS))}")
    aligned = queryset.order_by().annotate(**{name: columns[name] for name in COLUMNS})
    return aligned.values(*COLUMNS)


# Ce que la recherche lit aussi autour d'un fichier (lot L5, rang 11, D-486), par sorte :
# l'adresse de l'immeuble lié (directement, par le lieu, l'intervention ou le chantier), le
# numéro de l'intervention, le nom et le numéro du chantier. Puis, au bureau seulement, la
# régie : le client de l'intervention ou du chantier et la gérance de l'immeuble. Le terrain ne
# lit la régie nulle part : il ne trouve rien par elle, et seulement ce qu'il ouvre déjà (R3).
#
# Recette R22-5 (D-800) : chaque mot se cherche une seule fois dans les régies, les immeubles et
# les chantiers (une lecture par table, tous les mots ensemble), puis les fichiers suivent par
# leur clé ; l'adresse n'est plus relue pour chaque fichier. Même réponse que ces colonnes lues
# comme un seul texte : un mot ne passe jamais d'une colonne à l'autre.
ADDRESS = ("street", "number", "postal_code", "city")


class _Around:
    """Ce qui répond à chaque mot tapé autour d'un fichier : un ``Q`` par mot et par lien ; la
    régie, au bureau seulement."""

    def __init__(self, typed: list[str], *, office: bool):
        self.typed = typed
        if not typed:
            return
        nobody = [Q(pk__in=[]) for _ in typed]
        requesters = self.keys(Requester, self.text("name")) if office else None
        agency = _linked("managing_agency", requesters) if office else nobody
        client = _linked("requester", requesters) if office else nobody
        self.building = _linked(
            "building", self.keys(Building, _either(agency, self.text(*ADDRESS)))
        )
        self.location = _linked("location", [_inside(Location, q) for q in self.building])
        found = _either(client, self.location, self.intervention_number())
        self.intervention = _linked("intervention", [_inside(Intervention, q) for q in found])
        found = _either(client, self.building, self.text("name", "number"))
        self.worksite = _linked("worksite", self.keys(Worksite, found))

    def keys(self, model, conditions: list[Q]) -> list[list[int]]:
        """Les clés qui répondent à chaque mot, en une lecture de la table."""
        rows = model.objects.order_by().values_list(
            "pk",
            *(
                Case(When(q, then=Value(True)), default=Value(False), output_field=BooleanField())
                for q in conditions
            ),
        )
        found = [[] for _ in conditions]
        for pk, *answers in rows:
            for keys, answer in zip(found, answers, strict=True):
                if answer:
                    keys.append(pk)
        return found

    def intervention_number(self) -> list[Q]:
        """La même règle, sans motif : un numéro est « 2026-0123 », des chiffres et un seul tiret
        (contrainte ``interventions_intervention_number_format``)."""
        return [
            Q(number__startswith=word) | Q(number__contains=f"-{word}")
            if word.isdigit()
            else Q(pk__in=[])
            for word in self.typed
        ]

    def text(self, *names: str) -> list[Q]:
        expression = search.full_text(*names) if len(names) > 1 else names[0]
        return search.each_matching(expression, self.typed)


def _inside(model, condition: Q):
    return model.objects.filter(condition).order_by().values("pk")


def _linked(name: str, found) -> list[Q]:
    """La clé ``name`` mène à l'un des objets trouvés, mot par mot."""
    return [Q(**{f"{name}__in": keys}) for keys in found]


def _either(*conditions: list[Q]) -> list[Q]:
    return [functools.reduce(operator.or_, each) for each in zip(*conditions, strict=True)]


LINKS = {
    DOC: ("building", "location", "intervention"),
    ATT: ("intervention",),
    WSDOC: ("worksite",),
    WSPHOTO: ("worksite",),
}


def _around(user, filters: Filters) -> _Around | None:
    """Ce qui entoure les fichiers, lu une fois pour toutes les sortes ; rien sans recherche."""
    if not filters.text:
        return None
    return _Around(search.words(filters.text), office=user.allows("office"))


def _text(queryset, around: _Around | None, *, source: str, with_label: bool):
    """Chaque mot tapé commence un mot du libellé, du nom du fichier ou de ce qui l'entoure."""
    if around is None:
        return queryset
    if not around.typed:
        return queryset.none()
    names = ("label", "original_name") if with_label else ("original_name",)
    # Les clés d'abord : le nom du fichier n'est lu que si rien autour ne répond.
    found = _either(*(getattr(around, link) for link in LINKS[source]), around.text(*names))
    return queryset.filter(*found)


def _since(queryset, filters: Filters):
    if not filters.period:
        return queryset
    days = PERIODS[filters.period][1]
    return queryset.filter(uploaded_at__gte=timezone.now() - timedelta(days=days))


# Une fonction par sorte : la requête filtrée (ou None si la sorte n'a rien à montrer ici), puis
# son alignement sur les colonnes de la réunion.


def _documents(user, filters: Filters, around=None):
    found = documents_visible_to(user)
    if filters.target == "chantiers":
        return None
    if filters.target == "entreprise":
        found = found.filter(building=None, location=None, intervention=None)
    elif filters.target == "immeubles":
        found = found.filter(Q(building__isnull=False) | Q(location__isnull=False))
    elif filters.target == "interventions":
        found = found.filter(intervention__isnull=False)
    nature = filters.nature
    if nature == Nature.VIDEO:
        found = found.filter(content_type__in=sorted(VIDEOS))
    elif nature == Nature.PLAN:
        found = found.filter(is_plan=True)
    elif nature == Nature.PHOTO:
        found = found.filter(content_type__in=sorted(IMAGES), is_plan=False)
    elif nature == Nature.DOCUMENT:
        # PDF et tableurs (ceux-ci au bureau seulement, D-489).
        found = found.filter(content_type__in=sorted({PDF, *SPREADSHEETS}), is_plan=False)
    elif nature == Nature.BON:
        return None
    return _text(_since(found, filters), around, source=DOC, with_label=True)


def _documents_aligned(found, *, place: bool = False):
    return _aligned(
        found,
        row_source=Value(DOC, output_field=CharField()),
        row_id=F("pk"),
        row_title=_title(with_label=True),
        row_name=F("original_name"),
        row_size=F("size"),
        row_type=F("content_type"),
        row_nature=Case(
            When(content_type__in=sorted(VIDEOS), then=Value(Nature.VIDEO.value)),
            When(is_plan=True, then=Value(Nature.PLAN.value)),
            When(content_type__in=sorted(IMAGES), then=Value(Nature.PHOTO.value)),
            default=Value(Nature.DOCUMENT.value),
            output_field=CharField(),
        ),
        row_at=F("uploaded_at"),
        row_author=F("uploaded_by_id"),
        row_intervention=F("intervention_id"),
        row_worksite=_null(),
        row_building=F("building_id"),
        row_location=F("location_id"),
        row_number=Value("", output_field=CharField()),
        row_team=F("team_visible"),
        row_prices=F("has_prices"),
        row_place=_place(
            Case(
                When(intervention__isnull=False, then=_street("intervention__location__building")),
                When(location__isnull=False, then=_street("location__building")),
                When(building__isnull=False, then=_street("building")),
                default=Value("Entreprise"),
                output_field=CharField(),
            ),
            place=place,
        ),
        row_filed=Value(True, output_field=BooleanField()),
    )


ATTACHMENT_NATURES = {
    Nature.BON: AttachmentKind.BON,
    Nature.PHOTO: AttachmentKind.PHOTO,
    Nature.DOCUMENT: AttachmentKind.DOCUMENT,
}


def _attachments(user, filters: Filters, around=None):
    if filters.target not in ("", "interventions"):
        return None
    found = attachments_visible_to(user).filter(removed_at__isnull=True)
    if filters.view == VIEW_DOCUMENTS:
        found = found.filter(kind=AttachmentKind.DOCUMENT)
    if filters.nature:
        if filters.nature not in ATTACHMENT_NATURES:
            return None
        found = found.filter(kind=ATTACHMENT_NATURES[filters.nature])
    return _text(_since(found, filters), around, source=ATT, with_label=False)


def _attachments_aligned(found, *, place: bool = False):
    return _aligned(
        found,
        row_source=Value(ATT, output_field=CharField()),
        row_id=F("pk"),
        row_title=_title(with_label=False),
        row_name=F("original_name"),
        row_size=F("size"),
        row_type=F("content_type"),
        row_nature=Case(
            When(kind=AttachmentKind.BON, then=Value(Nature.BON.value)),
            When(kind=AttachmentKind.PHOTO, then=Value(Nature.PHOTO.value)),
            default=Value(Nature.DOCUMENT.value),
            output_field=CharField(),
        ),
        row_at=F("uploaded_at"),
        row_author=F("uploaded_by_id"),
        row_intervention=F("intervention_id"),
        row_worksite=_null(),
        row_building=_null(),
        row_location=_null(),
        row_number=F("intervention__number"),
        row_team=F("visible_to_field"),
        row_prices=Value(False, output_field=BooleanField()),
        row_place=_place(_street("intervention__location__building"), place=place),
        row_filed=Case(
            When(kind=AttachmentKind.DOCUMENT, then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        ),
    )


WORKSITE_TYPES = {
    Nature.VIDEO: VIDEOS,
    Nature.PHOTO: IMAGES,
    Nature.DOCUMENT: {PDF, *SPREADSHEETS},
}


def _worksite_documents(user, filters: Filters, around=None):
    """Plans et documents des chantiers que la personne voit, avec la règle de
    ``worksites.access.field_documents`` : au terrain, montrés à l'équipe et sans prix."""
    if filters.target not in ("", "chantiers"):
        return None
    found = WorksiteDocument.objects.filter(
        worksite__in=worksites_visible_to(user), removed_at__isnull=True
    )
    if not user.allows("office"):
        found = found.filter(team_visible=True, has_prices=False)
    # Les sortes de la rubrique (D-694) : le même fichier a le même nom et la même icône, rangé ici
    # ou sur un chantier.
    if filters.nature == Nature.PLAN:
        found = found.filter(kind=WorksiteKind.PLAN)
    elif filters.nature in WORKSITE_TYPES:
        types = WORKSITE_TYPES[filters.nature]
        found = found.filter(kind=WorksiteKind.DOCUMENT, content_type__in=sorted(types))
    elif filters.nature:
        return None
    return _text(_since(found, filters), around, source=WSDOC, with_label=True)


def _worksite_documents_aligned(found, *, place: bool = False):
    return _aligned(
        found,
        row_source=Value(WSDOC, output_field=CharField()),
        row_id=F("pk"),
        row_title=_title(with_label=True),
        row_name=F("original_name"),
        row_size=F("size"),
        row_type=F("content_type"),
        row_nature=Case(
            When(kind=WorksiteKind.PLAN, then=Value(Nature.PLAN.value)),
            When(content_type__in=sorted(VIDEOS), then=Value(Nature.VIDEO.value)),
            When(content_type__in=sorted(IMAGES), then=Value(Nature.PHOTO.value)),
            default=Value(Nature.DOCUMENT.value),
            output_field=CharField(),
        ),
        row_at=F("uploaded_at"),
        row_author=F("uploaded_by_id"),
        row_intervention=_null(),
        row_worksite=F("worksite_id"),
        row_building=_null(),
        row_location=_null(),
        row_number=F("worksite__number"),
        row_team=F("team_visible"),
        row_prices=F("has_prices"),
        row_place=_place(F("worksite__name"), place=place),
        row_filed=Value(True, output_field=BooleanField()),
    )


def _worksite_photos(user, filters: Filters, around=None):
    """Photos des chantiers que la personne voit : seulement dans « Tous les fichiers »."""
    if filters.view != VIEW_ALL or filters.target not in ("", "chantiers"):
        return None
    if filters.nature not in ("", Nature.PHOTO):
        return None
    found = WorksitePhoto.objects.filter(
        worksite__in=worksites_visible_to(user), removed_at__isnull=True
    )
    return _text(_since(found, filters), around, source=WSPHOTO, with_label=False)


def _photo_title():
    """Titre d'une photo de chantier (relecture iOS du groupe 2, R-7, D-538) : son étape, sinon
    le chantier (écrit dessous), jamais le nom de son fichier (« etape-2-1.jpg »)."""
    return Case(
        When(
            step__isnull=False,
            then=Concat(Value("Photo de l'étape « "), F("step__label"), Value(" »")),
        ),
        default=Value("Photo du chantier"),
        output_field=CharField(),
    )


def _worksite_photos_aligned(found, *, place: bool = False):
    return _aligned(
        found,
        row_source=Value(WSPHOTO, output_field=CharField()),
        row_id=F("pk"),
        row_title=_photo_title(),
        row_name=F("original_name"),
        row_size=F("size"),
        # Une photo de chantier est une image ; son type n'est pas enregistré.
        row_type=Value("image/*", output_field=CharField()),
        row_nature=Value(Nature.PHOTO.value, output_field=CharField()),
        row_at=F("uploaded_at"),
        row_author=F("uploaded_by_id"),
        row_intervention=_null(),
        row_worksite=F("worksite_id"),
        row_building=_null(),
        row_location=_null(),
        row_number=F("worksite__number"),
        row_team=Value(True, output_field=BooleanField()),
        row_prices=Value(False, output_field=BooleanField()),
        row_place=_place(F("worksite__name"), place=place),
        row_filed=Value(False, output_field=BooleanField()),
    )


BRANCHES = {
    DOC: (_documents, _documents_aligned),
    ATT: (_attachments, _attachments_aligned),
    WSDOC: (_worksite_documents, _worksite_documents_aligned),
    WSPHOTO: (_worksite_photos, _worksite_photos_aligned),
}
# Fiche ouverte par une rangée, une page par sorte (R52-5, D-696).
SHEETS = {
    DOC: "documents:detail",
    ATT: "documents:attachment",
    WSDOC: "documents:worksite_document",
    WSPHOTO: "documents:worksite_photo",
}


def visibility(*, team_visible: bool, has_prices: bool) -> tuple[str, str]:
    """Pastille du bureau (FR-002) : libellé et ton. Un document à prix reste « Bureau
    seulement » : la marque « prix » s'écrit à côté (lot L5, C-G2, FR-034)."""
    if team_visible and not has_prices:
        return "Montré à l'équipe", "ok"
    return "Bureau seulement", "off"


@dataclass
class Row:
    source: str
    id: int
    title: str
    nature: str
    at: datetime
    url: str
    target_label: str
    author: str = ""
    team_visible: bool = False
    has_prices: bool = False
    content_type: str = ""
    place: str = ""  # le chantier ou la rue (dernières rangées seulement)
    # Vignette d'une photo (R-7, D-538) : celle du chantier ou de la pièce jointe.
    thumb_url: str = ""
    # Rue de l'intervention ou du chantier : on voit pourquoi une recherche l'a trouvé (R52-5).
    street: str = ""
    original_name: str = ""
    size: int = 0
    # Ce à quoi il est rattaché : intervention, lieu, immeuble, chantier, ou rien (l'entreprise).
    target: object = None

    @property
    def on_worksite(self) -> bool:
        return self.source in (WSDOC, WSPHOTO)

    @property
    def is_video(self) -> bool:
        return self.content_type in VIDEOS

    @property
    def is_image(self) -> bool:
        # « image/* » : une photo de chantier, dont le type n'est pas enregistré.
        return self.content_type.startswith("image/")

    @property
    def is_spreadsheet(self) -> bool:
        return self.content_type in SPREADSHEETS

    @property
    def icon(self) -> str:
        return ICONS.get(self.nature, "i-file")

    @property
    def file_kind(self) -> str:
        """Sorte du fichier, pour l'icône du bloc « Documents récents » (s1-13 : PDF rouge, image
        bleue) : ``pdf``, ``video``, ``sheet`` (un tableur, D-489) ou ``image`` (un plan en PDF a
        l'icône d'un PDF)."""
        if self.content_type == "application/pdf":
            return "pdf"
        if self.content_type.startswith("video/"):
            return "video"
        if self.content_type in SPREADSHEETS:
            return "sheet"
        return "image"

    @property
    def nature_label(self) -> str:
        return LABELS.get(self.nature, "Document")

    @property
    def visibility(self) -> tuple[str, str]:
        return visibility(team_visible=self.team_visible, has_prices=self.has_prices)


@dataclass
class Page:
    rows: list[Row] = field(default_factory=list)
    total: int = 0
    number: int = 1
    pages: int = 1

    @property
    def has_previous(self) -> bool:
        return self.number > 1

    @property
    def has_next(self) -> bool:
        return self.number < self.pages

    # Les noms de la page de Django : le gabarit commun des pages (D-606,
    # ``interventions/billing/_pages.html``) sert aussi cette liste.
    @property
    def has_other_pages(self) -> bool:
        return self.pages > 1

    @property
    def previous_page_number(self) -> int:
        return self.number - 1

    @property
    def next_page_number(self) -> int:
        return self.number + 1

    @property
    def paginator(self) -> SimpleNamespace:
        return SimpleNamespace(num_pages=self.pages)


def _branches(user, filters: Filters):
    # La liste réunie sert le bureau et le terrain : rien à un autre compte, un sous-traitant
    # compris, même si une route s'ouvrait par erreur (lot F11, R10).
    if not user.allows("office_or_field"):
        return
    around = _around(user, filters)
    for select, align in BRANCHES.values():
        found = select(user, filters, around)
        if found is not None:
            yield found, align


def _total(branches) -> int:
    """Somme des comptages des branches, mêmes filtres (revue, constat 7 : jamais le comptage
    d'une réunion), en une lecture : un comptage par branche, réunis, additionnés ici."""
    counted = [
        found.order_by()
        .annotate(row_all=Value(1))
        .values("row_all")
        .annotate(row_count=Count("pk"))
        .values_list("row_count", flat=True)
        for found, _ in branches
    ]
    if not counted:
        return 0
    combined = counted[0].union(*counted[1:], all=True) if len(counted) > 1 else counted[0]
    return sum(combined)


def count(user, filters: Filters) -> int:
    """Nombre de fichiers de la liste : la somme des comptages des branches."""
    return _total(list(_branches(user, filters)))


class _First(Func):
    """Les premiers éléments d'un tableau de PostgreSQL."""

    template = "(%(expressions)s)[1:%(size)s]"


def _found(branches, end: int) -> tuple[int, list[list[int]]]:
    """Le nombre de fichiers, et les ``end`` plus récents de chaque branche : le texte n'est
    comparé qu'une fois à chaque fichier (recette R22-5, D-800)."""
    counted = [
        found.order_by()
        .annotate(row_branch=Value(index))
        .values("row_branch")
        .annotate(
            row_count=Count("pk"),
            row_first=_First(
                ArrayAgg("pk", order_by=("-uploaded_at", "-pk")),
                size=end,
                output_field=ArrayField(BigIntegerField()),
            ),
        )
        .values_list("row_branch", "row_count", "row_first")
        for index, (found, _) in enumerate(branches)
    ]
    first = [[] for _ in branches]
    total = 0
    if counted:
        for index, number, ids in counted[0].union(*counted[1:], all=True):
            total += number
            first[index] = ids
    return total, first


def page(user, filters: Filters, number: int = 1, *, size: int = PAGE_SIZE) -> Page:
    branches = list(_branches(user, filters))
    number = max(1, number)
    if filters.text and number * size <= FIRST:
        total, first = _found(branches, number * size)
        # Les mêmes branches, donc les mêmes droits, réduites aux fichiers déjà trouvés.
        plain = _branches(user, replace(filters, text=""))
        branches = [
            (found.filter(pk__in=ids), align)
            for (found, align), ids in zip(plain, first, strict=True)
            if ids
        ]
    else:
        total = _total(branches)
    pages = max(1, -(-total // size))
    number = min(number, pages)
    if not total:
        return Page(total=0, number=1, pages=1)
    aligned = [align(found) for found, align in branches]
    combined = aligned[0].union(*aligned[1:], all=True) if len(aligned) > 1 else aligned[0]
    start = (number - 1) * size
    found = list(combined.order_by("-row_at", "-row_source", "-row_id")[start : start + size])
    return Page(rows=rows(user, found), total=total, number=number, pages=pages)


def one(user, source: str, pk: int) -> Row | None:
    """La rangée d'un seul fichier, pour sa fiche : celle que cette personne trouve dans « Tous les
    fichiers », par la même branche et donc avec les mêmes droits ; ``None`` sinon (D-280)."""
    if not user.allows("office_or_field"):
        return None
    select, align = BRANCHES[source]
    found = list(align(select(user, Filters(view=VIEW_ALL)).filter(pk=pk)))
    return rows(user, found)[0] if found else None


def rows(user, found: list[dict]) -> list[Row]:
    """Rangées affichables ; les objets liés sont lus par sorte, une requête chacune."""
    interventions = _by_id(
        Intervention.objects.select_related("location__building"),
        {item["row_intervention"] for item in found},
    )
    worksites = _by_id(
        Worksite.objects.select_related("building"), {item["row_worksite"] for item in found}
    )
    buildings = _by_id(Building.objects.all(), {item["row_building"] for item in found})
    locations = _by_id(
        Location.objects.select_related("building"), {item["row_location"] for item in found}
    )
    authors = _by_id(get_user_model().objects.all(), {item["row_author"] for item in found})
    result = []
    for item in found:
        target = (
            interventions.get(item["row_intervention"])
            or worksites.get(item["row_worksite"])
            or locations.get(item["row_location"])
            or buildings.get(item["row_building"])
        )
        author = authors.get(item["row_author"])
        source, pk, nature = item["row_source"], item["row_id"], item["row_nature"]
        result.append(
            Row(
                source=source,
                id=pk,
                title=item["row_title"],
                nature=nature,
                at=item["row_at"],
                url=reverse(SHEETS[source], args=[pk]),
                target_label=targets.label(target),
                author=author.display_name if author else "",
                team_visible=item["row_team"],
                has_prices=item["row_prices"],
                content_type=item["row_type"],
                thumb_url=_thumb_url(source, pk, nature, item["row_number"]),
                street=targets.street(target),
                original_name=item["row_name"],
                size=item["row_size"],
                target=target,
            )
        )
    return result


def latest(user, filters: Filters, size: int) -> list[Row]:
    """Les derniers fichiers de la liste, en une lecture : titre, nature, date, adresse et le
    chantier ou la rue (« Entreprise » pour un document de l'entreprise), sans rattachement ni
    auteur (tableau de bord, « Documents récents »)."""
    branches = list(_branches(user, filters))
    if not branches:
        return []
    aligned = [align(found, place=True) for found, align in branches]
    combined = aligned[0].union(*aligned[1:], all=True) if len(aligned) > 1 else aligned[0]
    return [
        Row(
            source=item["row_source"],
            id=item["row_id"],
            title=item["row_title"],
            nature=item["row_nature"],
            at=item["row_at"],
            url=reverse(SHEETS[item["row_source"]], args=[item["row_id"]]),
            target_label="",
            content_type=item["row_type"],
            place=item["row_place"],
        )
        for item in combined.order_by("-row_at", "-row_source", "-row_id")[:size]
    ]


def _by_id(queryset, ids) -> dict:
    ids = {pk for pk in ids if pk is not None}
    return {item.pk: item for item in queryset.filter(pk__in=ids)} if ids else {}


def _thumb_url(source: str, pk: int, nature: str, number: str) -> str:
    """Vignette d'une photo de chantier ou d'une photo jointe à une intervention (R-7, D-538) ;
    chaque adresse contrôle à nouveau les droits de la personne."""
    if source == WSPHOTO:
        return reverse("worksites:photo_thumb", args=[number, pk])
    if source == ATT and nature == Nature.PHOTO:
        return reverse("attachments:thumb", args=[pk])
    return ""
