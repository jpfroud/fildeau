"""Vues de bexio (lot F13, contracts/routes.md).

Droits communs (research.md R2, R5) : chaque vue déclare sa politique (Direction pour
l'onglet de Paramètres, bureau pour le reste) ; technicien et sous-traitant reçoivent 403
partout, activé ou non ; sans activation, la vue répond 404 après le contrôle du rôle. Les vues
tournent hors de la transaction de la requête : un appel à bexio ne garde aucun verrou.
"""

import secrets
import time
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.core.middleware import content_security_policy
from apps.core.policies import access_policy
from apps.directory.models import Requester
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import duration_label
from apps.worksites.models import Worksite

from . import client, contacts, drafts, sync
from . import connection as bexio_connection
from . import quotes as bexio_quotes
from .client import BexioError
from .forms import ContactCreateForm
from .models import ContactLink, Problem

OAUTH_SESSION = "bexio_oauth"
OAUTH_SECONDS = 600
SCOPE_TEXTS = {
    "openid": "Vous identifier dans bexio",
    "offline_access": "Rester relié hors de votre présence, pour la relecture de nuit",
    "company_profile": "Lire le nom de l'entreprise",
    "contact_edit": "Lire les contacts et en créer sur demande du bureau",
    "kb_invoice_edit": "Créer des brouillons de factures et lire leur état",
    "kb_offer_show": "Lire les devis",
    "article_show": "Lire les articles",
}
ARTICLES_MAX = 20
ALREADY_CONNECTED = "Le compte bexio est déjà relié : déconnectez-le d'abord. Rien n'a été changé."


def bexio_view(policy: str):
    """Politique déclarée, puis 404 sans activation, hors de la transaction de la requête."""

    def decorator(view):
        @wraps(view)
        def enabled_only(request, *args, **kwargs):
            if not settings.BEXIO_ENABLED:
                raise Http404
            return view(request, *args, **kwargs)

        return access_policy(policy)(transaction.non_atomic_requests(enabled_only))

    return decorator


def _chosen(request, name: str) -> int | None:
    """Identifiant bexio choisi dans une liste : entier positif lisible, sinon ``None`` (un
    chiffre exotique ou une suite de 5000 chiffres ne mène jamais à une erreur 500)."""
    return client.read_id({"id": request.POST.get(name, "")})


def _settings_page(request, *, articles=None, query="", refusal=""):
    connection = bexio_connection.current(request)
    context = {
        "connection": connection,
        "scopes": [SCOPE_TEXTS[name] for name in bexio_connection.SCOPES],
        "problem": Problem(connection.last_problem).label
        if connection and connection.last_problem
        else "",
        "old": sync.last_sync_is_old(connection),
        "articles": articles,
        "query": query,
        "refusal": refusal,
    }
    response = render(request, "bexio/settings.html", context)
    response.headers["Content-Security-Policy"] = content_security_policy(
        form_targets=(client.browser_auth_origin(),)
    )
    return response


@bexio_view("direction")
@require_GET
def settings_tab(request):
    """Onglet « bexio » de Paramètres (US1) : état de la connexion et article de main-d'œuvre."""
    return _settings_page(request)


@bexio_view("direction")
@require_POST
def connect(request):
    """« Relier bexio » : state et PKCE gardés dans la session, puis la page de bexio (R3)."""
    if bexio_connection.usable(bexio_connection.current(request)):
        messages.info(request, ALREADY_CONNECTED)
        return redirect("bexio:settings")
    state = secrets.token_urlsafe(32)
    verifier, challenge = bexio_connection.pkce_pair()
    redirect_uri = request.build_absolute_uri(reverse("bexio:callback"))
    request.session[OAUTH_SESSION] = {
        "state": state,
        "verifier": verifier,
        "user": request.user.pk,
        "until": int(time.time()) + OAUTH_SECONDS,
        "redirect_uri": redirect_uri,
    }
    return redirect(
        bexio_connection.authorize_url(state=state, challenge=challenge, redirect_uri=redirect_uri)
    )


