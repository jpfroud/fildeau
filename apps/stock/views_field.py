"""Écrans du dépôt au téléphone (spec 017, US1 et US5) : « J'ai pris au dépôt » et « Mes prises du
jour ». Politique « field » : technicien et personne du bureau qui va sur le terrain (FR-008).

Aucun prix, aucun montant, aucune facturation sur ces pages (FR-027, SC-006). Une intervention ou
un chantier hors des listes de la personne ne se préchoisit pas (GET) et se refuse par un
message (POST), sans dire s'il existe : jamais une page 404 (contracts/routes.md).
"""

import re
from dataclasses import dataclass
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect, push_url

from apps.core.policies import access_policy
from apps.interventions import fieldwork
from apps.interventions.access import interventions_assigned_to
from apps.interventions.converters import NumberConverter
from apps.interventions.forms_field import TOO_LARGE
from apps.interventions.models import Intervention
from apps.worksites.access import worksites_visible_to
from apps.worksites.models import Worksite

from . import display, queries, services
from .forms import FOR_INTERVENTION, FOR_WORKSITE, NOTHING, NOTHING_LABEL, TakeForm
from .models import Article, Family

field = access_policy("field")

RESULTS_TARGET = "take-results"
# Refus du service rangés près de leur champ (FR-032) ; les autres vont en tête du formulaire.
FIELD_OF = {
    services.ARCHIVED: "article",
    services.UNIT_CHANGED: "quantity",
    TOO_LARGE: "quantity",
    **dict.fromkeys(display.WHOLE_REFUSALS, "quantity"),
    services.GONE_INTERVENTION: "pour",
    services.GONE_WORKSITE: "pour",
    services.CLOSED_WORKSITE: "pour",
}


def _number(value) -> int | None:
    try:
        return int(value)
    except TypeError, ValueError:
        return None


@dataclass(frozen=True)
class Choice:
    """Un travail proposé dans « Pour » (FR-010) ; ``facts`` le distingue des autres."""

    title: str
    facts: tuple[str, ...]
    today: bool
    job: Intervention | None = None
    site: Worksite | None = None


def _choices(actor) -> dict[str, Choice]:
    """Les travaux de la personne, par valeur du champ, ceux du jour d'abord (D-688) : les
    interventions, puis les chantiers ; et de même pour les autres."""
    today = timezone.localdate()
    found = {
        f"{FOR_INTERVENTION}-{job.number}": Choice(
            title=job.title or job.number,
            facts=(
                job.location.building.street_line,
                job.number,
                *([job.appointment.label] if job.appointment else []),
                # Finie aujourd'hui (recette R60-1, D-809) : on le voit avant de la choisir.
                *([job.field_status_display] if job.is_field_done else []),
            ),
            today=job.is_field_done or job.appointment.covers(today),
            job=job,
        )
        for job in queries.open_interventions(actor)
    }
    found |= {
        f"{FOR_WORKSITE}-{site.number}": Choice(
            title=site.name,
            facts=("Chantier", site.building.street_line),
            today=site.is_today,
            site=site,
        )
        for site in queries.open_worksites(actor)
    }
    return dict(sorted(found.items(), key=lambda item: not item[1].today))


def _groups(choices: dict[str, Choice]) -> list[tuple[str, list[tuple[str, Choice]]]]:
    """La liste en deux groupes nommés, « Aujourd'hui » et « Autres travaux » ; sans travail du
    jour, ou sans autre travail, un seul groupe sans nom."""
    now = [item for item in choices.items() if item[1].today]
    others = [item for item in choices.items() if not item[1].today]
    if now and others:
        return [("Aujourd'hui", now), ("Autres travaux", others)]
    return [("", now or others)]


def _preselected(request, choices) -> str:
    """« Pour » préchoisi par l'adresse, seulement s'il est dans les listes de la personne ;
    sinon rien n'est préchoisi, sans erreur ni information (contracts/routes.md)."""
    for kind in (FOR_INTERVENTION, FOR_WORKSITE):
        value = f"{kind}-{request.GET.get(kind, '')}"
        if value in choices:
            return value
    return ""


def _keep(pour: str) -> dict:
    """Paramètres d'adresse qui gardent le « Pour » préchoisi d'une page à l'autre."""
    kind, _, number = pour.partition("-")
    if kind == FOR_INTERVENTION:
        return {"intervention": number}
    if kind == FOR_WORKSITE:
        return {"chantier": number}
    return {}


