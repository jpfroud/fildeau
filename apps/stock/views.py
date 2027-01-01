"""Écrans du dépôt au bureau (spec 017, US2 et US4 ; contracts/routes.md).

Réservés au bureau, Direction et Bureau (FR-026) : un technicien reçoit 403, un visiteur est
renvoyé à la connexion. Chaque geste passe par ``services``, sous ses verrous ; un POST répond
par une redirection (PRG), une erreur de saisie réaffiche le formulaire avec ses messages.
Aucun prix nulle part (FR-027).
"""

from itertools import groupby
from operator import attrgetter
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core import back
from apps.core.policies import access_policy
from apps.core.seen import locked, locked_row
from apps.core.submissions import ALREADY, AlreadyRecordedError, recorded_once
from apps.worksites.models import Worksite

from . import forms, queries, services
from .models import Article, Family, StockSettings

office = access_policy("office")
direction = access_policy("direction")

SEARCH_LENGTH = 100
BACK_LABEL = "Retour au dépôt"
NO_CHANGE = "Aucune modification."


def _number(value) -> int:
    try:
        return max(1, int(value))
    except TypeError, ValueError:
        return 1


def _family(value: str) -> Family | None:
    """La famille d'une adresse ; aucune si ce n'est pas un nombre, jamais la première venue."""
    known = value.isascii() and value.isdigit()
    return Family.objects.filter(pk=value).first() if known and len(value) < 19 else None


def _url(name: str, **params) -> str:
    kept = {key: value for key, value in params.items() if value not in (None, "")}
    return reverse(name) + (f"?{urlencode(kept)}" if kept else "")


def _page_query(**params) -> dict:
    """Les autres paramètres de la liste, que gardent les liens du gabarit commun des pages
    (« ?<query>&page=N »)."""
    kept = {key: value for key, value in params.items() if value not in (None, "")}
    return {"query": urlencode(kept)}


def _form(
    request,
    form,
    *,
    title: str,
    back_url: str,
    submit: str,
    article=None,
    show_stock=False,
    stock_mode="",
    back_label=BACK_LABEL,
    template="stock/form.html",
):
    context = {
        "form": form,
        "title": title,
        "back_url": back_url,
        "back_label": back_label,
        "submit": submit,
        "article": article,
        "show_stock": show_stock,
        "stock_mode": stock_mode,
        # R-18 : un article exige une famille ; sans aucune famille, le formulaire le dit.
        "no_family": "family" in form.fields and not Family.objects.exists(),
    }
    return render(request, template, context)


# Liste --------------------------------------------------------------------------------------


def _by_family(articles) -> list[tuple[Family, list[Article]]]:
    return [(family, list(items)) for family, items in groupby(articles, attrgetter("family"))]


@office
@require_GET
def index(request):
    """Articles par famille (s1-16) : recherche en tête, filtres avec leur nombre, 50 par page."""
    search = (request.GET.get("q") or "").strip()[:SEARCH_LENGTH]
    key = request.GET.get("filtre", queries.DEFAULT_FILTER)
    if key not in dict(queries.FILTERS):
        key = queries.DEFAULT_FILTER
    # Le lien d'une famille (page « Familles ») montre cette famille seule (F7) ; aucune
    # lecture de plus sans ce choix.
    shown = None
    if request.GET.get("famille"):
        shown = _family(request.GET["famille"])
    kept = shown.pk if shown else None
    page = queries.office_list(search, key, _number(request.GET.get("page")), family=shown)
    chosen = None if key == queries.DEFAULT_FILTER else key
    filters = [
        (
            label,
            page.counts[name],
            name == key,
            _url(
                "stock:index",
                q=search,
                famille=kept,
                filtre=None if name == queries.DEFAULT_FILTER else name,
            ),
        )
        for name, label in queries.FILTERS
    ]
    # « À racheter » s'imprime (G3) : la feuille porte toute la liste, pas la page affichée (D-691).
    printed = page.total and key == "a-racheter"
    context = {
        "page": page,
        "groups": _by_family(page.rows),
        "sheet": _by_family(queries.shopping_list(search, shown)) if printed else [],
        "today": timezone.localdate(),
        "filters": filters,
        "filter": key,
        "search": search,
        "family": shown,
        "all_families_url": _url("stock:index", q=search, filtre=chosen),
        # Liste vide (B-F13) : l'action suivante de la carte.
        "clear_search_url": _url("stock:index", famille=kept, filtre=chosen),
        "all_filters_url": _url("stock:index", q=search, famille=kept),
        "field": request.user.allows("field"),
        **_page_query(q=search, famille=kept, filtre=chosen),
    }
    # « ‹ » de la fiche d'un article et de « Nouvel article » : la même liste (R51-8).
    back.remember(request, f"Retour à la famille « {shown.name} »" if shown else BACK_LABEL)
    return render(request, "stock/index.html", context)


