from django.core.management.base import BaseCommand, CommandError

from apps.accounts import two_factor


class Command(BaseCommand):
    help = (
        "Rechiffre les secrets de la double authentification avec la clé secrète actuelle, après "
        "un changement de DJANGO_SECRET_KEY (l'ancienne gardée dans DJANGO_SECRET_KEY_FALLBACKS "
        "le temps de la commande ; runbook, « Secrets »). N'affiche aucun secret."
    )

    def handle(self, *args, **options):
        done, unreadable = two_factor.rekey()
        self.stdout.write(f"Comptes rechiffrés : {done}.")
        if unreadable:
            raise CommandError(
                "Application illisible avec les clés actuelles pour : "
                + ", ".join(unreadable)
                + ". Remettre l'ancienne clé dans DJANGO_SECRET_KEY_FALLBACKS et relancer, "
                "ou réinitialiser ces comptes (reset_two_factor)."
            )
        self.stdout.write(self.style.SUCCESS("Tous les secrets utilisent la clé actuelle."))
