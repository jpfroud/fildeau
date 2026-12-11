from datetime import timedelta

from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

RETENTION = timedelta(days=90)


class Command(BaseCommand):
    help = (
        "Supprime les sessions expirées et les traces de connexion (django-axes) de plus de "
        "90 jours. Tables techniques seulement, jamais de données métier."
    )

    def handle(self, *args, **options):
        call_command("clearsessions")
        cutoff = timezone.now() - RETENTION
        deleted = 0
        with transaction.atomic():
            for model in (AccessAttempt, AccessLog, AccessFailureLog):
                deleted += model.objects.filter(attempt_time__lt=cutoff).delete()[0]
        self.stdout.write(
            f"Sessions expirées supprimées ; {deleted} trace(s) ancienne(s) supprimée(s)."
        )
