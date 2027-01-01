"""Pages de l'import (US6, T037, T038, contracts/routes.md) : Direction seulement (D-340).

« Vérifier » et « Importer » reçoivent le fichier en mémoire seulement (``memory_upload`` :
5 Mo au plus, jeton CSRF exigé) ; rien n'est gardé entre les deux (D-346, research.md R4).
Sans JavaScript, l'aperçu revient en page entière et le fichier se choisit de nouveau.

Une seule zone change (``#apercu``, D-736) : « Vérifier », puis à sa place le résultat, seul, avec
« Importer » s'il y a quelque chose à écrire ; un autre fichier ou une autre sorte l'efface.
"""

from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.core.policies import access_policy, refuse_head

from . import exporting
from .imports import flow, templates, uploads, worksites
from .imports.uploads import memory_upload

direction = access_policy("direction")
STOPPED = (
    "Lecture arrêtée après 1\u202f000 lignes vides de suite : les lignes plus bas ne sont pas lues."
)
CHOOSE_AGAIN = "Pour importer, choisissez de nouveau le même fichier, puis touchez ce bouton."
READ_AGAIN = "Un import ne s'annule pas : relisez ces lignes."
# Mesuré avec 5 000 lignes, PC chargé : 40 s pour vérifier, 46 s pour importer (R56-8, D-736).
WAIT = "Jusqu'à une minute pour 5\u202f000 lignes."

NO_KIND = "Choisissez la sorte de fichier."
OTHER_FILE = "autre"  # « Vérifier un autre fichier », par HTMX : la tuile revient vide


class ImportForm(forms.Form):
    sorte = forms.ChoiceField(
        label="Sorte de fichier",
        choices=[(slug, kind.title) for slug, kind in flow.KINDS.items()],
        error_messages={"required": NO_KIND, "invalid_choice": NO_KIND},
    )
    fichier = forms.FileField(
        label="Fichier (Excel ou CSV)",
        widget=forms.FileInput(
            attrs={
                "accept": ".xlsx,.csv",
                "data-max-file": str(uploads.MAX_BYTES),
                "data-too-large-file": uploads.TOO_BIG,
            }
        ),
        help_text="5 Mo au plus.",
        error_messages={"required": "Choisissez un fichier.", "empty": "Ce fichier est vide."},
    )
    jeton = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean(self):
        """Une tuile en rouge prend le clavier : la faute se voit et se corrige là (P43-4)."""
        if "fichier" in self.errors:
            self.fields["fichier"].widget.attrs["autofocus"] = True
        return super().clean()


FORMAT_NAMES = {"xlsx": "Excel", "csv": "CSV"}


def _models(kind) -> list[tuple[str, str]]:
    """L'adresse et le nom de chaque modèle d'une sorte (F15 : « Excel » plutôt que « XLSX »)."""
    return [
        (
            reverse("tables:import_template", kwargs={"kind": kind.slug, "fmt": fmt}),
            FORMAT_NAMES.get(fmt, fmt.upper()),
        )
        for fmt in templates.FORMATS
    ]


def _cards() -> list[dict]:
    return [
        {
            "kind": kind,
            "notes": [*kind.notes, f"Colonnes obligatoires : {', '.join(kind.required)}."],
            "links": _models(kind),
        }
        for kind in flow.KINDS.values()
    ]


def _order() -> str:
    """L'ordre des fichiers, celui de ``flow.KINDS`` (R56-5, D-739) : un chantier, comme une
    intervention, cherche son client dans le répertoire."""
    names = (kind.title[:1].lower() + kind.title[1:] for kind in flow.KINDS.values())
    return f"Dans cet ordre : {', '.join(names)}."


def _refusals(form, preview, error) -> list[str]:
    """Ce que dit l'encadré rouge au-dessus du résultat, ou à sa place : un envoi refusé, un aperçu
    qui ne vaut plus, un fichier illisible. Un champ refusé porte sa propre phrase."""
    said = [error, preview.refusal, preview.file_error] if preview else [error]
    return [reason for reason in said if reason]


