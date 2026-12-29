"""Une fiche d'employé pour chaque compte du personnel créé (FR-001) ; jamais pour un
sous-traitant (lot F11, R6 : il n'est pas un employé).

Les comptes existants ont reçu la leur par la migration (``CreateRowsForEach``) ; un compte
créé par l'ancienne version pendant un déploiement n'en a pas : sa fiche se lit vide
(``employees.employee_of``) et naît à la première modification.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Employee

DEPARTURE_FIELDS = frozenset({"is_active", "last_day"})


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="staff_employee_for_account")
def create_employee(sender, instance, created, raw=False, **kwargs):
    if created and not raw and not getattr(instance, "is_subcontractor", False):
        Employee.objects.get_or_create(user=instance)


@receiver(post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="staff_employee_departure")
def follow_departure(sender, instance, created, update_fields=None, **kwargs):
    """``inactive_since`` suit la date de sortie dès le geste (D-868) : le lendemain du dernier
    jour, vide pour un compte rouvert. Un compte désactivé sans date garde la règle de la nuit
    (``documents.mark_departures``)."""
    if created or not DEPARTURE_FIELDS & set(update_fields or ()):
        return
    if instance.is_active:
        since = None
    elif instance.last_day is not None:
        since = instance.last_day + timedelta(days=1)
    else:
        return
    Employee.objects.filter(user=instance).update(inactive_since=since)
