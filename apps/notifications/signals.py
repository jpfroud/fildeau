"""Compte désactivé (FR-007, FR-022) : appareils retirés, urgences qui l'attendaient signalées.

Le récepteur ne fait rien pour un compte actif (aucune requête) ; pour un compte inactif, il
est sans effet la deuxième fois (``urgent.on_deactivated``, R19).
"""

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from . import urgent


@receiver(
    post_save, sender=settings.AUTH_USER_MODEL, dispatch_uid="notifications_account_deactivated"
)
def account_saved(sender, instance, created, **kwargs):
    if created or instance.is_active:
        return
    urgent.on_deactivated(instance)
