"""Véhicules et lieux du jour fictifs (lot F12, spec 019, T029, FR-036).

Trois véhicules aux noms génériques (une échéance proche, une dépassée, une à jour ; plaques
« GE 000001 » à « GE 000003 », qu'aucun canton ne délivre ; conducteurs fictifs de
``seed_demo``), créés par les services du Bureau, journal compris. Lieux du jour : trois
interventions planifiées aujourd'hui et une étape de chantier du jour, à des adresses publiques
qui existent, pour que la carte les place (deux à Genève, une en France voisine, l'étape à
Genève) ; aucun nom de personne ni d'entreprise réelle. Un samedi ou un dimanche, la carte ne
montre pas l'étape, comme le planning (D-271). Refusé sur un environnement qui contient des
données réelles, comme ``seed_demo``, qu'il suit. Relancé le même jour, il ne duplique rien ;
relancé un autre jour, il ajoute les lieux de ce jour-là.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.core.guards import refuse_if_protected
from apps.directory.models import Building, Location, Requester
from apps.interventions import services as interventions
from apps.interventions.appointments import Appointment
from apps.interventions.models import Intervention
from apps.worksites import services as worksites
from apps.worksites.models import Step, Worksite

from ... import services
from ...models import Vehicle

REQUESTER = ("Régie Démo Carte", "regie")
DESCRIPTION = "Rendez-vous fictif de la carte du jour (données de démonstration)."
WORKSITE = "Démonstration de la carte"  # titre du lieu : « Chantier Démonstration de la carte – … »
STEP = "Remplacement des colonnes (démo)"


@dataclass(frozen=True)
class DemoVehicle:
    name: str
    plate: str
    driver: str
    service: int | None  # jours depuis aujourd'hui (négatif : passé)
    inspection: int | None


@dataclass(frozen=True)
class DemoPlace:
    street: str
    number: str
    postal_code: str
    city: str
    slot: str
    subject: str
    worker: str


VEHICLES = (
    DemoVehicle("Fourgon atelier", "GE 000001", "technicien.demo", 200, 12),
    DemoVehicle("Fourgon chantier", "GE 000002", "technicien2.demo", -5, 300),
    DemoVehicle("Voiture de service", "GE 000003", "", 180, 400),
)
# Adresses publiques (bâtiments officiels, gare) : la conversion les trouve ; jamais celle d'un
# particulier ni d'un client.
PLACES = (
    DemoPlace("Rue de l'Hôtel-de-Ville", "2", "1204", "Genève", "matin",
              "Contrôle de la colonne d'eau (démo)", "technicien.demo"),
    DemoPlace("Place de Cornavin", "7", "1201", "Genève", "apres_midi",
              "Fuite sous évier (démo)", "technicien2.demo"),
    DemoPlace("Place de l'Hôtel de Ville", "1", "74100", "Annemasse", "journee",
              "Remplacement du chauffe-eau (démo)", "technicien.demo"),
)  # fmt: skip
STEP_PLACE = ("Place du Bourg-de-Four", "1", "1204", "Genève")


def _day(today: date, offset: int | None) -> date | None:
    return None if offset is None else today + timedelta(days=offset)


class Command(BaseCommand):
    help = (
        "Trois véhicules fictifs (échéance proche, dépassée, à jour) et les lieux du jour de la "
        "carte (trois interventions, dont une en France voisine, et une étape de chantier). "
        "Refusé sur un environnement qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement de véhicules de démonstration (seed_demo_fleet)")
        people = {
            user.username: user
            for user in User.objects.filter(
                username__in=("bureau.demo", "technicien.demo", "technicien2.demo"),
                is_active=True,
            )
        }
        office = people.get("bureau.demo")
        if office is None:
            raise CommandError("Lancez d'abord seed_demo : le compte bureau.demo manque.")
        today = timezone.localdate()
        vehicles = self._vehicles(people, office, today)
        places = self._places(people, office, today)
        step = self._step(people, office, today)
        self.stdout.write(
            f"Géolocalisation fictive prête : {vehicles} véhicule(s) ajouté(s), "
            f"{places} intervention(s) et {step} étape(s) de chantier aujourd'hui."
        )

    def _vehicles(self, people, office, today: date) -> int:
        made = 0
        for demo in VEHICLES:
            if Vehicle.objects.in_fleet().filter(plate=demo.plate).exists():
                continue
            services.create(
                {
                    "name": demo.name,
                    "plate": demo.plate,
                    "driver": people.get(demo.driver),
                    "service_due": _day(today, demo.service),
                    "inspection_due": _day(today, demo.inspection),
                },
                actor=office,
            )
            made += 1
        return made

    def _location(self, street, number, postal_code, city) -> Location:
        building, _ = Building.objects.get_or_create(
            street=street, number=number, postal_code=postal_code, city=city
        )
        location, _ = Location.objects.get_or_create(
            building=building, kind="logement", floor="1", designation="A"
        )
        return location

    def _places(self, people, office, today: date) -> int:
        requester, _ = Requester.objects.get_or_create(name=REQUESTER[0], kind=REQUESTER[1])
        made = 0
        for demo in PLACES:
            worker = people.get(demo.worker)
            if worker is None:
                continue
            location = self._location(demo.street, demo.number, demo.postal_code, demo.city)
            planned = Intervention.objects.filter(
                subject=demo.subject, location=location, appointment_start_date=today
            )
            if planned.exists():
                continue
            with transaction.atomic():
                item = interventions.create_intervention(
                    actor=office,
                    requester=requester,
                    location=location,
                    subject=demo.subject,
                    description=DESCRIPTION,
                )
                interventions.plan_intervention(
                    item,
                    appointment=Appointment(today, today, demo.slot, None, None),
                    workers=[worker],
                    version=item.version,
                    actor=office,
                )
            made += 1
        return made

    def _step(self, people, office, today: date) -> int:
        worker = people.get("technicien2.demo")
        if worker is None:
            return 0
        if Step.objects.filter(worksite__name=WORKSITE, label=STEP, start_date=today).exists():
            return 0
        building = self._location(*STEP_PLACE).building
        requester, _ = Requester.objects.get_or_create(name=REQUESTER[0], kind=REQUESTER[1])
        with transaction.atomic():
            site = Worksite.objects.filter(name=WORKSITE, building=building).first()
            if site is None:
                site = worksites.create_worksite(
                    actor=office,
                    name=WORKSITE,
                    requester=requester,
                    building=building,
                    team=[worker],
                )
            worksites.add_step(
                site, actor=office, label=STEP, start_date=today, end_date=today, team=[worker]
            )
        return 1
