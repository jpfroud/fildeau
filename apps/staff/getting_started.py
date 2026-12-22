"""« À faire pour démarrer » (cahier de recette, partie 5 ; V16, D-532).

Carte en haut du tableau de bord de la Direction : seulement les réglages qui manquent encore,
dans l'ordre de la mise en route (partie 5.2), une ligne et un lien chacun. Elle disparaît
d'elle-même quand tout est fait : rien n'est enregistré, ni bouton pour la masquer, ni
migration. Le Bureau et le terrain ne la voient jamais.

Elle s'inscrit au tableau de bord par ``interventions.extensions.register_home_box`` : le
planning n'importe pas cette app (tests/test_boundaries.py).
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import Role
from apps.core.models import SiteSettings, WorkingDay
from apps.interventions.extensions import Box

from .models import LeaveEntitlement, StaffSettings

TEMPLATE = "staff/_getting_started.html"


@dataclass(frozen=True)
class Missing:
    """Un réglage qui manque : le geste à faire et la page où le faire."""

    text: str
    url: str


def missing() -> list[Missing]:
    """Ce qui manque encore, dans l'ordre de la partie 5.2 du cahier de recette ; cinq lectures
    courtes au plus, seulement pour la Direction."""
    found: list[Missing] = []
    company = SiteSettings.objects.filter(pk=1).first()
    if company is None or not company.company_name.strip():
        found.append(Missing("Saisir le nom de l'entreprise", reverse("site_settings")))
    # Les sept jours sont créés au premier enregistrement des horaires (D-076).
    if not WorkingDay.objects.exists():
        found.append(Missing("Régler les horaires de l'entreprise", reverse("working_hours")))
    staff = StaffSettings.objects.filter(pk=1).first()
    if staff is None or not staff.canton:
        found.append(Missing("Choisir le canton des jours fériés", reverse("staff:holidays")))
    field = (
        get_user_model()
        .objects.filter(is_active=True, is_field_worker=True)
        .exclude(role=Role.SOUS_TRAITANT)
    )
    if not field.exists():
        found.append(Missing("Ajouter le premier employé de terrain", reverse("staff:list")))
    if not LeaveEntitlement.objects.exists():
        found.append(Missing("Saisir les droits de vacances", reverse("staff:leave")))
    if company is None or not company.absences_tracked:
        found.append(
            Missing(
                "Confirmer que les absences sont tenues dans Fildeau",
                reverse("working_hours") + "#id_absences_tracked",
            )
        )
    return found


def home_box(request) -> list[Box]:
    """Encadré du tableau de bord : pour la Direction seulement, et tant qu'il manque quelque
    chose."""
    if not request.user.allows("direction"):
        return []
    lines = missing()
    return [Box(TEMPLATE, {"lines": lines})] if lines else []