@bexio_view("direction")
@require_GET
def callback(request):
    """Retour de bexio : même compte, même state, dans le délai, une seule fois (R3, TM-091)."""
    pending = request.session.pop(OAUTH_SESSION, None)
    state = request.GET.get("state", "")
    if (
        not isinstance(pending, dict)
        or pending.get("user") != request.user.pk
        or int(pending.get("until", 0)) < time.time()
        # Comparaison en octets : un « state » non ASCII est refusé sans erreur (revue de
        # sécurité du lot F13, C4).
        or not secrets.compare_digest(str(pending.get("state", "")).encode(), state.encode())
    ):
        messages.error(
            request,
            "Ce retour de bexio n'est pas valable (expiré, déjà utilisé ou lancé par un autre "
            "compte). Rien n'a été relié ; recommencez avec « Relier bexio ».",
        )
        return redirect("bexio:settings")
    if request.GET.get("error") or not request.GET.get("code"):
        messages.error(request, "L'autorisation a été refusée dans bexio. Rien n'a été relié.")
        return redirect("bexio:settings")
    if bexio_connection.usable(bexio_connection.load()):
        # Relié entre-temps par un autre retour : ce code n'est pas échangé, aucun jeton n'est
        # demandé à bexio pour rien (revue de sécurité du lot F13, C7).
        messages.error(request, ALREADY_CONNECTED)
        return redirect("bexio:settings")
    try:
        connection = bexio_connection.connect(
            request.user,
            code=request.GET["code"],
            verifier=pending["verifier"],
            redirect_uri=pending["redirect_uri"],
        )
    except bexio_connection.AlreadyConnected:
        messages.error(request, ALREADY_CONNECTED)
    except bexio_connection.MissingScopes:
        messages.error(
            request,
            "bexio n'a pas accordé tous les droits demandés. Rien n'a été relié ; recommencez "
            "et acceptez la liste entière.",
        )
    except BexioError as error:
        messages.error(request, f"Rien n'a été relié. {error.message}")
    else:
        messages.success(request, f"Compte bexio relié : {connection.company_name}.")
    return redirect("bexio:settings")


@bexio_view("direction")
@require_POST
def disconnect(request):
    """« Déconnecter » : jetons effacés, même si bexio ne répond pas (FR-005)."""
    bexio_connection.disconnect(request.user)
    messages.success(
        request, "bexio est déconnecté : Fildeau n'a plus aucun accès au compte de l'entreprise."
    )
    return redirect("bexio:settings")


def _find_articles(connection, query: str) -> list[dict]:
    """Articles dont le nom ou le code contient le texte, chacun une fois (vingt au plus)."""
    api, found = bexio_connection.Api(connection), {}
    for field in ("intern_name", "intern_code"):
        rows = api.post(
            f"/2.0/article/search?limit={ARTICLES_MAX}",
            [{"field": field, "value": query, "criteria": "like"}],
            expect=list,
        )
        for row in rows:
            identifier = client.read_id(row)
            if identifier is not None and identifier not in found:
                found[identifier] = {
                    "id": identifier,
                    "code": str(row.get("intern_code", "")),
                    "name": str(row.get("intern_name", "")),
                }
    return list(found.values())[:ARTICLES_MAX]


@bexio_view("direction")
@require_GET
def articles(request):
    """Articles de bexio dont le code ou le nom contient le texte cherché (FR-008), pendant la
    frappe ou par « Chercher » (constat R57-12). Un refus de bexio se lit à leur place, jamais
    « aucun article » ; un accès retiré pendant la frappe rouvre l'onglet, qui le dit."""
    query = request.GET.get("q", "").strip()[:100]
    connection = bexio_connection.current(request)
    found, refusal = None, ""
    if len(query) >= 2 and bexio_connection.usable(connection):
        try:
            found = _find_articles(connection, query)
        except BexioError as error:
            refusal = error.message
            connection = bexio_connection.reread(request)
    if request.htmx and not bexio_connection.usable(connection):
        return HttpResponseClientRedirect(reverse("bexio:settings"))
    return _settings_page(request, articles=found, query=query, refusal=refusal)


