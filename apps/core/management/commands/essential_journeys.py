from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError

from apps.core import journeys

CHECK_FAILED = 14  # code de fildeau check (contracts/ops-preprod.md)


class Command(BaseCommand):
    help = (
        "Préproduction (spec 013) : parcours essentiels de chaque rôle par HTTP réel, avec les "
        "comptes fictifs. Une ligne « ok <rôle>:<étape> » par étape réussie, puis « failed "
        "<rôle>:<étape> status=<code> » au premier échec (code 14). Refusé (code 2), sans "
        "aucune requête, sur un environnement aux données réelles, avec un compte non fictif ou "
        "sans les variables FILDEAU_DEMO_*."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--base-url", required=True, help="adresse du proxy, http://caddy")
        parser.add_argument(
            "--host", help="nom de site envoyé (en-tête Host) ; par défaut, celui de --base-url"
        )

    def handle(self, *args, **options):
        base_url = options["base_url"]
        parts = urlsplit(base_url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise CommandError("--base-url : adresse http:// ou https:// attendue.", returncode=2)
        try:
            values = journeys.prepare()
        except journeys.Refused as refusal:
            raise CommandError(f"Refusé : {refusal}.", returncode=2) from None
        if not journeys.run(base_url, values, write=self.stdout.write, host=options["host"]):
            raise CommandError("Parcours essentiels en échec.", returncode=CHECK_FAILED)
