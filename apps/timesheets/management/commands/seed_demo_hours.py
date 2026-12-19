"""Heures fictives pour le poste local et la recette visuelle (lot F6, T041 ; research.md R11).

- Horaires 07:30–12:00 et 13:00–16:30 du lundi au vendredi et canton de Genève, s'ils manquent.
- La semaine du critère SC-001 pour ``technicien.demo``, la dernière semaine finie : journée de
  base le lundi, urgence de jour le mardi (10:00–11:30), urgence de nuit le mercredi
  (20:00–23:00), congé le jeudi et une fermeture fictive le vendredi, à la place du jour férié
  de la semaine du critère (Noël).
- ``technicien2.demo`` à temps partiel, du lundi au jeudi.
- La semaine d'avant, validée pour les deux techniciens, avec un dépannage dont la durée comptée
  (1 h) est dépassée (1 h 30 saisies).
- Une demande de correction en attente.

Par les services, comme à l'écran (journal compris) ; noms, adresses et textes inventés. Les
demandes sont datées de la veille de leurs heures : une saisie n'est jamais avant sa demande.
Refusé sur un environnement qui contient des données réelles, comme ``seed_demo``, qu'il suit.
Relancé, il ne duplique rien.
"""

import uuid
from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.core.guards import refuse_if_protected
from apps.core.working_hours import company_hours, save_working_hours
from apps.directory.models import Building, Location, Requester
from apps.interventions import corrections as intervention_corrections
from apps.interventions import fieldwork, planning, services
from apps.interventions.absences import add_absence
from apps.interventions.appointments import Appointment
from apps.interventions.models import Intervention, Priority
from apps.staff import holidays, schedules
from apps.staff.models import HALF_DAY_FIELDS, Employee

from ... import corrections, weeks

ACCOUNTS = ("direction.demo", "bureau.demo", "technicien.demo", "technicien2.demo")
DESCRIPTION = "Intervention fictive de la démonstration des heures."
WEEKDAY_HOURS = (time(7, 30), time(12), time(13), time(16, 30))
CLOSURE = "Fermeture fictive"
START = date(2022, 3, 1)  # date d'entrée fictive, si la fiche n'en a pas
REQUEST = "Mardi, j'ai terminé à 17 h 30 : merci de vérifier (demande fictive)."
COUNTED_MINUTES = 60


def _at(day: date, hour: int) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(hour)))


class Command(BaseCommand):
    help = (
        "Charge des heures fictives : horaires, semaine du critère, temps partiel, semaine "
        "validée, demande de correction et durée comptée dépassée. Refusé sur un environnement "
        "qui contient des données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement d'heures de démonstration (seed_demo_hours)")
        people = {
            user.username: user
            for user in User.objects.filter(username__in=ACCOUNTS, is_active=True)
        }
        if missing := [name for name in ACCOUNTS if name not in people]:
            raise CommandError(f"Lancez d'abord seed_demo : il manque {', '.join(missing)}.")
        if Intervention.objects.filter(description=DESCRIPTION).exists():
            self.stdout.write("Heures fictives déjà chargées.")
            return
        boss, office = people["direction.demo"], people["bureau.demo"]
        tom, lou = people["technicien.demo"], people["technicien2.demo"]
        week = planning.monday_of(timezone.localdate()) - timedelta(days=7)
        before = week - timedelta(days=7)
        with transaction.atomic():
            self._settings(boss)
            Employee.objects.filter(user__in=[tom, lou], start_date__isnull=True).update(
                start_date=START
            )
            schedules.save_schedule(
                lou,
                valid_from=before,
                values={
                    name: not name.startswith(("fri", "sat", "sun")) for name in HALF_DAY_FIELDS
                },
                actor=boss,
            )
            place = self._place()
            job = self._job(office, place, tom, before + timedelta(days=1), time(14), time(15, 30))
            intervention_corrections.set_counted(
                job, actor=office, version=job.version, minutes=COUNTED_MINUTES
            )
            weeks.validate([tom.pk, lou.pk], before, actor=boss)
            self._job(
                office, place, tom, week + timedelta(days=1), time(10), time(11, 30), urgent=True
            )
            self._job(office, place, tom, week + timedelta(days=2), time(20), time(23), urgent=True)
            add_absence(
                worker=tom,
                start_date=week + timedelta(days=3),
                end_date=week + timedelta(days=3),
                period="journee",
                reason="conge",
                actor=office,
            )
            friday = week + timedelta(days=4)
            holidays.add_closure(start_date=friday, end_date=friday, label=CLOSURE, actor=boss)
            corrections.create(lou, day=week + timedelta(days=1), message=REQUEST)
        self.stdout.write(
            f"Heures fictives prêtes : semaine du {week:%d.%m.%Y} pour {tom.display_name}, "
            f"semaine du {before:%d.%m.%Y} validée, temps partiel de {lou.display_name}."
        )

    @staticmethod
    def _settings(boss) -> None:
        """Horaires et canton, seulement s'ils manquent (rien d'écrasé)."""
        if len(company_hours()) != 7:
            week = [WEEKDAY_HOURS if weekday < 5 else (None,) * 4 for weekday in range(7)]
            save_working_hours({"week": week, "absences_tracked": True}, actor=boss)
        if not holidays.current_settings().canton:
            holidays.save_settings(canton="GE", observed=[], actor=boss)

    @staticmethod
    def _place() -> tuple[Requester, Location]:
        requester, _ = Requester.objects.get_or_create(name="Régie Heures Fictive", kind="regie")
        building, _ = Building.objects.get_or_create(
            street="Rue des Heures Fictives", number="2", postal_code="1000", city="Exempleville"
        )
        location, _ = Location.objects.get_or_create(
            building=building, kind="logement", floor="2", designation="B"
        )
        return requester, location

    @staticmethod
    def _job(office, place, worker, day: date, start: time, end: time, *, urgent=False):
        """Une intervention fictive faite ce jour-là, avec ses heures saisies par l'intervenant."""
        requester, location = place
        item = services.create_intervention(
            actor=office,
            requester=requester,
            location=location,
            description=DESCRIPTION,
            priority=Priority.URGENT if urgent else Priority.NORMAL,
        )
        # Démonstration : la demande est reçue la veille, pour que ses heures soient admises.
        Intervention.objects.filter(pk=item.pk).update(created_at=_at(day - timedelta(days=1), 9))
        item.refresh_from_db()
        services.plan_intervention(
            item,
            appointment=Appointment(day, day, "heure", start, end),
            workers=[worker],
            version=item.version,
            actor=office,
        )
        fieldwork.record_hours(
            item,
            actor=worker,
            token=uuid.uuid4(),
            day=day,
            workers=[worker],
            start_time=start,
            end_time=end,
        )
        item.refresh_from_db()
        return item
