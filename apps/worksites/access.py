"""Qui voit un chantier et qui peut y faire quoi (D-221, D-228, research.md R3).

- Bureau (Direction, Bureau) : tous les chantiers, tous les gestes.
- Compte qui intervient sur le terrain : les chantiers non annulés dont il est responsable,
  ou membre de l'équipe par défaut, ou de l'équipe d'une étape active (FR-010) ; tout autre
  chantier lui répond 404, fichiers compris.
- Sous-traitant (lot F11, FR-013) : tant que son accès court, les chantiers non annulés dont
  une étape non retirée l'a dans son équipe, rien d'autre (jamais responsable ni équipe par
  défaut) ; il ne termine ni ne rouvre une étape (FR-024).
- Tout autre compte : aucun chantier.

Terminer ou rouvrir une étape : l'équipe de l'étape, le responsable du chantier ou le bureau
(FR-012, FR-013) ; retirer une photo ou une observation : son auteur ou le bureau (FR-014,
FR-015). Les plans et documents du terrain sont choisis par une seule fonction,
``field_documents`` (revue du plan, R4) : visibles par l'équipe, sans prix, non retirés. Un
ouvrier retire celui qu'il a envoyé, le jour même (``can_withdraw``, D-804) ; le bureau le garde.
"""

from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone

from .models import Document, Step, Worksite


def worksites_visible_to(user):
    """Chantiers que cette personne peut ouvrir ; un filtre par objet sur chaque page."""
    if not user.is_authenticated or not user.is_active:
        return Worksite.objects.none()
    if user.allows("office"):
        return Worksite.objects.all()
    in_a_step = Step.objects.filter(worksite=OuterRef("pk"), removed_at__isnull=True, team=user)
    if user.is_subcontractor:
        if not user.access_open():
            return Worksite.objects.none()
        return Worksite.objects.filter(cancelled_at__isnull=True).filter(Exists(in_a_step))
    if not user.allows("field"):
        return Worksite.objects.none()
    in_default_team = Worksite.team.through.objects.filter(
        worksite_id=OuterRef("pk"), user_id=user.pk
    )
    return Worksite.objects.filter(cancelled_at__isnull=True).filter(
        Q(manager=user) | Exists(in_default_team) | Exists(in_a_step)
    )


def can_act_on_step(user, step: Step, *, worksite: Worksite | None = None) -> bool:
    """Terminer ou rouvrir une étape : son équipe, le responsable ou le bureau (FR-012).

    L'appelant a déjà lu le chantier par ``worksites_visible_to`` (sinon 404). L'équipe est
    lue par ``step.team.all()`` : préchargée par la fiche, une requête sinon."""
    if user.allows("office"):
        return True
    if user.is_subcontractor or not user.allows("field"):
        return False
    if (worksite or step.worksite).manager_id == user.pk:
        return True
    return any(member.pk == user.pk for member in step.team.all())


def closed_to_subcontractors(worksite: Worksite) -> bool:
    """Chantier terminé ou facturé (toutes ses étapes, au moins une, terminées) : le
    sous-traitant n'y ajoute ni n'y retire plus rien (lot F11, FR-023, D-561) ; une lecture."""
    counts = Step.objects.filter(worksite=worksite, removed_at__isnull=True).aggregate(
        total=Count("pk"), done=Count("pk", filter=Q(done_at__isnull=False))
    )
    return counts["total"] > 0 and counts["done"] == counts["total"]


def author_name(user) -> str:
    """Nom montré d'un auteur ; un sous-traitant avec son entreprise d'aujourd'hui (FR-023)."""
    if user.is_subcontractor and user.company_id:
        return f"{user.display_name} ({user.company.name})"
    return user.display_name


def can_remove(user, item) -> bool:
    """Retirer une photo ou une observation : son auteur ou le bureau (D-221)."""
    if user.allows("office"):
        return True
    author = getattr(item, "uploaded_by_id", None) or getattr(item, "author_id", None)
    return author is not None and author == user.pk


def can_withdraw(user, worksite: Worksite, document: Document) -> bool:
    """L'ouvrier retire le document qu'il a envoyé, le jour même (jour suisse ; R34-2, D-804).
    Ni le bureau, qui l'efface après sa question, ni un sous-traitant ; un chantier facturé est
    fermé à l'équipe, comme pour l'envoi (D-488)."""
    return (
        user.allows("field")
        and document.uploaded_by_id == user.pk
        and not worksite.is_cancelled
        and not worksite.is_invoiced
        and timezone.localdate(document.uploaded_at) == timezone.localdate()
    )


def field_documents(user, worksite: Worksite):
    """Plans et documents que cette personne voit sur ce chantier (onglets, nombres, fichier).

    Bureau : tous ceux qui ne sont pas retirés. Terrain : seulement ceux que le bureau a
    rendus visibles par l'équipe et qui ne contiennent pas de prix (D-221, D-227)."""
    documents = Document.objects.filter(worksite=worksite, removed_at__isnull=True)
    if user.allows("office"):
        return documents
    return documents.filter(team_visible=True, has_prices=False)
