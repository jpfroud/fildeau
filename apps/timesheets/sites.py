"""Heures d'un chantier jusqu'à maintenant (lot F6, spec 015, US7, FR-032, D-264, research.md R7).

1. Étapes gardées du chantier et leurs équipes (une requête). Jours qu'elles occupent (D-271 :
   jours d'ouverture moins jours fermés), de leur début au plus petit de leur fin et
   d'aujourd'hui ; pour un chantier annulé, avant le jour de son annulation.
2. Pour chaque personne et chaque jour, ses chantiers de ce jour : celui-ci, plus les étapes
   gardées d'autres chantiers non annulés ce jour-là qui l'ont dans leur équipe (une requête sur
   la période).
3. Ses journées comptées (``days.read``, lecture groupée) ; un jour d'une semaine validée se lit
   dans son relevé. Part du jour = max(0, base écoulée − pendant les plages) ÷ nombre de ses
   chantiers ce jour-là.
4. Plus les heures supplémentaires gardées notées pour ce chantier. Le total n'est pas plafonné
   à 16 h par jour : il additionne des parts de journées et des heures notées.

Inscrit au démarrage dans ``apps.worksites.hours`` : le panneau du bureau seul le montre
(D-221), jamais une page du terrain. Lectures en nombre fixe, quels que soient le nombre
d'étapes, de personnes et de jours.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from fractions import Fraction

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from apps.interventions import planning
from apps.worksites.hours import WorksiteHours
from apps.worksites.models import Step

from . import days, rules
from .models import Overtime

TeamDay = tuple[int, date]  # (personne, jour)


def _cancel_day(cancelled_at: datetime | None) -> date | None:
    """Jour de l'annulation : le chantier compte jusqu'à la veille."""
    return timezone.localdate(cancelled_at) if cancelled_at else None


def _rounded(value: Fraction) -> int:
    """Minutes entières, la demi-minute arrondie vers le haut (valeurs jamais négatives)."""
    return int(value + Fraction(1, 2))


def _team_days(worksite, today: date):
    """Les (personne, jour) où une étape gardée de ce chantier compte la personne, la période
    qu'ils couvrent et ses jours d'ouverture (lus une fois)."""
    rows = list(
        Step.team.through.objects.filter(
            step__worksite=worksite, step__removed_at__isnull=True, step__start_date__lte=today
        ).values_list("step__start_date", "step__end_date", "user_id")
    )
    if not rows:
        return set(), None
    last = min(max(end for _start, end, _user in rows), today)
    cancelled = _cancel_day(worksite.cancelled_at)
    if cancelled is not None:
        last = min(last, cancelled - timedelta(days=1))
    first = min(start for start, _end, _user in rows)
    if first > last:
        return set(), None
    opened = planning.open_days(first, last)
    found = {
        (user_id, day)
        for start, end, user_id in rows
        for day in planning.site_days(start, min(end, last), opened)
    }
    return found, (first, last, opened)


def _other_sites(worksite, team_days: set[TeamDay], period) -> dict[TeamDay, set[int]]:
    """Pour chaque (personne, jour) de ce chantier : ses autres chantiers non annulés ce jour-là
    dont une étape gardée la compte (D-271)."""
    first, last, opened = period
    rows = (
        Step.team.through.objects.filter(
            user_id__in={user_id for user_id, _day in team_days},
            step__removed_at__isnull=True,
            step__start_date__lte=last,
            step__end_date__gte=first,
        )
        .exclude(step__worksite=worksite)
        .values_list(
            "step__worksite_id",
            "step__start_date",
            "step__end_date",
            "user_id",
            "step__worksite__cancelled_at",
        )
    )
    found: dict[TeamDay, set[int]] = defaultdict(set)
    for site_id, start, end, user_id, cancelled_at in rows:
        stop = _cancel_day(cancelled_at)
        for day in planning.site_days(max(start, first), min(end, last), opened):
            if (user_id, day) in team_days and (stop is None or day < stop):
                found[user_id, day].add(site_id)
    return found


def worksite_hours(worksite, now: datetime) -> WorksiteHours:
    """Total des heures de ce chantier jusqu'à ``now`` et la part de chaque personne."""
    now = timezone.localtime(now)
    team_days, period = _team_days(worksite, now.date())
    noted = dict(
        Overtime.objects.filter(worksite=worksite, removed_at__isnull=True)
        .values("worker_id")
        .annotate(noted=Sum("minutes"))
        .values_list("worker_id", "noted")
    )
    team = {user_id for user_id, _day in team_days}
    people = {user.pk: user for user in get_user_model().objects.filter(pk__in=team | set(noted))}
    shares: dict[int, Fraction] = defaultdict(Fraction)
    if team_days:
        others = _other_sites(worksite, team_days, period)
        first, last, _opened = period
        sheet = days.read([people[pk] for pk in team], first, last, now=now)
        for user_id, day in team_days:
            counted = sheet.day(user_id, day)
            worked = max(0, counted.base - counted.inside)
            if worked:
                shares[user_id] += Fraction(worked, 1 + len(others[user_id, day]))
    for user_id, minutes in noted.items():
        shares[user_id] += minutes
    lines = sorted(
        (planning.name_order(people[pk]), people[pk].display_name, _rounded(share))
        for pk, share in shares.items()
    )
    total = _rounded(sum(shares.values(), Fraction()))
    return WorksiteHours(
        total=rules.hours_text(total),
        people=tuple((name, rules.hours_text(minutes)) for _key, name, minutes in lines if minutes),
        # Le même total en minutes (lot F7, D-337) : budget d'heures et rentabilité.
        minutes=total,
    )


class SiteHours:
    """Fournisseur inscrit dans ``apps.worksites.hours`` (D-265)."""

    def of(self, worksite, now: datetime) -> WorksiteHours:
        return worksite_hours(worksite, now)


PROVIDER = SiteHours()