def _render(request, form, *, preview=None, error="", waiting=0):
    result = preview if preview and not preview.file_error else None
    ready = bool(result and result.ready)
    asked = request.method == "POST" or OTHER_FILE in request.GET
    context = {
        "waiting": waiting,
        "waiting_text": worksites.waiting_text(waiting) if waiting else "",
        "title": "Import",
        "form": form,
        "refusals": _refusals(form, preview, error),
        "result": result,
        # « Vérifier » : tant qu'il n'y a pas de résultat ; sans script, aussi sous des erreurs.
        "start": result is None or not (ready or request.htmx),
        # Un fichier refusé, faux ou sans rien à importer se choisit de nouveau, même corrigé sous
        # le même nom : sa tuile revient vide. Celui qui est prêt reste, « Importer » le renvoie.
        "again": request.htmx and asked and not ready,
        # Colonnes obligatoires absentes : le modèle où recopier ses lignes (R56-12, D-734).
        "models": _models(preview.kind) if preview and preview.missing else [],
        "cards": _cards(),
        "order": _order(),
        # D-646 : la limite des sortes qui prennent moins de lignes, dite sous le formulaire.
        "limits": templates.form_limits(flow.KINDS.values()),
        "stopped_text": STOPPED,
        "choose_again": CHOOSE_AGAIN,
        "read_again": READ_AGAIN,
        "wait": WAIT,
    }
    shown = "tables/_preview.html" if request.htmx else "tables/import.html"
    response = render(request, shown, context)
    if request.htmx and form.is_bound and form.errors:
        response["HX-Reswap"] = "innerHTML"  # la faute est au-dessus : la page ne bouge pas
    return response


def _received(request):
    """Le formulaire envoyé, la sorte, le nom et le contenu du fichier ; ou la raison d'un refus."""
    form = ImportForm(request.POST, request.FILES)  # l'envoi est lu ici, sa taille connue après
    if uploads.too_big(request):
        # Rien n'est gardé d'un fichier trop gros : il se choisit de nouveau, sa sorte reste.
        return ImportForm(initial={"sorte": request.POST.get("sorte")}), None, "", uploads.TOO_BIG
    if not form.is_valid():
        return form, None, "", ""
    upload = form.cleaned_data["fichier"]
    return form, flow.KINDS[form.cleaned_data["sorte"]], upload.name, upload.read()


@direction
@require_GET
def page(request):
    """Page d'import : chaque sorte (``flow.KINDS``), ses modèles et les limites ; après un
    import de chantiers, combien attendent leurs étapes (cahier de recette V13). Demandée par HTMX,
    un fichier ou une sorte vient de changer : la zone du résultat repart de « Vérifier »."""
    after_worksites = request.GET.get("importe") == worksites.Worksites.slug
    chosen = request.GET.get("sorte")  # « Vérifier un autre fichier » garde la sorte
    form = ImportForm(initial={"sorte": chosen} if chosen in flow.KINDS else None)
    if OTHER_FILE in request.GET:
        form.fields["fichier"].widget.attrs["autofocus"] = True  # la tuile vide, sous le clavier
    return _render(request, form, waiting=worksites.waiting() if after_worksites else 0)


@direction
@memory_upload
@require_POST
def check(request):
    """« Vérifier » : l'aperçu, sans rien écrire."""
    form, kind, name, content = _received(request)
    if kind is None:
        return _render(request, form, error=content)
    return _render(request, form, preview=flow.verify(kind, name, content, request.user))


def _done(result: flow.Done):
    """Le résumé de l'import, puis le lien vers la liste de ce qu'il a créé (R56-6, D-733)."""
    kind = result.kind
    url = f"{reverse(kind.list_route)}{kind.list_filters}"
    label = kind.created_link if result.created else kind.completed_link
    read = flow.lines_read(result.lines)
    return format_html('{} : {}. <a href="{}">{}</a>', read, result.summary, url, label)


@direction
@memory_upload
@require_POST
def run(request):
    """« Importer » : tout ou rien ; sinon l'aperçu revient avec la raison."""
    form, kind, name, content = _received(request)
    if kind is None:
        return _render(request, form, error=content)
    result = flow.run(kind, name, content, request.user, form.cleaned_data["jeton"])
    if isinstance(result, flow.Done):
        messages.success(request, _done(result))
        url = reverse("tables:import")
        if kind.slug == worksites.Worksites.slug:
            url += f"?importe={kind.slug}"
        return HttpResponseClientRedirect(url) if request.htmx else redirect(url)
    return _render(request, form, preview=result)


@direction
@refuse_head
@require_GET
def template(request, kind: str, fmt: str):
    """Modèle de fichier d'une sorte, .xlsx ou CSV ; sorte ou format inconnu : 404."""
    found = flow.KINDS.get(kind)
    if found is None or fmt not in templates.FORMATS:
        raise Http404
    data = templates.content(found, fmt)
    return exporting.download(data, fmt, templates.filename(found, fmt))