# Articles -----------------------------------------------------------------------------------


@office
@require_http_methods(["GET", "POST"])
def article_new(request):
    back_url, back_label = back.back_to(request, reverse("stock:index"), BACK_LABEL)
    page = {
        "title": "Nouvel article",
        "back_url": back_url,
        "back_label": back_label,
        "submit": "Enregistrer l'article",
    }
    if request.method != "POST":
        initial = {}
        chosen = request.GET.get("famille")
        if chosen and (family := _family(chosen)):
            initial["family"] = family.pk
        return _form(request, forms.ArticleForm(initial=initial), **page)
    form = forms.ArticleForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            article = services.create_article(
                actor=request.user,
                family=data["family"],
                name=data["name"],
                unit=data["unit"],
                quantity=data["quantity"],
                threshold=data["threshold"],
                location=data["location"],
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Article enregistré.")
            return redirect("stock:article", pk=article.pk)
    return _form(request, form, **page)


@office
@require_GET
def article(request, pk):
    """Fiche : carte de l'article, gestes, les dix derniers mouvements puis « Voir tout »
    (décision 9) : tous, par pages de 50, le changement de page en haut et en bas (FR-020)."""
    item = get_object_or_404(Article.objects.select_related("family", "archived_by"), pk=pk)
    everything = request.GET.get("mouvements") == "tout"
    base = reverse("stock:article", args=[item.pk]) + "?mouvements=tout"
    if everything:
        page = queries.article_movements(item, _number(request.GET.get("page")))
    else:
        page = queries.latest_article_movements(item)
    back_url, back_label = back.back_to(request, reverse("stock:index"), BACK_LABEL)
    context = {
        "article": item,
        "page": page,
        "everything": everything,
        "all_url": base + "#stock-moves-title",
        "query": "mouvements=tout",
        "back_url": back_url,
        "back_label": back_label,
    }
    return render(request, "stock/article.html", context)


def _edit_refused(request, item: Article, error: ValidationError):
    """« Modifier l'article » après un refus du service : la fiche relue, la saisie gardée, le
    stock de maintenant (revue R3)."""
    item.refresh_from_db()
    stale = isinstance(error, services.StaleArticleError)
    if stale and request.POST.get("version"):
        # Page ouverte avant la mise à jour, sans empreinte (D-071) : la version à jour.
        messages.error(request, error.message)
        return forms.ArticleEditForm(article=item)
    data = request.POST.copy()
    if isinstance(error, services.StockChangedError):
        # Dit par ce refus seulement : sinon une prise passée entre-temps serait effacée (D-891).
        data["last_movement"] = services.last_movement(item)
    form = forms.ArticleEditForm(data, article=item)
    if form.is_valid():  # sinon, l'empreinte a déjà nommé ce qui a changé entre-temps
        form.add_error(None, services.SAME_MOMENT if stale else error)
    return form


@office
@require_http_methods(["GET", "POST"])
def article_edit(request, pk):
    """Modifier un article. Une unité changée redemande le stock et le seuil dans la nouvelle
    (R51-5, D-693) : HTMX ne reçoit que ces deux champs."""
    item = get_object_or_404(Article.objects.select_related("family"), pk=pk)
    page = {
        "title": "Modifier l'article",
        "back_url": reverse("stock:article", args=[item.pk]),
        "submit": "Enregistrer",
        "article": item,
        "template": "stock/article_edit.html",
    }
    if request.method != "POST":
        if request.htmx:
            form = forms.ArticleEditForm(article=item, unit=request.GET.get("unit", ""))
            return render(request, "stock/_unit_fields.html", {"form": form})
        return _form(request, forms.ArticleEditForm(article=item), **page)
    form = forms.ArticleEditForm(request.POST, article=item)
    if form.is_valid():
        data = form.cleaned_data
        opened = request.POST.get("version")  # seulement une page d'avant la mise à jour (D-071)
        try:
            changed = services.update_article(
                item,
                actor=request.user,
                version=_number(opened) if opened else item.version,
                family=data["family"],
                name=data["name"],
                unit=data["unit"],
                threshold=data["threshold"],
                location=data["location"],
                counted=data.get("stock"),
                seen=data.get("last_movement"),
            )
        except ValidationError as error:
            form = _edit_refused(request, item, error)
        else:
            if changed:
                messages.success(request, "Article modifié.")
            else:
                messages.info(request, NO_CHANGE)
            return redirect("stock:article", pk=item.pk)
    return _form(request, form, **page)


@office
@require_POST
def archive(request, pk):
    item = get_object_or_404(Article, pk=pk)
    if services.archive(item, actor=request.user):
        messages.success(request, "Article archivé : il n'est plus proposé aux prises.")
    return redirect("stock:article", pk=item.pk)


@office
@require_POST
def reactivate(request, pk):
    item = get_object_or_404(Article, pk=pk)
    if services.reactivate(item, actor=request.user):
        messages.success(request, "Article réactivé : il est de nouveau proposé aux prises.")
    return redirect("stock:article", pk=item.pk)


# Familles -----------------------------------------------------------------------------------


@office
@require_http_methods(["GET", "POST"])
def families(request):
    """Familles et leur nombre d'articles ; ajout d'une famille sur la même page."""
    if request.method == "POST":
        form = forms.FamilyForm(request.POST)
        if form.is_valid():
            try:
                family = services.create_family(actor=request.user, name=form.cleaned_data["name"])
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, f"Famille « {family.name} » ajoutée.")
                return redirect("stock:families")
    else:
        form = forms.FamilyForm()
    context = {"families": queries.families_with_counts(), "form": form}
    return render(request, "stock/families.html", context)


