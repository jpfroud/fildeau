"""Lectures du dépôt (spec 017) : chaque page lit un nombre fixe de requêtes, quel que soit le
nombre d'articles ou de mouvements (SC-007). Aucun prix (D-106).

Règle de recherche commune au téléphone, à la liste du bureau et à la recherche globale : chaque
mot tapé est un morceau du nom, de la famille ou de l'emplacement, accents et majuscules
ignorés (``apps.core.search.containing``) ; jamais un article archivé hors du filtre
« Archivés » (FR-004, FR-019).
"""

from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace

from django.db.models import Count, Exists, F, OuterRef, Q
from django.utils import timezone

from apps.core.search import containing, enough
from apps.interventions.access import interventions_assigned_to
from apps.interventions.models import (
    FIELD_DONE,
    FIELD_OPEN,
    Intervention,
    Visit,
    VisitOutcome,
)
from apps.interventions.planning import START_MINUTE
from apps.worksites import states
from apps.worksites.access import worksites_visible_to
from apps.worksites.models import Step, Worksite

from .models import RECOUNTS, Article, Family, Kind, Movement
from .services import LINE_GONE, UNIT_CHANGED_SINCE, day_bounds  # noqa: F401 (lus par les tests)

# Résultats de la recherche du téléphone (R7).
FIELD_RESULTS = 20


def searched(articles, text: str):
    """Chaque mot est un morceau du nom, de la famille ou de l'emplacement."""
    for word in text.split():
        articles = articles.filter(
            containing("name", word)
            | containing("family__name", word)
            | containing("location", word)
        )
    return articles


@dataclass(frozen=True)
class Results:
    """Résultats de la recherche du téléphone : ``more`` quand un 21e article existe (« Précisez
    votre recherche », R7) ; ``asked`` quand une recherche a été demandée."""

    articles: list
    more: bool = False
    asked: bool = False


def field_articles(text: str = "") -> Results:
    """Articles proposés au terrain, cherchés dans tout le dépôt (deux lettres au moins) : actifs
    seulement, au plus ``FIELD_RESULTS``, par famille puis par nom (R7). Rien sans critère."""
    if not enough(text):
        return Results([])
    articles = searched(Article.objects.filter(archived_at__isnull=True), text)
    rows = articles.select_related("family").order_by("family__name", "name", "pk")
    found = list(rows[: FIELD_RESULTS + 1])
    return Results(found[:FIELD_RESULTS], more=len(found) > FIELD_RESULTS, asked=True)


def family_articles(family: Family, number: int = 1) -> Page:
    """Tous les articles actifs d'une famille, par nom et par pages (R56-4, D-695) : une liste qui
    s'arrête au vingtième sans le dire fait croire que l'article n'existe pas."""
    articles = Article.objects.filter(family=family, archived_at__isnull=True)
    total = articles.count()
    number, pages = _bounds(total, number)
    rows = articles.select_related("family").order_by("name", "pk")[_slice(number)]
    return Page(list(rows), total, number, pages)


def field_families() -> list[Family]:
    """Familles qui ont au moins un article actif, par nom (filtre du téléphone)."""
    active = Article.objects.filter(family=OuterRef("pk"), archived_at__isnull=True)
    return list(Family.objects.filter(Exists(active)).order_by("name"))


def open_interventions(actor) -> list[Intervention]:
    """Interventions proposées : affectées à la personne, « Planifiées » ou « En cours » ; celles
    du jour d'abord, dans l'ordre du planning, puis celles finies aujourd'hui, puis celles à venir,
    puis celles dont la date est passée, le jour le plus proche en tête (D-688).

    Finies aujourd'hui (recette R60-1, D-809) : un siphon pris et oublié se note encore. Celle que
    le bureau a close entre-temps reste dans la liste, qui ne trahit pas la facture (D-031) ; le
    refus, neutre, vient à l'envoi."""
    today = timezone.localdate()
    start, end = day_bounds()
    finished = Visit.objects.filter(
        intervention=OuterRef("pk"),
        outcome=VisitOutcome.TERMINEE,
        recorded_at__gte=start,
        recorded_at__lt=end,
    )

    def nearest(job) -> tuple:
        if job.is_field_done:
            return 0, 1, job.start_minute, job.number
        appointment = job.appointment
        if not appointment:
            return 3, 0, 0, job.number
        if appointment.covers(today):
            rank, days = 0, 0
        elif appointment.start_date > today:
            rank, days = 1, (appointment.start_date - today).days
        else:
            rank, days = 2, (today - appointment.end_date).days
        return rank, days, job.start_minute, job.number

    found = (
        interventions_assigned_to(actor)
        .filter(Q(status__in=FIELD_OPEN) | Q(Exists(finished), status__in=FIELD_DONE))
        .select_related("location__building")
        .annotate(start_minute=START_MINUTE)
    )
    return sorted(found, key=nearest)


