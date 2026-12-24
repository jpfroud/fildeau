"""Ce que les entretiens apportent aux pages des apps du dessous (research.md R6, R10), inscrit
par ``MaintenanceConfig.ready()`` :

- l'encadré « Entretien périodique » de la fiche du bureau d'une demande d'entretien
  (``extensions.register_detail_box``) ;
- les intervenants habituels de l'entretien, proposés quand le bureau planifie sa demande
  (``extensions.register_suggested_workers``) ;
- le bloc « Entretiens » de la fiche d'un lieu (``directory.history.register``).

L'encadré et les intervenants rendent tout de suite « rien » pour une demande qui n'est pas un
entretien, et l'encadré pour la fiche du terrain : aucune lecture de plus sur les pages des
demandes de la V1.
"""

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.safestring import SafeString

from apps.directory import history
from apps.interventions import extensions
from apps.interventions.extensions import Box

from . import display
from .models import MaintenanceRule, Occurrence, State

BOX = "maintenance/_box.html"
LOCATION_BLOCK = "maintenance/_location.html"


def _occurrence(intervention) -> Occurrence | None:
    if intervention is None or not intervention.is_maintenance:
        return None
    return Occurrence.objects.select_related("rule").filter(intervention=intervention).first()


def detail_boxes(request, intervention, *, for_field: bool = False) -> list[Box]:
    """Encadré de la fiche du bureau : l'entretien, l'échéance, le lien vers l'entretien."""
    if for_field or not getattr(request.user, "is_office", False):
        return []
    occurrence = _occurrence(intervention)
    if occurrence is None:
        return []
    return [Box(BOX, {"rule": occurrence.rule, "occurrence": occurrence})]


def usual_workers(intervention) -> list:
    """Intervenants habituels de l'entretien de cette demande (FR-016, D-258)."""
    if not intervention.is_maintenance:
        return []
    users = get_user_model().objects.filter(
        pk__in=Occurrence.objects.filter(intervention=intervention).values("rule__usual_workers")
    )
    return list(users.order_by("last_name", "first_name", "username"))


def location_block(request, *, building=None, location=None) -> SafeString:
    """Bloc « Entretiens » de la fiche d'un lieu (FR-014) : ses entretiens actifs et suspendus,
    « Ajouter un entretien » ; rien pour qui n'est pas du bureau. La fiche d'un immeuble montre ceux
    de son adresse seule (une maison), qui n'a pas d'autre fiche (D-737), et rien d'autre."""
    if not getattr(request.user, "is_office", False):
        return SafeString("")
    if location is None and building is not None:
        location = building.locations.unspecified().first()
    if location is None:
        return SafeString("")
    rules = (
        MaintenanceRule.objects.filter(location=location)
        .exclude(state=State.STOPPED)
        .select_related("location__building", "requester")
    )
    context = {"location": location, "rows": display.rows(rules, today=timezone.localdate())}
    return render_to_string(LOCATION_BLOCK, context, request=request)


def register() -> None:
    extensions.register_detail_box(detail_boxes)
    extensions.register_suggested_workers(usual_workers)
    history.register(location_block)
