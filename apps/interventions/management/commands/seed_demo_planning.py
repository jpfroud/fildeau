"""Planning fictif chargé pour les tests E2E : 8 intervenants de plus, 300 rendez-vous (SC-002).

Mesure du mois et du jour en « 4G lente » avec 10 intervenants et 300 interventions dans le
mois (spécification 002). Refusé sur un environnement qui contient des données réelles, comme
``seed_demo``, qu'il suit. Noms, adresse et descriptions inventés. Relancé, il complète le mois
en cours sans rien dupliquer.
"""

from calendar import monthrange
from datetime import time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User
from apps.core.guards import refuse_if_protected
from apps.directory.models import Building, Location, Requester

from ... import planning, services
from ...appointments import Appointment
from ...models import Intervention

# Intervenants fictifs : prénoms et noms inventés, sans mot de passe utilisable.
VOLUME_WORKERS = [
    ("volume1.demo", "Alix", "Arve"),
    ("volume2.demo", "Basile", "Bise"),
    ("volume3.demo", "Céleste", "Clos"),
    ("volume4.demo", "Dorian", "Dranse"),
    ("volume5.demo", "Elsa", "Etang"),
    ("volume6.demo", "Félix", "Fontaine"),
    ("volume7.demo", "Gaëlle", "Gour"),
    ("volume8.demo", "Hugo", "Hêtre"),
]
INTERVENTIONS = 300
DESCRIPTION = "Rendez-vous fictif du planning de démonstration."
SLOTS = [
    ("matin", None, None),
    ("apres_midi", None, None),
    ("heure", time(8), time(10)),
    ("journee", None, None),
]


class Command(BaseCommand):
    help = (
        "Ajoute 8 intervenants fictifs et 300 rendez-vous fictifs dans le mois en cours "
        "(tests E2E du planning). Refusé sur un environnement qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement d'un planning de démonstration (seed_demo_planning)")
        office = User.objects.filter(username="bureau.demo", is_active=True).first()
        if office is None:
            raise CommandError("Lancez d'abord seed_demo : le compte bureau.demo manque.")
        with transaction.atomic():
            workers = [self._worker(*names) for names in VOLUME_WORKERS]
            requester, _ = Requester.objects.get_or_create(
                name="Régie Planning Fictive", kind="regie"
            )
            building, _ = Building.objects.get_or_create(
                street="Rue du Planning Fictif", number="1", postal_code="1000", city="Exempleville"
            )
            location, _ = Location.objects.get_or_create(
                building=building, kind="logement", floor="1", designation="A"
            )
        first = planning.today().replace(day=1)
        days = monthrange(first.year, first.month)[1]
        done = Intervention.objects.filter(
            description=DESCRIPTION,
            appointment_start_date__gte=first,
            appointment_start_date__lte=first + timedelta(days=days - 1),
        ).count()
        for index in range(done, INTERVENTIONS):
            day = first + timedelta(days=index % days)
            slot, start, end = SLOTS[index % len(SLOTS)]
            item = services.create_intervention(
                actor=office, requester=requester, location=location, description=DESCRIPTION
            )
            services.plan_intervention(
                item,
                appointment=Appointment(day, day, slot, start, end),
                workers=[workers[index % len(workers)]],
                version=item.version,
                actor=office,
            )
        self.stdout.write(
            f"Planning fictif prêt : {len(workers)} intervenants fictifs, "
            f"{INTERVENTIONS} rendez-vous en {first:%m.%Y}."
        )

    @staticmethod
    def _worker(username, first_name, last_name):
        worker, created = User.objects.get_or_create(
            username=username,
            defaults={
                "role": Role.TECHNICIEN,
                "first_name": first_name,
                "last_name": last_name,
                "is_field_worker": True,
            },
        )
        if created:
            worker.set_unusable_password()
            worker.save(update_fields=["password"])
        return worker
