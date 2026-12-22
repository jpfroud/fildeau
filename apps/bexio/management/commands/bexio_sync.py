"""Relecture de nuit des factures dans bexio (spec 022, R9 ; contracts/routes.md).

Lancée à 05:30 par ``fildeau bexio-sync`` (minuteur du serveur). La dernière ligne est la seule
sortie lue par le serveur : ``RESULT bexio off``, ``renew``, ``paused`` ou
``read=<n> invoiced=<n> problems=<n>`` ; code 0 dans tous ces cas.
"""

from django.core.management.base import BaseCommand

from apps.bexio import sync


class Command(BaseCommand):
    help = "Relit dans bexio les brouillons ouverts et les factures récentes (spec 022, R9)."

    def handle(self, *args, **options):
        self.stdout.write(sync.run(sync.NIGHT).line())