def _query(**params) -> str:
    return urlencode({key: value for key, value in params.items() if value not in ("", None)})


def _url(**params) -> str:
    query = _query(**params)
    return reverse("stock:take") + (f"?{query}" if query else "")


def _back(pour: str) -> tuple[str, str]:
    """Bouton retour : la fiche d'où l'on vient (intervention ou chantier), sinon l'accueil."""
    kind, _, number = pour.partition("-")
    if kind == FOR_INTERVENTION:
        return reverse("field:detail", args=[number]), f"Retour à l'intervention {number}"
    if kind == FOR_WORKSITE:
        return reverse("worksites:detail", args=[number]), "Retour au chantier"
    return reverse("home"), "Retour à l'accueil"


def _place(request) -> dict:
    """Où l'on en est dans les listes : recherche, famille, page. Un article touché l'emporte dans
    son adresse : « Changer d'article » y revient."""
    return {
        "q": request.GET.get("q", "").strip()[:100],
        "famille": _number(request.GET.get("famille")),
        "page": _number(request.GET.get("page")),
    }


def _results(request, keep: dict) -> dict:
    """La liste sous le champ de recherche (R56-4, D-695) : les articles trouvés dans tout le dépôt,
    sinon ceux de la famille ouverte, tous, par pages, sinon les familles."""
    place = _place(request)
    found = queries.field_articles(place["q"])
    family, page = None, None
    if place["famille"]:
        family = Family.objects.filter(pk=place["famille"]).first()
    if family is not None and not found.asked:
        page = queries.family_articles(family, place["page"] or 1)
    articles = page.rows if page else found.articles
    listed = found.asked or page is not None
    return {
        "q": place["q"],
        # R-91 : « Chercher » envoyé sans critère ; la page dit quoi faire.
        "tried": "q" in request.GET and not listed,
        "family": family,
        "searched": found.asked,
        "depot_empty": found.asked
        and not found.articles
        and not Article.objects.filter(archived_at__isnull=True).exists(),
        "page": page,
        "query": _query(famille=place["famille"], **keep),  # pour les liens des pages
        "results": [(item, _url(article=item.pk, **place, **keep)) for item in articles],
        "more": found.more,
        "families": []
        if listed
        else [(item, _url(famille=item.pk, **keep)) for item in queries.field_families()],
        "keep": keep,
        # Venu d'une intervention : ce qui n'est pas au dépôt s'y note à la main (R60-3).
        "job_material": reverse("field:material", args=[keep["intervention"]])
        if found.asked and keep.get("intervention")
        else "",
    }


def _target(actor, pour: tuple[str, str]):
    """Intervention ou chantier choisi, relu parmi ceux que la personne peut ouvrir : la V1 juge
    ensuite une intervention fermée (son message), le service un chantier fermé."""
    kind, number = pour
    if kind == FOR_INTERVENTION:
        found = interventions_assigned_to(actor).filter(number=number).first()
        if found is None:
            raise ValidationError(services.GONE_INTERVENTION)
        return found, None
    if kind == FOR_WORKSITE:
        found = worksites_visible_to(actor).filter(number=number).first()
        if found is None:
            raise ValidationError(services.GONE_WORKSITE)
        return None, found
    return None, None


def _refused(form, error: ValidationError) -> None:
    message = error.messages[0]
    name = "pour" if isinstance(error, fieldwork.FieldLockedError) else FIELD_OF.get(message)
    form.add_error(name, message)


def taken_text(movement) -> str:
    """« C'est noté : 2 pce Joint 40 mm, pour l'intervention 2026-0012. »"""
    what = f"{display.amount_text(-movement.quantity, movement.unit)} {movement.article.name}"
    if movement.intervention_id:
        return f"C'est noté : {what}, pour l'intervention {movement.intervention.number}."
    if movement.worksite_id:
        return f"C'est noté : {what}, pour le chantier {movement.worksite.name}."
    return f"C'est noté : {what}."