@office
@require_http_methods(["GET", "POST"])
def family_rename(request, pk):
    family = locked(request, Family.objects.all(), pk=pk)
    page = {
        "title": f"Renommer la famille « {family.name} »",
        "back_url": reverse("stock:families"),
        "back_label": "Retour aux familles",
        "submit": "Renommer",
    }
    sent = request.POST if request.method == "POST" else None
    form = forms.FamilyRenameForm(sent, initial={"name": family.name})
    if form.is_valid():
        try:
            changed = services.rename_family(
                family, actor=request.user, name=form.cleaned_data["name"]
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if changed:
                messages.success(request, "Famille renommée.")
            else:
                messages.info(request, NO_CHANGE)
            return redirect("stock:families")
    return _form(request, form, **page)


@office
@require_POST
def family_remove(request, pk):
    family = get_object_or_404(Family, pk=pk)
    try:
        name = services.remove_family(family, actor=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, f"Famille « {name} » retirée.")
    return redirect("stock:families")


# Entrées, inventaires et mouvements (US4) ---------------------------------------------------


def _renewed(form_class, request, item: Article, error: ValidationError, **fresh):
    """Formulaire réaffiché après un refus, l'unité (et le dernier mouvement) remis à jour :
    la personne vérifie sa quantité puis renvoie (revue R3)."""
    data = request.POST.copy()
    data["unit"] = item.unit
    for key, value in fresh.items():
        data[key] = value
    form = form_class(data, unit=item.unit)
    form.is_valid()
    form.add_error(None, error)
    return form


def _movement_page(item: Article, title: str, submit: str, mode: str) -> dict:
    """``mode`` : « add » (le stock monte de la quantité) ou « set » (il devient la quantité),
    pour le stock montré avant d'enregistrer (F8)."""
    return {
        "title": f"{title} : {item.name}",
        "back_url": reverse("stock:article", args=[item.pk]),
        "submit": submit,
        "article": item,
        "show_stock": True,
        "stock_mode": mode,
    }


@office
@require_http_methods(["GET", "POST"])
def entry(request, pk):
    item = get_object_or_404(Article.objects.select_related("family"), pk=pk)
    page = _movement_page(item, "Ajouter du stock", "Ajouter au stock", "add")
    if request.method != "POST":
        return _form(request, forms.EntryForm(initial={"unit": item.unit}, unit=item.unit), **page)
    form = forms.EntryForm(request.POST, unit=item.unit)
    if form.is_valid():
        data = form.cleaned_data
        try:
            with recorded_once(request, form):
                services.entry(
                    item,
                    actor=request.user,
                    quantity=data["quantity"],
                    unit=data["unit"],
                    note=data["note"],
                )
        except AlreadyRecordedError:
            messages.info(request, ALREADY)
            return redirect("stock:article", pk=item.pk)
        except ValidationError as error:
            item.refresh_from_db()
            form = _renewed(forms.EntryForm, request, item, error)
        else:
            messages.success(request, "Stock ajouté.")
            return redirect("stock:article", pk=item.pk)
    return _form(request, form, **page)


@office
@require_http_methods(["GET", "POST"])
def count(request, pk):
    item = get_object_or_404(Article.objects.select_related("family"), pk=pk)
    page = _movement_page(item, "Corriger le stock", "Corriger le stock", "set")
    if request.method != "POST":
        initial = {"unit": item.unit, "last_movement": services.last_movement(item)}
        return _form(request, forms.CountForm(initial=initial, unit=item.unit), **page)
    form = forms.CountForm(request.POST, unit=item.unit)
    if form.is_valid():
        data = form.cleaned_data
        try:
            services.count(
                item,
                actor=request.user,
                counted=data["quantity"],
                unit=data["unit"],
                seen=data["last_movement"],
                note=data["note"],
            )
        except ValidationError as error:
            item.refresh_from_db()
            seen = services.last_movement(item)
            form = _renewed(forms.CountForm, request, item, error, last_movement=seen)
        else:
            messages.success(request, "Stock corrigé.")
            return redirect("stock:article", pk=item.pk)
    return _form(request, form, **page)


@office
@require_GET
@back.remembered("Retour aux mouvements")
def movements(request):
    """Tous les mouvements (FR-020) : filtres par type et par chantier, 50 par page."""
    types = {key: (kind, label) for key, kind, label in queries.MOVEMENT_TYPES}
    key = request.GET.get("type", "")
    if key not in types:
        key = ""
    number = (request.GET.get("chantier") or "").strip()[:20]
    worksite = Worksite.objects.filter(number=number).first() if number else None
    chosen = worksite.number if worksite is not None else None
    kind = types[key][0] if key else ""
    # G14 : recherche d'un article (nom, famille ou emplacement), gardée par les filtres.
    text = (request.GET.get("q") or "").strip()[:100]
    page = queries.movements(kind, worksite, _number(request.GET.get("page")), text)
    counts = page.counts
    searched = text or None
    filters = [
        (
            "Tous",
            sum(counts.values()),
            key == "",
            _url("stock:movements", chantier=chosen, q=searched),
        )
    ]
    filters += [
        (
            label,
            counts.get(value, 0),
            name == key,
            _url("stock:movements", type=name, chantier=chosen, q=searched),
        )
        for name, (value, label) in types.items()
    ]
    context = {
        "page": page,
        "filters": filters,
        # Au téléphone, les mêmes filtres dans une liste (R51-9).
        "type_choices": [("", "Tous", sum(counts.values()))]
        + [(name, label, counts.get(value, 0)) for name, (value, label) in types.items()],
        "type_key": key,
        "worksite": worksite,
        "search": text,
        "keep": [(name, value) for name, value in (("type", key), ("chantier", chosen)) if value],
        "clear_url": _url("stock:movements", type=key or None, chantier=chosen),
        "all_types_url": filters[0][3],  # liste vide d'un type : tous les mouvements (B-F13)
        "all_url": _url("stock:movements", type=key or None, q=searched),
        **_page_query(type=key or None, chantier=chosen, q=searched),
    }
    return render(request, "stock/movements.html", context)


# Réglage de la Direction (US3) ----------------------------------------------------------------


@direction
@require_http_methods(["GET", "POST"])
def stock_settings(request):
    """Paramètres › Dépôt (FR-023, D-293) : « Prévenir la Direction à chaque prise »."""
    current = locked_row(request, StockSettings)
    data = request.POST if request.method == "POST" else None
    form = forms.SettingsForm(data, initial={"notify_each_take": current.notify_each_take})
    if form.is_bound and form.is_valid():
        if services.update_settings(
            actor=request.user, notify_each_take=form.cleaned_data["notify_each_take"]
        ):
            messages.success(request, "Réglage enregistré.")
        else:
            messages.info(request, NO_CHANGE)
        return redirect("stock:settings")
    return render(request, "stock/settings.html", {"form": form, "setting": current})