def open_worksites(actor) -> list[Worksite]:
    """Chantiers proposés : ceux que la personne peut ouvrir, « En préparation » ou « En cours »
    (nom, rue) ; ceux dont une étape court aujourd'hui d'abord (``is_today``, D-688), puis par
    nom ; l'état se lit en une requête (``with_progress``)."""
    today = timezone.localdate()
    current = Step.objects.active().filter(
        worksite=OuterRef("pk"), done_at__isnull=True, start_date__lte=today, end_date__gte=today
    )
    rows = (
        worksites_visible_to(actor)
        .with_progress(today)
        .annotate(is_today=Exists(current))
        .select_related("building")
        .order_by("-is_today", "name", "number")
    )
    return [row for row in rows if states.summary(row, today).is_active]


@dataclass(frozen=True)
class TodayTake:
    """Une prise du jour de la personne, non annulée, et ce que « Annuler » en dirait (FR-015)."""

    movement: Movement
    refusal: str = ""

    @property
    def can_cancel(self) -> bool:
        return not self.refusal

    @property
    def quantity(self):
        """Quantité prise, positive (le mouvement la porte en négatif)."""
        return -self.movement.quantity


def todays_takes(actor) -> list[TodayTake]:
    """« Mes prises du jour » : prises du jour suisse de la personne, non annulées, de la plus
    récente à la plus ancienne. Une prise dont la ligne a été retirée ou corrigée sans
    annulation, ou dont l'unité de l'article a changé, reste affichée sans « Annuler », avec sa
    raison (FR-015, FR-017)."""
    start, end = day_bounds()
    rows = (
        Movement.objects.filter(
            actor=actor, kind=Kind.TAKE, created_at__gte=start, created_at__lt=end
        )
        .exclude(undone())
        .select_related("article", "intervention", "material_line", "worksite")
        .order_by("-created_at", "-pk")
    )
    takes = []
    for movement in rows:
        refusal = ""
        line = movement.material_line
        if line is not None and line.removed_at is not None:
            refusal = LINE_GONE
        elif movement.article.unit != movement.unit:
            refusal = UNIT_CHANGED_SINCE
        takes.append(TodayTake(movement, refusal))
    return takes


# Bureau (US2 ; FR-004, FR-019) ------------------------------------------------------------

# Rangées par page : la liste, la fiche d'un article et les mouvements.
LIST_SIZE = 50
# Filtres de la liste : clé de l'adresse et libellé (« Tous » par défaut).
FILTERS = (
    ("tous", "Tous"),
    ("a-racheter", "À racheter"),
    ("negatif", "Négatif"),  # R-90 : « Archivés » ne passe plus seul à la ligne au téléphone
    ("archives", "Archivés"),
)
DEFAULT_FILTER = "tous"
# Noms des comptages du filtre (des noms de colonnes SQL, sans trait d'union).
_COUNTED = {"tous": "all", "a-racheter": "low", "negatif": "negative", "archives": "archived"}


def list_filter(key: str) -> Q:
    """« À racheter » : actif, avec un seuil, au seuil ou en dessous, et tout stock négatif,
    même sans seuil : c'est la liste des achats (G3) ; un article archivé n'apparaît et ne compte
    que dans « Archivés » (data-model.md)."""
    active = Q(archived_at__isnull=True)
    if key == "a-racheter":
        return active & (
            Q(threshold__isnull=False, quantity__lte=F("threshold")) | Q(quantity__lt=0)
        )
    if key == "negatif":
        return active & Q(quantity__lt=0)
    if key == "archives":
        return Q(archived_at__isnull=False)
    return active


