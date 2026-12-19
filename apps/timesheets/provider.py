"""Ce que l'app des heures rend au planning (lot F6, D-265, D-266) : la garde des semaines
validées et le compteur « Heures du jour », inscrits dans ``apps.interventions.timekeeping``."""

from apps.interventions import timekeeping

from . import guard


class Keeper:
    def check_open(self, worker_ids, days, *, actor=None) -> None:
        guard.check_open(worker_ids, days, actor=actor)

    def home(self, user, now) -> timekeeping.HomeHours:
        return timekeeping.EMPTY.home(user, now)


KEEPER = Keeper()