@bexio_view("direction")
@require_POST
def article(request):
    """Article de main-d'œuvre : relu dans bexio avant d'être gardé (FR-008)."""
    connection = bexio_connection.current(request)
    chosen = _chosen(request, "article")
    if chosen is None or not bexio_connection.usable(connection):
        messages.error(request, "Choisissez un article dans la liste.")
        return redirect("bexio:settings")
    try:
        found = bexio_connection.Api(connection).get(f"/2.0/article/{chosen}", expect=dict)
        client.bexio_id(found)
    except BexioError as error:
        messages.error(request, error.message)
        return redirect("bexio:settings")
    bexio_connection.set_article(request.user, connection, found)
    messages.success(
        request,
        f"Article de main-d'œuvre enregistré : {found.get('intern_code', '')} "
        f"{found.get('intern_name', '')}.",
    )
    return redirect("bexio:settings")


# --- Contacts (US3, FR-010 à FR-014) ----------------------------------------------------------


def _after(request, requester) -> tuple[str, str]:
    """``(pour, adresse)`` : la préparation de facture d'où l'on vient (« ?pour=2026-0315 »), où
    l'on revient une fois le contact relié (R21-2) ; sinon la fiche du demandeur."""
    asked = request.GET.get("pour", "")
    for name in ("bexio:intervention_draft", "bexio:worksite_draft"):
        try:
            return asked, reverse(name, args=[asked])
        except NoReverseMatch:
            continue
    return "", reverse("directory:requester", args=[requester.pk])


def _usable_or_back(request, requester):
    connection = bexio_connection.current(request)
    if bexio_connection.usable(connection):
        return connection, None
    messages.error(request, client.MESSAGES[Problem.RENEW])
    _asked, back = _after(request, requester)
    # Pendant la frappe (constat R21-6), la page entière revient à la fiche, qui dit pourquoi.
    return None, HttpResponseClientRedirect(back) if request.htmx else redirect(back)


def _contact_search(request, pk):
    """Contacts bexio de ce nom (20 au plus), homonymes signalés ; aucun lien sans choix."""
    requester = get_object_or_404(Requester, pk=pk)
    connection, back = _usable_or_back(request, requester)
    if back:
        return back
    query = request.GET.get("q", requester.name).strip()[:100]
    found, refusal = None, ""
    if len(query) >= 2:
        try:
            found = contacts.search(connection, query)
        except BexioError as error:
            refusal = error.message  # à la place des contacts, jamais « aucun contact »
    asked, after = _after(request, requester)
    context = {
        "requester": requester,
        "asked": asked,
        "after": after,
        "query": query,
        "refusal": refusal,
        "contacts": found,
        "homonyms": bool(found) and any(item.homonym for item in found),
    }
    return render(request, "bexio/contact_search.html", context)


def _contact_link(request, pk):
    """Lien après un choix explicite ; le contact est relu dans bexio par son identifiant."""
    requester = get_object_or_404(Requester, pk=pk)
    connection, back = _usable_or_back(request, requester)
    if back:
        return back
    chosen = _chosen(request, "contact")
    if chosen is None:
        messages.error(request, "Choisissez un contact dans la liste.")
        asked, _back = _after(request, requester)
        kept = {"q": request.GET.get("q", ""), "pour": asked}
        query = urlencode({name: value for name, value in kept.items() if value})
        page = reverse("bexio:contact_search", args=[requester.pk])
        return redirect(f"{page}?{query}" if query else page)
    try:
        contact = contacts.read(connection, chosen)
    except BexioError as error:
        if error.kind == Problem.NOT_FOUND:
            messages.error(request, "Ce contact n'existe plus dans bexio : rien n'a été relié.")
        else:
            messages.error(request, error.message)
        return redirect(_after(request, requester)[1])
    contacts.link(requester, contact, connection=connection, actor=request.user)
    messages.success(request, f"Relié au contact bexio n° {contact.nr} ({contact.name}).")
    return redirect(_after(request, requester)[1])


@bexio_view("office")
@require_http_methods(["GET", "POST"])
def contact_choose(request, pk):
    """Même adresse (contracts/routes.md) : GET cherche, POST relie le contact choisi."""
    if request.method == "POST":
        return _contact_link(request, pk)
    return _contact_search(request, pk)


