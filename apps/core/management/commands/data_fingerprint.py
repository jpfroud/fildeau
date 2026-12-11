import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.fingerprint import compare, manifest


class Command(BaseCommand):
    help = (
        "Empreintes des données (nombre de lignes par table) et des fichiers, "
        "sans aucune valeur de donnée ; --compare vérifie qu'aucune donnée n'a disparu ni changé."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--json", action="store_true", help="Affiche le manifeste JSON (par défaut)."
        )
        parser.add_argument("--output", help="Écrit le manifeste dans ce fichier.")
        parser.add_argument(
            "--compare",
            nargs=2,
            metavar=("AVANT", "APRES"),
            help="Compare deux manifestes : échec si une table a disparu ou un comptage diffère.",
        )

    def handle(self, *args, **options):
        if options["compare"]:
            before, after = (
                json.loads(Path(path).read_text(encoding="utf-8")) for path in options["compare"]
            )
            problems = compare(before, after)
            if problems:
                raise CommandError("Empreintes différentes :\n- " + "\n- ".join(problems))
            self.stdout.write("Empreintes identiques.")
            return
        text = json.dumps(manifest(), sort_keys=True, indent=2)
        if options["output"]:
            Path(options["output"]).write_text(text + "\n", encoding="utf-8")
        else:
            self.stdout.write(text)
