"""Pages des sous-traitants (lot F11, contracts/routes.md) : son accueil, puis les pages du
bureau (Direction et Bureau) sous « Chantiers » › « Sous-traitants » (D-304).

Les pages du bureau ne trouvent que des comptes sous-traitants : l'identifiant d'un employé
répond 404, comme un compte absent (FR-003, D-300).
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts import lockout, open_work
from apps.accounts.forms import ProvisionalPasswordForm
from apps.accounts.models import (
    USERNAME_TAKEN,
    Company,
    User,
    access_end_days,
    provisional_change,
)
from apps.core import sections
from apps.core.policies import access_policy
from apps.core.search import MAX_LENGTH, full_text, matching, words
from apps.core.seen import locked
from apps.interventions import planning
from apps.worksites import crew
from apps.worksites.access import worksites_visible_to

from . import labels, services
from .forms import SubcontractorCreateForm, SubcontractorUpdateForm

FILTERS = (("actifs", "Actifs"), ("termines", "Accès terminé"), ("tous", "Tous"))
DEFAULT_FILTER = "actifs"
PAGE_SIZE = 50
# Un identifiant tapé dans l'adresse n'est lu que fait de chiffres ASCII, comme
# directory/pickers.py (« ² » et « ٢ » sont des chiffres pour Python).
MAX_ID_DIGITS = 18


@access_policy("subcontractor")
@require_http_methods(["GET"])
def home(request):
    """Accueil du sous-traitant (s1-07, R9, FR-016) : ses chiffres, « Aujourd'hui » ou « À
    venir » avec ses étapes comme l'accueil d'un technicien de la même équipe, ses étapes en
    retard, puis « Accès rapide » (« Chantiers », « Groupes »). Aucune lecture
    des interventions ; la même page à tout écran."""
    user = request.user
    day = planning.today()
    lists = planning.site_lists(user, today=day)
    empty = not (lists.sites_today or lists.coming or lists.sites_late)
    context = {
        "today": day,
        "lists": lists,
        "view": "a-venir" if request.GET.get("vue") == "a-venir" else "aujourdhui",
        # Aucun chantier du tout (pas seulement rien dans les jours qui viennent).
        "no_site": empty and not worksites_visible_to(user).exists(),
        "quick_links": sections.quick_links(user),
    }
    return render(request, "subcontractors/home.html", context)


def _number(value) -> int | None:
    text = value or ""
    if text.isascii() and text.isdigit() and len(text) <= MAX_ID_DIGITS:
        return int(text)
    return None


def _people():
    return services.subcontractors().select_related("company", "two_factor")


def _subcontractor(pk) -> User:
    return get_object_or_404(_people(), pk=pk)


@access_policy("office")
@require_http_methods(["GET"])
def subcontractor_list(request):
    """Onglet « Sous-traitants » (FR-007) au style des listes de s1-16 : filtres, recherche
    par début de mot (nom, prénom, entreprise ; sans accents), pages de 50. Six lectures,
    quel que soit le nombre de rangées : nombre de comptes de chaque filtre, comptes avec
    entreprise et double authentification, nombre de pages, puis celles de ``labels.rows``."""
    today = timezone.localdate()
    chosen = request.GET.get("etat", DEFAULT_FILTER)
    if chosen not in dict(FILTERS):
        chosen = DEFAULT_FILTER
    query = (request.GET.get("q") or "").strip()[:MAX_LENGTH]
    people = (
        services.subcontractors()
        .select_related("company", "two_factor")
        .order_by("last_name", "first_name", "username")
    )
    if query:
        text = full_text("first_name", "last_name", "company__name")
        people = people.filter(matching(text, words(query)))
    # Décision 16 : chaque filtre dit son nombre, en une lecture.
    totals = people.aggregate(
        actifs=Count("pk", filter=Q(access_ends_on__gte=today)),
        termines=Count("pk", filter=Q(access_ends_on__lt=today)),
        tous=Count("pk"),
    )
    if chosen == "actifs":
        people = people.filter(access_ends_on__gte=today)
    elif chosen == "termines":
        people = people.filter(access_ends_on__lt=today)
    page = Paginator(people, PAGE_SIZE).get_page(_number(request.GET.get("page")))
    keep = {"etat": chosen} | ({"q": query} if query else {})
    return render(
        request,
        "subcontractors/list.html",
        {
            "rows": labels.rows(page.object_list, today),
            "page": page,
            "page_query": urlencode(keep),
            "filters": [(name, label, totals[name]) for name, label in FILTERS],
            "chosen": chosen,
            "query": query,
        },
    )


@access_policy("office")
@require_http_methods(["GET", "POST"])
def create(request):
    """Ajout (FR-003) ; ``?entreprise=<pk>`` préchoisit l'entreprise (bloc de sa fiche)."""
    initial = {}
    chosen = _number(request.GET.get("entreprise"))
    if chosen is not None and Company.objects.filter(pk=chosen).exists():
        initial["entreprise"] = chosen
    form = SubcontractorCreateForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            person = services.create_subcontractor(
                actor=request.user, company=form.company(), **form.values()
            )
        except IntegrityError:
            # Créé au même moment par un autre envoi, ou par un double appui (D-892).
            if not User.objects.filter(username=form.cleaned_data["identifiant"]).exists():
                raise
            form.add_error("identifiant", USERNAME_TAKEN)
            return render(request, "subcontractors/form.html", {"form": form, "person": None})
        messages.success(
            request,
            f"Sous-traitant « {person.username} » ajouté. Communiquez-lui le mot de passe "
            f"provisoire de vive voix : {provisional_change(person.provisional_since)} ; il "
            "activera ensuite la double authentification.",
        )
        return redirect("subcontractors:detail", pk=person.pk)
    return render(request, "subcontractors/form.html", {"form": form, "person": None})


