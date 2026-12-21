"""Lien entre un chantier et son groupe de discussion (spec 018, R6, D-308).

Le lien n'est jamais retiré : un chantier annulé garde son groupe (ses sous-traitants en sont
retirés) et le même groupe resservira si le chantier est rétabli. Seule la réconciliation des
groupes (``groups.py``) l'écrit.
"""

from django.db import models
from django.utils import timezone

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
