"""Téléchargements de L5 : liste filtrée (tableur, CSV) et rapport PDF (contracts/routes.md).

Bureau et Direction seulement (FR-005, US6-3) : un technicien reçoit 403, même par l'adresse
directe, sans fichier ni entrée de journal. Chaque lecture passe par ``interventions_visible_to``
(droits par objet) ; la liste est celle de la vue de suivi, toutes pages (CA-8, D-053).
"""

from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.audit import record
from apps.core.policies import access_policy, refuse_head
from apps.interventions import tracking
from apps.interventions.access import interventions_visible_to

from . import pdf, report, sending, spreadsheet

office = access_policy("office")

# Colonne de la date dans ``tracking.COLUMNS`` : une vraie date dans le tableur, même jour.
DATE_COLUMN = tracking.COLUMNS.index("Date")
FORMATS = {
    "xlsx": (spreadsheet.xlsx_bytes, spreadsheet.XLSX_TYPE),
    "csv": (spreadsheet.csv_bytes, spreadsheet.CSV_TYPE),
}
# « Envoyer le rapport » (rang 9, D-469) : façon d'envoyer, et ce qu'en dit le journal.
SENT_WAYS = {"partage": "par le partage", "message": "par un message"}


def download(content: bytes, content_type: str, name: str) -> HttpResponse:
    """Pièce jointe jamais gardée en cache ; le nom ne porte aucune donnée personnelle."""
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=name)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def export_row(intervention) -> list:
    """La ligne affichée (``tracking.row``), avec la date de l'intervention en vraie date."""
    cells = list(tracking.row(intervention))
    cells[DATE_COLUMN] = intervention.intervention_date
    return cells


def _list(request, extension: str) -> HttpResponse:
    result = tracking.tracked(request.GET, queryset=interventions_visible_to(request.user))
    if result.interventions is None:
        # Filtre invalide : la vue de suivi montre le message ; aucun fichier (D-053).
        params = request.GET.copy()
        params.pop("page", None)
        url = reverse("billing:tracking")
        return redirect(f"{url}?{params.urlencode()}" if params else url)
    rows = [export_row(intervention) for intervention in result.interventions]
    build, content_type = FORMATS[extension]
    content = build(tracking.COLUMNS, rows)
    record(
        "export.list",
        actor=request.user,
        object_type="export",
        field=extension,
        new_value=f"{len(rows)} intervention{'s' if len(rows) > 1 else ''}",
    )
    return download(content, content_type, spreadsheet.filename(extension, timezone.localdate()))


# HEAD refusé : aucun fichier produit ni journalisé pour une réponse sans contenu (D-152).
@office
@refuse_head
@require_GET
def list_xlsx(request):
    return _list(request, "xlsx")


@office
@refuse_head
@require_GET
def list_csv(request):
    return _list(request, "csv")


@office
@refuse_head
@require_GET
def report_pdf(request, number):
    """Rapport PDF d'une intervention, à tout statut (US6-2, D-055), journalisé (D-056)."""
    queryset = interventions_visible_to(request.user).select_related(
        "requester", "location__building"
    )
    intervention = get_object_or_404(queryset, number=number)
    content = pdf.render(report.build(intervention, produced_at=timezone.localtime()))
    record(
        "export.report_pdf",
        actor=request.user,
        object_type="intervention",
        object_id=intervention.pk,
    )
    return download(content, "application/pdf", f"rapport-{intervention.number}.pdf")


@office
@require_http_methods(["GET", "POST"])
def report_sent(request, number):
    """Date d'envoi du rapport notée au journal (rang 9, D-469).

    Le partage du téléphone ou de l'ordinateur, ou le message prérempli, est fait par le
    navigateur (``exports/send_report.js``) : aucun serveur d'envoi, aucun contenu reçu ici.
    Lue, l'adresse rend la phrase que la fiche garde sous le bouton (R20-1, D-699)."""
    intervention = get_object_or_404(interventions_visible_to(request.user), number=number)
    if request.method == "GET":
        line = sending.sent_line(intervention)
        return HttpResponse(line, content_type="text/plain; charset=utf-8")
    noted = SENT_WAYS.get(request.POST.get("way", ""))
    if noted is None:
        return HttpResponseBadRequest("Façon d'envoyer inconnue.")
    record(
        sending.SENT,
        actor=request.user,
        object_type="intervention",
        object_id=intervention.pk,
        new_value=noted,
    )
    return HttpResponse(status=204)
