"""Liens entre un chantier et son groupe de discussion (spec 018, R6, D-308), et entre une
entreprise sous-traitante et le sien (lot L7, US9, D-512).

Le lien n'est jamais retiré : un chantier annulé garde son groupe (ses sous-traitants en sont
retirés) et le même groupe resservira si le chantier est rétabli. Seule la réconciliation des
groupes (``groups.py``) l'écrit.
"""

from django.db import models
from django.utils import timezone

from apps.accounts.models import Company
from apps.chat.models import Group
from apps.worksites.models import Worksite


class WorksiteGroup(models.Model):
    """Un chantier a au plus un groupe ; un groupe a au plus un chantier."""

    worksite = models.OneToOneField(
        Worksite, verbose_name="chantier", on_delete=models.PROTECT, related_name="+"
    )
    group = models.OneToOneField(
        Group, verbose_name="groupe", on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField("créé le", default=timezone.now)

    class Meta:
        verbose_name = "groupe d'un chantier"
        verbose_name_plural = "groupes des chantiers"

    def __str__(self) -> str:
        return f"{self.worksite_id} → {self.group_id}"


class CompanyGroup(models.Model):
    """Groupe d'une entreprise sous-traitante avec le bureau (spec 018, US9 ; lot L7, D-512) : une
    entreprise a au plus un groupe, un groupe au plus une entreprise. ``access_open`` garde l'état
    de l'accès de l'entreprise qui a décidé du dernier archivage ou de la dernière réactivation :
    seul un changement de cet état y touche, un geste de la Direction à la main reste (D-513)."""

    company = models.OneToOneField(
        Company, verbose_name="entreprise", on_delete=models.PROTECT, related_name="+"
    )
    group = models.OneToOneField(
        Group, verbose_name="groupe", on_delete=models.PROTECT, related_name="+"
    )
    access_open = models.BooleanField("accès ouvert", default=True)
    created_at = models.DateTimeField("créé le", default=timezone.now)

    class Meta:
        verbose_name = "groupe d'une entreprise"
        verbose_name_plural = "groupes des entreprises"

    def __str__(self) -> str:
        return f"{self.company_id} → {self.group_id}"
