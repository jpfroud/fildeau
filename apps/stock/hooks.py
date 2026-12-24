"""Inscriptions du dépôt dans les registres des apps du dessous (spec 017, T016 ;
contracts/routes.md « Registres »).

Les interventions et les chantiers ne connaissent pas le dépôt (tests/test_boundaries.py) : il
s'inscrit au démarrage (``StockConfig.ready``). L'action « J'ai pris au dépôt » de la fiche du
terrain ne lit rien ; l'encadré « Matériel pris au dépôt » d'un chantier lit un nombre fixe de
lignes, quel que soit le nombre de prises.
"""

from urllib.parse import urlencode

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import SafeString

from apps.interventions.extensions import FieldAction, LineOrigin
from apps.worksites import states
from apps.worksites.models import Worksite

from . import display, services
from .models import Kind, Movement
from .queries import undone

TAKE_LABEL = "J'ai pris au dépôt"
# Encadré de la fiche d'un chantier (FR-028) : les dix dernières prises non annulées.
SHEET_SHOWN = 10


def take_action(request, intervention) -> list[FieldAction]:
    """« J'ai pris au dépôt », intervention déjà choisie, pour qui va sur le terrain ; l'appelant
    ne le demande que pour une intervention ouverte (FR-028)."""
    if not request.user.allows("field"):
        return []
    url = f"{reverse('stock:take')}?intervention={intervention.number}"
    return [FieldAction(label=TAKE_LABEL, url=url, icon="i-box-out")]


def sheet_takes(worksite):
    """Prises non annulées rattachées à ce chantier, les plus récentes d'abord."""
    return (
        Movement.objects.filter(worksite=worksite, kind=Kind.TAKE)
        .exclude(undone())
        .order_by("-created_at", "-pk")
    )


def worksite_box(request, worksite) -> SafeString:
    """Encadré « Matériel pris au dépôt » de l'onglet « Étapes » (FR-028) : à qui peut ouvrir la
    fiche ; « J'ai pris au dépôt » à qui peut y rattacher une prise, chantier « En préparation »
    ou « En cours » ; « Voir les prises » au bureau (mouvements filtrés par ce chantier)."""
    found = sheet_takes(worksite)
    total = found.count()
    takes = list(found.select_related("article", "actor")[:SHEET_SHOWN])
    take_url = ""
    if request.user.allows("field"):
        row = Worksite.objects.with_progress(timezone.localdate()).get(pk=worksite.pk)
        if states.summary(row, timezone.localdate()).is_active:
            take_url = f"{reverse('stock:take')}?chantier={worksite.number}"
    movements_url = ""
    if request.user.allows("office"):
        query = urlencode({"type": "prises", "chantier": worksite.number})
        movements_url = f"{reverse('stock:movements')}?{query}"
    context = {
        "takes": takes,
        "total": total,
        "shown": len(takes),
        "take_url": take_url,
        "movements_url": movements_url,
    }
    return render_to_string("stock/_sheet_box.html", context, request=request)


def on_material_removed(line, actor) -> None:
    """Retrait d'une ligne par son auteur, depuis l'écran « Matériel » ou par « Annuler » : la
    prise de cette ligne est annulée le jour même ; une prise d'un autre jour refuse le retrait
    (FR-017, D-689)."""
    services.cancel_for_line(line, actor)


def line_origins(ids) -> dict[int, LineOrigin]:
    """Lignes de matériel venues du dépôt (R50-5, D-689) : « Le matériel revient au dépôt. » dans
    la question du jour même ; ensuite « demandez au bureau » à la place de « Retirer » ; une fois
    la prise annulée, ce qui est revenu."""
    takes = Movement.objects.filter(material_line_id__in=ids, kind=Kind.TAKE)
    found = {}
    for take in takes.annotate(is_undone=undone()).select_related("article"):
        if take.is_undone:
            what = f"{display.amount_text(-take.quantity, take.unit)} {take.article.name}"
            origin = LineOrigin(done=f"Matériel retiré : {what}, de retour au dépôt.")
        elif not services.is_from_today(take):
            day = timezone.localtime(take.created_at)
            origin = LineOrigin(kept=f"Pris au dépôt le {day:%d.%m.%Y} : demandez au bureau.")
        elif take.article.unit != take.unit:
            origin = LineOrigin(asks=services.UNIT_CHANGED_SINCE)
        else:
            origin = LineOrigin(asks="Le matériel revient au dépôt.")
        found[take.material_line_id] = origin
    return found


def register() -> None:
    from apps.core import search
    from apps.interventions import extensions
    from apps.worksites import boxes

    from .search import ArticleSearch

    extensions.register_field_action(take_action)
    boxes.register(worksite_box, tabs=("etapes",))
    # Groupe « Dépôt » de la recherche globale, après « Employés » (FR-031).
    search.register("depot", ArticleSearch())
    # Ligne venue du dépôt retirée par son auteur : la prise est annulée (research.md R4), et
    # l'écran « Matériel » le dit d'avance (D-689).
    extensions.register_material_listener(on_material_removed)
    extensions.register_line_origins(line_origins)