@dataclass(frozen=True)
class Page:
    """Une page de rangées et ses voisines ; ``counts`` : nombre de chaque filtre (liste) ou de
    chaque type (mouvements) ; ``kept`` : mouvements qui comptent, sans les prises annulées
    (fiche d'un article, D-686)."""

    rows: list
    total: int = 0
    number: int = 1
    pages: int = 1
    counts: dict | None = None
    kept: int = 0

    @property
    def has_previous(self) -> bool:
        return self.number > 1

    @property
    def has_next(self) -> bool:
        return self.number < self.pages

    # Ce que lit le gabarit commun des pages (interventions/billing/_pages.html), comme sur une
    # page de Django : le dépôt n'a plus sa copie (décision 9, D-606).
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


def _bounds(total: int, number: int) -> tuple[int, int]:
    pages = max(1, -(-total // LIST_SIZE))
    return min(max(1, number), pages), pages


def _slice(number: int) -> slice:
    return slice((number - 1) * LIST_SIZE, number * LIST_SIZE)


def _office_articles(text: str, family: Family | None):
    """Articles cherchés par le bureau, par famille puis par nom."""
    articles = searched(Article.objects.all(), text)
    if family is not None:
        # Le lien d'une famille montre cette famille exactement, pas une recherche de son nom (F7).
        articles = articles.filter(family=family)
    return articles.select_related("family").order_by("family__name", "family_id", "name", "pk")


def shopping_list(text: str = "", family: Family | None = None) -> list[Article]:
    """La liste « À racheter » entière, sans pages : la feuille imprimée (D-691)."""
    return list(_office_articles(text, family).filter(list_filter("a-racheter")))


def office_list(
    text: str = "", key: str = DEFAULT_FILTER, number: int = 1, family: Family | None = None
) -> Page:
    """Liste du bureau, par famille puis par nom : les nombres des quatre filtres en une
    lecture (la recherche comprise), puis la page demandée (SC-007)."""
    articles = _office_articles(text, family)
    counted = articles.aggregate(
        **{_COUNTED[name]: Count("pk", filter=list_filter(name)) for name, _ in FILTERS}
    )
    counts = {name: counted[_COUNTED[name]] for name, _ in FILTERS}
    total = counts[key]
    number, pages = _bounds(total, number)
    rows = []
    if total:
        rows = list(articles.filter(list_filter(key))[_slice(number)])
    return Page(rows, total, number, pages, counts)


# Lecture des mouvements (D-686) ---------------------------------------------------------------
#
# Une prise annulée reste dans la liste, barrée, avec « annulée le … par … » ; elle ne compte dans
# aucun total. Son annulation parle d'elle : même chantier, même intervention. Le stock, lui, est
# toujours la somme de tous les mouvements.
#
# Le lien d'une annulation à sa prise ne se lit jamais par une jointure de la table avec elle-même
# ni par une recherche à chaque ligne : quand PostgreSQL n'a pas ses statistiques (base restaurée,
# envoi en masse), il croit la table presque vide et relit alors tout un index par mouvement,
# 20 secondes pour 10 000. Un ensemble lu une fois reste rapide, statistiques ou non
# (tests/stock/test_performance.py).


def undone() -> Q:
    """La prise a été annulée : son numéro est parmi ceux que les annulations visent."""
    return Q(pk__in=Movement.objects.filter(cancels__isnull=False).values("cancels"))


def _read(found, rows: slice) -> list[Movement]:
    """Une page de mouvements, du plus récent au plus ancien ; chaque prise annulée porte son
    annulation (``cancellation`` : quand, par qui), et chaque annulation la prise qu'elle vise.
    Trois lectures, quel que soit leur nombre : les numéros de la page, ses lignes, puis les
    mouvements qui leur sont liés."""
    keys = list(found.order_by("-created_at", "-pk").values_list("pk", flat=True)[rows])
    moves = list(
        Movement.objects.filter(pk__in=keys)
        .select_related("article", "actor", "intervention", "worksite")
        .order_by("-created_at", "-pk")
    )
    takes = [move.cancels_id for move in moves if move.cancels_id]
    linked = Movement.objects.filter(Q(pk__in=takes) | Q(cancels__in=keys)).select_related(
        "actor", "intervention", "worksite"
    )
    by_number = {move.pk: move for move in linked}
    cancellations = {move.cancels_id: move for move in by_number.values() if move.cancels_id}
    for move in moves:
        move.cancellation = cancellations.get(move.pk)
        if move.cancels_id:
            move.cancels = by_number[move.cancels_id]
    return moves


# Fiche d'un article (décision 9) : les dix derniers mouvements, les autres derrière « Voir tout ».
LATEST = 10


def _article_totals(article: Article) -> tuple[int, int]:
    """Lignes de l'historique d'un article, et combien comptent (sans les prises annulées)."""
    found = Movement.objects.filter(article=article).aggregate(
        rows=Count("pk"), kept=Count("pk", filter=~undone())
    )
    return found["rows"], found["kept"]


def latest_article_movements(article: Article) -> Page:
    """Les dix derniers mouvements d'un article et leur nombre (fiche, décision 9) ; le même
    nombre de lectures quel que soit l'historique."""
    moves = _read(Movement.objects.filter(article=article), slice(0, LATEST))
    total, kept = _article_totals(article)
    return Page(moves, total, kept=kept)


def article_movements(article: Article, number: int = 1) -> Page:
    """Mouvements d'un article, du plus récent au plus ancien, par pages (« Voir tout » de la
    fiche, FR-020)."""
    total, kept = _article_totals(article)
    number, pages = _bounds(total, number)
    moves = _read(Movement.objects.filter(article=article), _slice(number))
    return Page(moves, total, number, pages, kept=kept)


def families_with_counts() -> list[Family]:
    """Familles par nom avec leur nombre d'articles (actifs, et archivés compris)."""
    return list(
        Family.objects.annotate(
            articles_total=Count("articles"),
            active_total=Count("articles", filter=Q(articles__archived_at__isnull=True)),
        ).order_by("name")
    )


# Mouvements (US4 ; FR-020) ------------------------------------------------------------------

# Filtre « type » de la page des mouvements : clé de l'adresse, type, libellé. « Inventaires »
# montre aussi les unités changées : le stock y a été recompté (D-693).
MOVEMENT_TYPES = (
    ("prises", Kind.TAKE, "Prises"),
    ("annulations", Kind.CANCEL, "Annulations"),
    ("entrees", Kind.ENTRY, "Entrées"),
    ("inventaires", Kind.COUNT, "Inventaires"),
    ("depart", Kind.START, "Stock de départ"),
)


def _moved(worksite=None, text: str = ""):
    """Mouvements d'un chantier et des articles cherchés (G14 : nom, famille ou emplacement) ;
    l'annulation d'une prise du chantier est au chantier, comme elle (D-686). Les articles
    cherchés sont lus d'abord : une liste de numéros, jamais une jointure (voir plus haut)."""
    found = Movement.objects.all()
    if worksite is not None:
        takes = Movement.objects.filter(worksite=worksite)
        found = found.filter(Q(worksite=worksite) | Q(cancels__in=takes))
    if text.split():
        articles = searched(Article.objects.all(), text)
        found = found.filter(article__in=list(articles.values_list("pk", flat=True)))
    return found


def movements(kind: str = "", worksite=None, number: int = 1, text: str = "") -> Page:
    """Tous les mouvements, du plus récent au plus ancien, par pages de 50 ; filtrés par type,
    par chantier (encadré de la fiche d'un chantier) et par article. ``counts`` : le nombre de
    chaque type, pour les filtres (décision 16), où une prise annulée ne compte pas, comme sur la
    fiche du chantier (D-686). Lectures fixes (SC-007)."""
    found = _moved(worksite, text)
    lines, counts = Counter(), Counter()
    for row in (
        found.order_by()
        .values("kind")
        .annotate(rows=Count("pk"), kept=Count("pk", filter=~undone()))
    ):
        name = Kind.COUNT.value if row["kind"] in RECOUNTS else row["kind"]
        lines[name] += row["rows"]
        counts[name] += row["kept"]
    if kind:
        found = found.filter(kind__in=RECOUNTS if kind == Kind.COUNT else (kind,))
    total = lines[kind] if kind else lines.total()
    number, pages = _bounds(total, number)
    return Page(_read(found, _slice(number)), total, number, pages, counts)