@bexio_view("office")
@require_POST
def contact_unlink(request, pk):
    requester = get_object_or_404(Requester, pk=pk)
    if contacts.unlink(requester, actor=request.user):
        messages.success(
            request, "Le lien au contact bexio est défait ; rien n'a changé dans bexio."
        )
    return redirect("directory:requester", pk=requester.pk)


CONTACT_UNSURE = "Le contact a peut-être été créé : cherchez-le dans bexio avant de recommencer."


@bexio_view("office")
@require_http_methods(["GET", "POST"])
def contact_create(request, pk):
    """Création à partir de la fiche, relue par le bureau ; les homonymes d'abord (FR-012)."""
    requester = get_object_or_404(Requester, pk=pk)
    connection, back = _usable_or_back(request, requester)
    if back:
        return back
    asked, after = _after(request, requester)
    context = {"requester": requester, "asked": asked, "after": after}
    if request.method != "POST":
        form = ContactCreateForm(initial=contacts.prefill(requester))
        form.offer_confirm(None)
        return render(request, "bexio/contact_create.html", context | {"form": form})
    form = ContactCreateForm(request.POST)
    homonyms = []
    if form.is_valid():
        data = form.cleaned_data
        try:
            if not data["confirm"]:
                homonyms = contacts.search(connection, data["name"])
            if not homonyms:
                link = contacts.create(requester, data, connection=connection, actor=request.user)
                messages.success(
                    request, f"Contact créé dans bexio (n° {link.contact_nr}) et relié."
                )
                return redirect(after)
        except BexioError as error:
            unsure = f"{error.cause} {CONTACT_UNSURE}"
            form.add_error(None, unsure if error.unsure else f"Rien n'a été créé. {error.message}")
    form.offer_confirm(homonyms)
    context |= {"form": form, "homonyms": homonyms}
    return render(request, "bexio/contact_create.html", context)


# --- Brouillons (US2, FR-020 à FR-027 ; R7, R8) -----------------------------------------------


def _draft_page(request, plan, connection):
    existing = drafts.open_draft(plan.obj, plan.kind)
    link = None
    if connection is not None:
        link = ContactLink.objects.filter(
            requester=plan.recipient, company_id=connection.company_id
        ).first()
    context = {
        "plan": plan,
        "item": plan.obj,
        "kind": plan.kind,
        "hours": duration_label(plan.minutes) if plan.minutes else "",
        "existing": existing,
        "changed": drafts.changes(existing, plan.sent) if existing else [],
        "link": link,
        "usable": bexio_connection.usable(connection),
        "article": connection.labour_article_name if connection else "",
        "open": drafts.open_to_invoice(plan),
    }
    return render(request, "bexio/draft.html", context)


@bexio_view("office")
@require_http_methods(["GET", "POST"])
def intervention_draft(request, number):
    """Ce qui partira dans bexio, puis la préparation sans doublon (R7)."""
    item = get_object_or_404(
        interventions_visible_to(request.user).select_related(
            "requester", "invoice_recipient", "location__building"
        ),
        number=number,
    )
    plan = drafts.intervention_plan(item)
    connection = bexio_connection.current(request)
    if request.method != "POST":
        return _draft_page(request, plan, connection)
    return _prepare(request, plan, connection, f"#i-{item.number}", "bexio:intervention_draft")


@bexio_view("office")
@require_POST
def intervention_seen(request, number):
    """« C'est vu » : l'écart entre le brouillon et la facture est réglé ou voulu (R21-3)."""
    item = get_object_or_404(interventions_visible_to(request.user), number=number)
    _seen(request, item, "i")
    if "liste" in request.POST:
        return redirect("billing:to_invoice")
    return redirect("interventions:detail", number=item.number)


@bexio_view("office")
@require_POST
def worksite_seen(request, number):
    """« C'est vu » pour la facture d'un chantier, depuis « À vérifier dans bexio » (D-888)."""
    _seen(request, get_object_or_404(Worksite, number=number), "c")
    return redirect("billing:to_invoice")


