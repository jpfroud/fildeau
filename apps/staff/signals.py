"""Une fiche d'employé pour chaque compte du personnel créé (FR-001) ; jamais pour un
sous-traitant (lot F11, R6 : il n'est pas un employé).

Les comptes existants ont reçu la leur par la migration (``CreateRowsForEach``) ; un compte
créé par l'ancienne version pendant un déploiement n'en a pas : sa fiche se lit vide
(``employees.employee_of``) et naît à la première modification.
"""

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Employee


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="staff_employee_for_account")
def create_employee(sender, instance, created, raw=False, **kwargs):
    if created and not raw and not getattr(instance, "is_subcontractor", False):
        Employee.objects.get_or_create(user=instance)
