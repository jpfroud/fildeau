"""Export mensuel des heures d'une personne, pour le bureau (lot F6, US8, FR-033, D-269).

``?mois=`` est lu par ``agenda.month_from`` : une valeur invalide ou hors des années admises
donne le mois en cours (revue technique, constat 2.1). Le fichier n'est jamais gardé en cache
et son nom ne porte pas le nom de la personne ; chaque export va au journal (``export.hours``).
Refusé au terrain (403) : la politique « office » est vérifiée côté serveur.
"""

from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET

from apps.core.audit import record
from apps.core.policies import access_policy
from apps.interventions import agenda

from . import export
from .views import _person

office = access_policy("office")


def _download(content: bytes, content_type: str, name: str) -> HttpResponse:
    """Pièce jointe jamais gardée en cache, comme les exports de la V1."""
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=name)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _export(request, pk: int, extension: str) -> HttpResponse:
    person = _person(pk)
    now = timezone.localtime()
    month = agenda.month_from(request.GET.get("mois"), today=now.date())
    content = export.content(person, month, extension, now=now)
    record(
        "export.hours",
        actor=request.user,
        object_type="user",
        object_id=person.pk,
        field=extension,
        new_value=f"{person.display_name}, {month:%m.%Y}",
    )
    return _download(content, export.EXTENSIONS[extension], export.filename(extension, month))


@office
@require_GET
def month_xlsx(request, pk):
    return _export(request, pk, "xlsx")


@office
@require_GET
def month_csv(request, pk):
    return _export(request, pk, "csv")
