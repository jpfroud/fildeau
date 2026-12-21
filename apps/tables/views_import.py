"""Pages de l'import (US6, T037, T038, contracts/routes.md) : Direction seulement (D-340)."""

from django.http import Http404
from django.views.decorators.http import require_GET

from apps.core.policies import access_policy, refuse_head

from . import exporting
from .imports import flow, templates

direction = access_policy("direction")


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
