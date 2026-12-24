"""Ce que l'app des heures rend aux apps du dessous (lot F6, D-265, D-266) : au planning, la
garde des semaines validées, l'annonce des heures changées par le bureau (D-543) et le compteur
« Heures du jour » (``apps.interventions.timekeeping``) ; aux employés, la carte du mois
(``apps.staff.hours``)."""

from apps.interventions import timekeeping

from . import guard, home, notify
from .models import Overtime


class Keeper:
    def check_open(self, worker_ids, days, *, actor=None) -> None:
        guard.check_open(worker_ids, days, actor=actor)

    def changed(self, worker_id, days, what, *, actor) -> None:
        notify.hours_changed(worker_id, days, what, actor=actor)

    def noted(self, worker_ids, day) -> set[int]:
        rows = Overtime.objects.filter(worker__in=worker_ids, day=day, removed_at__isnull=True)
        return set(rows.values_list("worker_id", flat=True))

    def home(self, user, now) -> timekeeping.HomeHours:
        return home.home_hours(user, now)


KEEPER = Keeper()


class Cards:
    def month_card(self, person, now):
        return home.month_card(person, now)


CARDS = Cards()