@field
@require_http_methods(["GET", "POST"])
def take(request):
    """« J'ai pris au dépôt » : chercher, toucher l'article, saisir la quantité, dire pour quoi
    (FR-008 à FR-013, SC-002)."""
    actor = request.user
    if request.method == "GET" and request.htmx and request.htmx.target == RESULTS_TARGET:
        keep = {kind: request.GET.get(kind, "") for kind in (FOR_INTERVENTION, FOR_WORKSITE)}
        if not re.fullmatch(NumberConverter.regex, keep[FOR_INTERVENTION]):
            keep[FOR_INTERVENTION] = ""  # adresse altérée : elle ne mène à aucune intervention
        return render(request, "stock/_results.html", _results(request, keep))
    choices = _choices(actor)
    article = None
    if request.method == "POST":
        form = TakeForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            article = Article.objects.select_related("family").filter(pk=data["article"]).first()
            if article is None:
                form.add_error("article", "Choisissez un article.")
            else:
                try:
                    intervention, worksite = _target(actor, data["pour"])
                    result = services.take(
                        actor=actor,
                        article=article,
                        quantity=data["quantity"],
                        unit=data["unit"],
                        token=data["token"],
                        intervention=intervention,
                        worksite=worksite,
                    )
                except ValidationError as error:
                    _refused(form, error)
                else:
                    messages.success(request, taken_text(result.movement))
                    kind, number = data["pour"]
                    url = _url(**_keep(f"{kind}-{number}" if kind != NOTHING else ""))
                    if request.htmx:
                        return HttpResponseClientRedirect(url)
                    return redirect(url)
        elif (chosen := _number(request.POST.get("article"))) is not None:
            article = Article.objects.select_related("family").filter(pk=chosen).first()
        pour = request.POST.get("pour", "")
    else:
        pour = _preselected(request, choices)
        chosen = _number(request.GET.get("article"))
        if chosen is not None:
            article = (
                Article.objects.select_related("family")
                .filter(pk=chosen, archived_at__isnull=True)
                .first()
            )
        form = None
        if article is not None:
            form = TakeForm(initial={"article": article.pk, "unit": article.unit, "pour": pour})
    if article is not None:
        form.show(article.unit)
    # Retour et préchoix gardés seulement pour une cible des listes de la personne.
    target = choices.get(pour)
    known = pour if target else ""
    keep = _keep(known)
    back_url, back_label = _back(known)
    listed = _results(request, keep)
    family, family_title = listed["family"], ""
    if article is None and family is not None:
        # Une famille est une page à elle : son nom en titre, « ‹ » vers les familles (D-695) ;
        # depuis une recherche partie de là, « ‹ » revient à la famille.
        if listed["searched"]:
            back_url = _url(famille=family.pk, **keep)
            back_label = f"Retour à la famille {family.name}"
        else:
            family_title = family.name
            back_url, back_label = _url(**keep), "Retour aux familles"
    context = {
        "family_title": family_title,
        "target": target,
        "form": form,
        "article": article,
        "pour": pour,
        # Pour quoi l'on prend, sur une ligne (D-688) ; vide : la liste est ouverte.
        "pour_title": target.title if target else NOTHING_LABEL if pour == NOTHING else "",
        "groups": _groups(choices),
        "nothing": NOTHING,
        "nothing_label": NOTHING_LABEL,
        "takes": queries.todays_takes(actor),
        "back_url": back_url,
        "back_label": back_label,
        "change_url": _url(**_place(request), **keep),
        **listed,
    }
    response = render(request, "stock/take.html", context)
    if request.htmx and request.method == "POST":
        push_url(response, False)
    return response


@field
@require_POST
def take_cancel(request, pk):
    """« Annuler la prise » de « Mes prises du jour » (FR-016) : 404 seulement pour la prise d'une
    autre personne ; chaque refus (de la V1 ou du dépôt) devient un message, rien ne change. La
    page reste sur le travail d'où l'on vient, pour prendre le bon article (D-688)."""
    try:
        cancel = services.cancel_take(pk, actor=request.user)
    except ValidationError as error:
        message = error.messages[0]
        if message == services.ALREADY_CANCELLED:
            messages.info(request, message)
        else:
            messages.error(request, message)
    else:
        what = f"{display.amount_text(cancel.quantity, cancel.unit)} {cancel.article.name}"
        messages.success(request, f"Prise annulée : {what}, de retour au dépôt.")
    url = _url(**{kind: request.POST.get(kind, "") for kind in (FOR_INTERVENTION, FOR_WORKSITE)})
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)
