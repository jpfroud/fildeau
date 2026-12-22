"""Écrans du dépôt au téléphone (spec 017, US1 et US5) : « J'ai pris au dépôt » et « Mes prises du
jour ». Politique « field » : technicien et personne du bureau qui va sur le terrain (FR-008).

Aucun prix, aucun montant, aucune facturation sur ces pages (FR-027, SC-006). Une intervention ou
un chantier hors des listes de la personne ne se préchoisit pas (GET) et se refuse par un
message (POST), sans dire s'il existe : jamais une page 404 (contracts/routes.md).
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect, push_url

from apps.core.policies import access_policy
from apps.interventions import fieldwork
from apps.interventions.access import interventions_assigned_to
from apps.interventions.forms_field import TOO_LARGE
from apps.worksites.access import worksites_visible_to

from . import display, queries, services
from .forms import FOR_INTERVENTION, FOR_WORKSITE, NOTHING, TakeForm
from .models import Article

field = access_policy("field")

RESULTS_TARGET = "take-results"
# Refus du service rangés près de leur champ (FR-032) ; les autres vont en tête du formulaire.
FIELD_OF = {
    services.ARCHIVED: "article",
    services.UNIT_CHANGED: "quantity",
    TOO_LARGE: "quantity",
    services.GONE_INTERVENTION: "pour",
    services.GONE_WORKSITE: "pour",
    services.CLOSED_WORKSITE: "pour",
}


def _number(value) -> int | None:
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _preselected(request, interventions, worksites) -> str:
    """« Pour » préchoisi par l'adresse, seulement s'il est dans les listes de la personne ;
    sinon rien n'est préchoisi, sans erreur ni information (contracts/routes.md)."""
    number = request.GET.get("intervention", "")
    if number and any(job.number == number for job in interventions):
        return f"{FOR_INTERVENTION}-{number}"
    number = request.GET.get("chantier", "")
    if number and any(site.number == number for site in worksites):
        return f"{FOR_WORKSITE}-{number}"
    return ""


def _keep(pour: str) -> dict:
    """Paramètres d'adresse qui gardent le « Pour » préchoisi d'une page à l'autre."""
    kind, _, number = pour.partition("-")
    if kind == FOR_INTERVENTION:
        return {"intervention": number}
    if kind == FOR_WORKSITE:
        return {"chantier": number}
    return {}


def _url(**params) -> str:
    query = urlencode({key: value for key, value in params.items() if value not in ("", None)})
    return reverse("stock:take") + (f"?{query}" if query else "")


def _back(pour: str) -> tuple[str, str]:
    """Bouton retour : la fiche d'où l'on vient (intervention ou chantier), sinon l'accueil."""
    kind, _, number = pour.partition("-")
    if kind == FOR_INTERVENTION:
        return reverse("field:detail", args=[number]), f"Retour à l'intervention {number}"
    if kind == FOR_WORKSITE:
        return reverse("worksites:detail", args=[number]), "Retour au chantier"
    return reverse("home"), "Retour à l'accueil"


def _results(request, keep: dict) -> dict:
    q = request.GET.get("q", "").strip()[:100]
    family = _number(request.GET.get("famille"))
    found = queries.field_articles(q, family)
    return {
        "q": q,
        # R-91 : « Chercher » envoyé sans critère ; la page dit quoi faire.
        "tried": "q" in request.GET and not found.asked,
        "family": family,
        "results": [
            (article, _url(article=article.pk, q=q, famille=family, **keep))
            for article in found.articles
        ],
        "more": found.more,
        "asked": found.asked,
        "families": []
        if found.asked
        else [(item, _url(famille=item.pk, **keep)) for item in queries.field_families()],
        "keep": keep,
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
    what = f"{display.quantity_text(-movement.quantity)} {movement.unit} {movement.article.name}"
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
        keep = {key: request.GET.get(key, "") for key in ("intervention", "chantier")}
        return render(request, "stock/_results.html", _results(request, keep))
    interventions = list(queries.open_interventions(actor))
    worksites = queries.open_worksites(actor)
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
        pour = _preselected(request, interventions, worksites)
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
    # Retour et préchoix gardés seulement pour une cible des listes de la personne.
    offered = {f"{FOR_INTERVENTION}-{job.number}" for job in interventions}
    offered |= {f"{FOR_WORKSITE}-{site.number}" for site in worksites}
    known = pour if pour in offered else ""
    keep = _keep(known)
    back_url, back_label = _back(known)
    # Pour quoi l'on prend, sous le titre (T-A2) : la même cible, prise dans ces listes.
    target_job = next((j for j in interventions if known == f"{FOR_INTERVENTION}-{j.number}"), None)
    target_site = next((s for s in worksites if known == f"{FOR_WORKSITE}-{s.number}"), None)
    context = {
        "target_job": target_job,
        "target_site": target_site,
        "form": form,
        "article": article,
        "pour": pour,
        "interventions": interventions,
        "worksites": worksites,
        "nothing": NOTHING,
        "takes": queries.todays_takes(actor),
        "back_url": back_url,
        "back_label": back_label,
        "change_url": _url(q=request.GET.get("q", ""), **keep),
        **_results(request, keep),
    }
    response = render(request, "stock/take.html", context)
    if request.htmx and request.method == "POST":
        push_url(response, False)
    return response


@field
@require_POST
def take_cancel(request, pk):
    """« Annuler » de « Mes prises du jour » (FR-016) : 404 seulement pour la prise d'une autre
    personne ; chaque refus (de la V1 ou du dépôt) devient un message, rien ne change."""
    try:
        cancel = services.cancel_take(pk, actor=request.user)
    except ValidationError as error:
        message = error.messages[0]
        if message == services.ALREADY_CANCELLED:
            messages.info(request, message)
        else:
            messages.error(request, message)
    else:
        what = f"{display.quantity_text(cancel.quantity)} {cancel.unit} {cancel.article.name}"
        messages.success(request, f"Prise annulée : {what} revient au dépôt.")
    url = reverse("stock:take")
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)