@access_policy("office")
@require_http_methods(["GET"])
def detail(request, pk):
    """Fiche (FR-008) : coordonnées, entreprise, fin d'accès, double authentification et
    étapes ; une étape non terminée qui finit après la fin d'accès est signalée."""
    person = _subcontractor(pk)
    today = timezone.localdate()
    access, tone = labels.access(person, today, access_end_days([person])[person.pk])
    # Un chantier facturé n'avance plus : son accès n'y manque à personne.
    steps = [
        (step, crew.ends_early(person, step) and not step.worksite.is_invoiced)
        for step in services.steps_of(person)
    ]
    return render(
        request,
        "subcontractors/detail.html",
        {
            "person": person,
            "access": access,
            "tone": tone,
            "is_open": person.access_open(today),
            "blocked_until": services.blocked_until(person, today),
            "two_factor": labels.two_factor(person),
            "steps": steps,
            # Encore à son nom : quelqu'un d'autre doit le reprendre (D-892).
            "vehicles": getattr(open_work.one(open_work.VEHICLES, person), "items", ()),
        },
    )


@access_policy("office")
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    """Modification : noms, coordonnées, entreprise et fin d'accès (une date nouvelle
    rétablit l'accès) ; identifiant et rôle fixés. À l'envoi, la fiche est verrouillée : de deux
    envois au même instant, le second se compare au premier (D-661)."""
    person = locked(request, _people(), pk=pk)
    initial = {
        "prenom": person.first_name,
        "nom": person.last_name,
        "telephone": person.phone,
        "email": person.email,
        "entreprise": person.company_id,
        "fin_acces": person.access_ends_on,
    }
    form = SubcontractorUpdateForm(
        request.POST or None,
        initial=initial,
        current_end=person.access_ends_on,
        username=person.username,
    )
    if request.method == "POST" and form.is_valid():
        changed = services.update_subcontractor(
            person, actor=request.user, company=form.company(), **form.values()
        )
        if changed:
            messages.success(request, "Sous-traitant enregistré.")
        else:
            messages.info(request, "Aucune modification.")
        return redirect("subcontractors:detail", pk=person.pk)
    return render(request, "subcontractors/form.html", {"form": form, "person": person})


@access_policy("office")
@require_POST
def end_access(request, pk):
    """« Mettre fin à l'accès » (FR-012) : tout de suite, sessions et appareils compris."""
    person = _subcontractor(pk)
    if services.end_access(person, actor=request.user):
        messages.success(request, "Accès terminé : ses sessions sont fermées.")
    else:
        messages.info(request, "Son accès avait déjà pris fin.")
    return redirect("subcontractors:detail", pk=person.pk)


@access_policy("office")
@require_http_methods(["GET", "POST"])
def password(request, pk):
    """Nouveau mot de passe provisoire (règles des comptes) ; ses sessions sont fermées."""
    person = _subcontractor(pk)
    form = ProvisionalPasswordForm(request.POST or None, user=person)
    if request.method == "POST" and form.is_valid():
        services.reset_password(person, form.cleaned_data["password1"], actor=request.user)
        messages.success(
            request,
            "Nouveau mot de passe provisoire enregistré : communiquez-le de vive voix. Ses "
            "sessions sont fermées et ses appareils retirés des notifications ; il le changera à "
            "sa prochaine connexion.",
        )
        return redirect("subcontractors:detail", pk=person.pk)
    return render(request, "subcontractors/password.html", {"person": person, "form": form})


@access_policy("office")
@require_POST
def unlock(request, pk):
    """« Débloquer » (D-713) : après trop de mots de passe faux, il réessaie tout de suite."""
    person = _subcontractor(pk)
    if services.unlock(person, actor=request.user):
        messages.success(request, lockout.RELEASED)
    else:
        messages.info(request, lockout.NOT_BLOCKED)
    return redirect("subcontractors:detail", pk=person.pk)


@access_policy("office")
@require_POST
def two_factor_reset(request, pk):
    """Réinitialisation de la double authentification (T2) : il la réactive à sa prochaine
    connexion, avant toute autre page."""
    person = _subcontractor(pk)
    services.reset_two_factor(person, actor=request.user)
    messages.success(
        request,
        "Double authentification réinitialisée : ses sessions sont fermées et ses appareils "
        "retirés des notifications ; il l'activera à nouveau à sa prochaine connexion.",
    )
    return redirect("subcontractors:detail", pk=person.pk)