def _seen(request, obj, kind: str) -> None:
    if drafts.mark_seen(obj, kind, actor=request.user):
        messages.success(request, "C'est noté : plus rien à vérifier pour cette facture.")


@bexio_view("office")
@require_http_methods(["GET", "POST"])
def worksite_draft(request, number):
    """Brouillon d'un chantier terminé (US5, R8) : même geste que pour une intervention."""
    site = get_object_or_404(
        Worksite.objects.select_related("requester", "building"), number=number
    )
    plan = drafts.worksite_plan(site)
    connection = bexio_connection.current(request)
    if request.method != "POST":
        return _draft_page(request, plan, connection)
    return _prepare(request, plan, connection, f"#c-{site.number}", "bexio:worksite_draft")


DRAFT_UNSURE = (
    "Le brouillon a peut-être été créé : recommencez dans quelques minutes, Fildeau le cherche "
    "d'abord et ne le crée pas deux fois."
)
EMPTY = {
    "i": "sans heure ni matériel saisis",
    "c": "aucun travail supplémentaire à facturer ni acompte",
}


def _prepare(request, plan, connection, anchor: str, page: str):
    """Préparation sans doublon (R7), puis retour à la ligne d'« À facturer »."""
    back = redirect(f"{reverse('billing:to_invoice')}{anchor}")
    if not bexio_connection.usable(connection):
        messages.error(request, client.MESSAGES[Problem.RENEW])
        return back
    try:
        draft = drafts.prepare(plan, connection=connection, actor=request.user)
    except drafts.DraftRefused as refused:
        messages.error(request, refused.message)
        if refused.contact_missing is not None:
            return redirect(page, number=plan.obj.number)
        return back
    except BexioError as error:
        said = (
            f"{error.cause} {DRAFT_UNSURE}"
            if error.unsure
            else f"Rien n'a été créé dans bexio. {error.message}"
        )
        messages.error(request, said)
        return back
    text = f"Brouillon n° {draft.document_nr} préparé dans bexio pour {plan.title}."
    if plan.empty:
        text += f" Il ne contient que la ligne de rappel : {EMPTY[plan.kind]}."
    messages.success(request, text)
    return back


# --- Devis acceptés sur « Nouveau chantier » (US6, R10) ----------------------------------------


@bexio_view("office")
@require_GET
def quotes(request):
    """Fragment chargé après « Nouveau chantier » : la page n'attend jamais bexio (US6)."""
    connection = bexio_connection.current(request)
    if not bexio_connection.usable(connection):
        return HttpResponse("")
    try:
        found = bexio_quotes.accepted(connection)
    except BexioError as error:
        return render(request, "bexio/_quotes.html", {"error": error.message})
    return render(request, "bexio/_quotes.html", {"quotes": found})


# --- Relecture au bouton (US4, R9) --------------------------------------------------------------


def _count(number: int, one: str, many: str, none: str) -> str:
    if not number:
        return none
    return f"1 {one}" if number == 1 else f"{number} {many}"


@bexio_view("office")
@require_POST
def refresh(request):
    """« Relire bexio maintenant » : la passe de nuit, bornée à 15 s et 30 lectures."""
    result = sync.run(sync.BUTTON)
    if result.state == "off":
        messages.error(request, "Aucun compte bexio n'est relié : rien à relire.")
    elif result.state == "renew":
        messages.error(request, client.MESSAGES[Problem.RENEW])
    elif result.state in ("paused", "stopped"):
        messages.error(request, f"Relecture interrompue. {result.message}")
    else:
        parts = (
            _count(result.drafts, "brouillon relu", "brouillons relus", "aucun brouillon à relire"),
            _count(
                result.invoiced,
                "facture passée « Facturée »",
                "factures passées « Facturée »",
                "aucune facture passée « Facturée »",
            ),
            _count(
                result.problems, "point à vérifier", "points à vérifier", "aucun point à vérifier"
            ),
            *(
                [_count(result.unread, "facture illisible", "factures illisibles", "")]
                if result.unread
                else []
            ),
        )
        messages.success(request, f"Relecture de bexio faite : {', '.join(parts)}.")
    return redirect("billing:to_invoice")
