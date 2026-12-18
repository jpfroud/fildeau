"""Employés fictifs pour le poste local et la recette visuelle (lot F4, T022).

Complète les fiches des comptes de ``seed_demo`` (fonction, téléphone et date d'entrée
inventés), leur droit annuel de l'année, une demande en attente et un congé accepté.
Refusé sur un environnement qui contient des données réelles, comme ``seed_demo``, qu'il suit.
Relancé, il ne duplique rien.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.core.guards import refuse_if_protected

from ... import leave
from ...employees import save_employee
from ...models import LeaveEntitlement, LeaveRequest

# Fiches fictives : fonctions et numéros inventés (plage 000, jamais attribuée).
CARDS = {
    "direction.demo": ("Direction", "000 000 00 01", date(2015, 1, 5), 100),
    "bureau.demo": ("Secrétariat", "000 000 00 02", date(2019, 9, 2), 80),
    "technicien.demo": ("Monteur sanitaire", "000 000 00 03", date(2022, 3, 1), 100),
    "technicien2.demo": ("Apprenti sanitaire", "000 000 00 04", date(2024, 8, 12), 100),
}
DAYS = Decimal("25")
NOTE = "Demande fictive de démonstration."


def _weekday(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


class Command(BaseCommand):
    help = (
        "Complète les fiches des comptes fictifs (seed_demo) : fonction, droit annuel, une "
        "demande en attente et un congé accepté. Refusé sur un environnement qui contient des "
        "données réelles."
    )

    def handle(self, *args, **options):
        refuse_if_protected("le chargement d'employés de démonstration (seed_demo_staff)")
        boss = User.objects.filter(username="direction.demo", is_active=True).first()
        if boss is None:
            raise CommandError("Lancez d'abord seed_demo : le compte direction.demo manque.")
        today = timezone.localdate()
        with transaction.atomic():
            people = {user.username: user for user in User.objects.filter(username__in=CARDS)}
            for username, (job, phone, start, rate) in CARDS.items():
                if user := people.get(username):
                    values = {"job_title": job, "work_phone": phone, "start_date": start}
                    save_employee(user, values | {"activity_rate": rate}, actor=boss)
                    LeaveEntitlement.objects.get_or_create(
                        employee=user, year=today.year, defaults={"days": DAYS, "updated_by": boss}
                    )
            self._leaves(people, boss, today)
        self.stdout.write("Employés fictifs prêts : " + ", ".join(sorted(people)))

    def _leaves(self, people, boss, today: date) -> None:
        """Une demande en attente (dans trois semaines) et un congé accepté aujourd'hui."""
        if LeaveRequest.objects.filter(note=NOTE).exists():
            return
        if worker := people.get("technicien.demo"):
            first = _weekday(today + timedelta(days=21))
            leave.request_leave(
                {
                    "kind": "vacances",
                    "start_date": first,
                    "end_date": first + timedelta(days=4),
                    "period": "journee",
                    "note": NOTE,
                },
                actor=worker,
            )
        if office := people.get("bureau.demo"):
            leave.add_leave(
                office,
                {
                    "kind": "vacances",
                    "start_date": today,
                    "end_date": today,
                    "period": "journee",
                    "note": NOTE,
                },
                actor=boss,
            )
