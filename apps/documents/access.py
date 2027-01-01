"""Droits sur les documents de la rubrique (lot F8 ; research.md R3, D-280, FR-011, FR-012).

Toute lecture d'un document de la rubrique passe par ``documents_visible_to`` : la liste, la
fiche, le fichier, la recherche, les nombres, les vignettes et encadrés des fiches et le tableau
de bord. Une personne qui ne peut pas ouvrir un document reçoit 404.

- Bureau et Direction : tout ce qui n'est pas retiré.
- Intervenant de terrain : seulement les documents montrés à l'équipe, sans prix, non retirés,
  et rattachés à l'entreprise, à une intervention qu'il voit sur le terrain, à un immeuble où il
  a une telle intervention ou un chantier qu'il voit, ou à un lieu où il a une telle
  intervention ou dont l'immeuble a un chantier qu'il voit. Le droit se recalcule à chaque
  requête : une intervention réaffectée ou sortie du planning ne montre plus rien.
- Compte désactivé, ou ni bureau ni terrain : rien.
"""

from django.db.models import Q

from apps.core.office_files import SPREADSHEETS
from apps.interventions.access import interventions_assigned_to
from apps.worksites.access import worksites_visible_to

from .models import Document


def documents_visible_to(user):
    if not (user.is_authenticated and user.is_active):
        return Document.objects.none()
    alive = Document.objects.filter(removed_at__isnull=True)
    if user.allows("office"):
        return alive
    if not user.allows("field"):
        return Document.objects.none()
    mine = interventions_assigned_to(user).order_by()
    sites = worksites_visible_to(user).order_by().values("building")
    company = Q(building__isnull=True, location__isnull=True, intervention__isnull=True)
    # Des listes lues une fois, pas une question par document (D-905).
    on_intervention = Q(intervention__in=mine.values("pk"))
    on_building = Q(building__in=mine.values("location__building")) | Q(building__in=sites)
    on_location = Q(location__in=mine.values("location")) | Q(location__building__in=sites)
    # Un tableur n'est jamais montré à l'équipe (contrainte de la base) ; écarté ici aussi
    # (lot L5, rang 18, D-489, TM-103).
    return (
        alive.filter(team_visible=True, has_prices=False)
        .exclude(content_type__in=sorted(SPREADSHEETS))
        .filter(company | on_intervention | on_building | on_location)
    )
