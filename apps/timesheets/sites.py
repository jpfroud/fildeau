"""Heures des chantiers jusqu'à maintenant (lot F6, spec 015, US7, FR-032, D-264, research.md R7 ;
lecture groupée du lot F15, research.md R2).

``SiteHours.many`` porte seule la règle, pour un ou plusieurs chantiers à la fois :

1. Étapes gardées des chantiers et leurs équipes (une requête). Jours qu'elles occupent (D-271 :
   jours d'ouverture moins jours fermés), de leur début au plus petit de leur dernier jour et
   d'aujourd'hui ; une étape terminée plus tôt ne compte plus de jour après celui où elle a été
   terminée (``models.step_last_day``, D-672) ; pour un chantier annulé, avant le jour de son
   annulation.
2. Pour chaque personne et chaque jour, ses chantiers de ce jour : les étapes gardées de
   chantiers non annulés ce jour-là qui l'ont dans leur équipe (une requête sur la période).
3. Ses journées comptées (``days.read``, lecture groupée) ; un jour d'une semaine validée se lit
   dans son relevé. Journée à répartir = max(0, base écoulée − pendant les plages), entre ses
   chantiers de ce jour au prorata de ses plages libres couvertes par le moment de leurs étapes
   (spec 024, D-498, ``_part``) ; « Toute la journée » partout : à parts égales.
4. Plus les heures supplémentaires gardées notées pour ce chantier. Le total n'est pas plafonné
   à 16 h par jour : il additionne des parts de journées et des heures notées.
5. Les personnes sans date d'entrée dont un jour prévu tombe avant la création de leur compte :
   ce jour ne compte pas, et le relevé le dit (``left_out``, D-675).
6. Chaque jour compté se lit avec ce qui l'explique (``_Share``, « Voir les jours », R17-1, D-683) :
   l'arrondi se fait sur la suite des jours, ils font donc exactement le total de la personne.
   ``worker_days`` donne les mêmes parts pour la semaine d'une personne.

Partage d'une journée d'équipe entre chantiers (D-271), par exemple :

                    lundi            mardi            mercredi
    Villa           Tom ½            Tom 1            Tom 1
    Atelier         Tom ½, Lou 1

  Lundi, Tom compte dans deux chantiers : 8 h ÷ 2 = 4 h pour chacun ; Lou, dans l'atelier
  seul, y compte ses 8 h. Villa : 4 h + 8 h + 8 h = 20 h ; atelier : 4 h + 8 h = 12 h.

Inscrit au démarrage dans ``apps.worksites.hours`` : le panneau du bureau et le tableau
« Chantiers » seuls le montrent (D-221), jamais une page du terrain. Lectures en nombre fixe,
quels que soient le nombre de chantiers, d'étapes, de personnes et de jours.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from fractions import Fraction
from itertools import pairwise

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from apps.interventions import planning
from apps.interventions.appointments import StepMoment
from apps.worksites.hours import LeftOut, WorkedDay, WorksiteHours
from apps.worksites.models import Step, Worksite, step_last_day

from . import days, rules
from .models import Overtime

TeamDay = tuple[int, date]  # (personne, jour)
Period = tuple[date, date]


def _cancel_day(cancelled_at: datetime | None) -> date | None:
    """Jour de l'annulation : le chantier compte jusqu'à la veille."""
    return timezone.localdate(cancelled_at) if cancelled_at else None


def _rounded(value: Fraction) -> int:
    """Minutes entières, la demi-minute arrondie vers le haut (valeurs jamais négatives)."""
    return int(value + Fraction(1, 2))


def _between(opened: list[date], start: date, end: date) -> list[date]:
    """Jours ouvrés lus, de ``start`` à ``end`` inclus (comme ``planning.site_days``)."""
    return opened[bisect_left(opened, start) : bisect_right(opened, end)]


def _periods(steps: dict[int, list], by_id: dict, today: date) -> dict[int, Period]:
    """Période comptée de chaque chantier : de sa première étape commencée au plus petit de la
    fin de ses étapes et d'aujourd'hui, avant le jour de son annulation."""
    found = {}
    for site_id, rows in steps.items():
        last = min(max(end for _start, end, _user in rows), today)
        cancelled = _cancel_day(by_id[site_id].cancelled_at)
        if cancelled is not None:
            last = min(last, cancelled - timedelta(days=1))
        first = min(start for start, _end, _user in rows)
        if first <= last:
            found[site_id] = (first, last)
    return found


def _team_days(**lookup):
    """Membres des équipes des étapes gardées, avec le dernier jour qui compte de chacune
    (``until`` : ``Step.last_day``, D-672)."""
    links = Step.team.through.objects.annotate(until=step_last_day("step__"))
    return links.filter(step__removed_at__isnull=True, **lookup)


def _sharing(people: set[int], first: date, last: date, opened) -> dict[TeamDay, dict[int, list]]:
    """Pour chaque (personne, jour) : ses chantiers non annulés ce jour-là dont une étape gardée
    la compte (D-271), chacun une fois, avec le moment de chacune de ces étapes (spec 024)."""
    rows = _team_days(user_id__in=people, step__start_date__lte=last, until__gte=first).values_list(
        "step__worksite_id",
        "step__start_date",
        "until",
        "user_id",
        "step__worksite__cancelled_at",
        "step__slot",
        "step__start_time",
        "step__end_time",
    )
    found: dict[TeamDay, dict[int, list]] = defaultdict(dict)
    for site_id, start, end, user_id, cancelled_at, *moment in rows:
        stop = _cancel_day(cancelled_at)
        for day in _between(opened, max(start, first), min(end, last)):
            if stop is None or day < stop:
                found[user_id, day].setdefault(site_id, []).append(StepMoment(*moment))
    return found


def _part(worked: int, site_id: int, sites: dict[int, list], free, day_hours) -> Fraction:
    """Part d'un chantier dans la journée comptée d'une personne (spec 024, D-498, R8).

    La journée se répartit au prorata de ses plages libres (``DayCount.free``), découpées aux
    bornes des fenêtres des moments : chaque morceau va, à parts égales, aux chantiers dont une
    étape le couvre ; un morceau qu'aucun moment ne couvre ne va à aucun chantier ; les durées
    sans heure réduisent chaque morceau au prorata. Sans plage libre : parts égales. Par
    exemple, de 7:30 à 12:00 et de 13:00 à 16:30, l'atelier le matin, la villa l'après-midi ::

        libre      7:30 ───── 12:00   13:00 ───── 16:30
        atelier    ███████████████                          4 h 30 des 8 h
        villa                         ███████████████       3 h 30 des 8 h

    « Toute la journée » couvre tout : chacun de ses k chantiers reçoit la journée ÷ k (RV7).
    Les horaires sont ceux que la feuille a déjà lus (RV8) : aucune lecture de plus.
    """
    windows = {
        site: [moment.window(day_hours) for moment in moments] for site, moments in sites.items()
    }
    windows.setdefault(site_id, [StepMoment().window(day_hours)])
    if not free:
        return Fraction(worked, len(windows))
    edges = sorted({edge for spans in windows.values() for span in spans for edge in span})
    mine = Fraction(0)
    for start, end in free:
        cuts = [start, *(edge for edge in edges if start < edge < end), end]
        for low, high in pairwise(cuts):
            covering = [
                site
                for site, spans in windows.items()
                if any(first <= low and high <= last for first, last in spans)
            ]
            if site_id in covering:
                mine += Fraction(high - low, len(covering))
    return worked * mine / sum(end - start for start, end in free)


@dataclass(frozen=True)
class _Share:
    """Part d'un chantier dans la journée d'une personne : ses minutes exactes, ce que les
    interventions lui ont retiré, les chantiers du jour, le moment de ses étapes ce jour-là, et
    les heures supplémentaires notées pour lui."""

    worked: Fraction = Fraction(0)
    removed: Fraction = Fraction(0)
    sites: int = 1
    moments: tuple[str, ...] = ()
    noted: int = 0

    @property
    def minutes(self) -> Fraction:
        return self.worked + self.noted

    def notes(self, *, today: bool) -> tuple[str, ...]:
        """Ce qui explique ce compte, du plus général au plus précis."""
        found = list(self.moments)
        if self.sites > 1:
            found.append(f"journée partagée entre {self.sites} chantiers")
        if removed := _rounded(self.removed):
            found.append(f"{rules.hours_text(removed)} d'intervention retirée")
        if self.noted:
            found.append(f"dont {rules.hours_text(self.noted)} en plus")
        if today:
            found.append("jusqu'à maintenant")
        return tuple(found)


def _share(counted: rules.DayCount, site_id: int, sites: dict[int, list], day_hours):
    """La part d'un chantier dans une journée comptée ; None sans journée de base, ou si l'étape ne
    couvre aucune de ses heures. Retiré par les interventions : ce qu'elle aurait eu sans elles."""
    if not counted.base:
        return None
    live = counted.live or counted
    whole = _part(counted.base, site_id, sites, live.ranges, day_hours)
    left = max(0, counted.base - counted.inside)
    worked = _part(left, site_id, sites, live.free, day_hours) if left else Fraction(0)
    if not whole and not worked:
        return None
    moments = {moment.in_a_sentence for moment in sites.get(site_id, ()) if not moment.all_day}
    return _Share(worked, max(Fraction(0), whole - worked), max(1, len(sites)), (*sorted(moments),))


@dataclass(frozen=True)
class SiteDay:
    """Un chantier dans la journée d'une personne : son nom, sa page, les heures qui lui
    reviennent et ce qui les explique (les mots de « Voir les jours »)."""

    number: str
    name: str
    url: str
    minutes: int
    text: str
    notes: tuple[str, ...]


def worker_days(worker, first: date, last: date, *, now=None, sheet=None) -> dict:
    """Chantiers de chaque journée d'une personne, du ``first`` au ``last`` et jusqu'à maintenant,
    par jour : ``{jour: (SiteDay, …)}``, un jour sans chantier compté absent (R17-1, D-683). Le
    calcul de la fiche d'un chantier (``_share``) ; les heures supplémentaires notées pour un
    chantier se lisent déjà dans la journée (``DayCount.items``) et ne sont pas reprises ici.
    ``sheet`` : la feuille de ces jours, si la page l'a déjà lue (``days.read``)."""
    now = timezone.localtime(now or timezone.now())
    last = min(last, now.date())
    if first > last:
        return {}
    sharing = _sharing({worker.pk}, first, last, sorted(planning.open_days(first, last)))
    if not sharing:
        return {}
    sheet = sheet or days.read([worker], first, last, now=now)
    names = Worksite.objects.in_bulk({site_id for found in sharing.values() for site_id in found})
    result = {}
    for (user_id, day), sites in sorted(sharing.items(), key=lambda item: item[0][1]):
        counted = sheet.day(user_id, day)
        lines = []
        for site_id in sorted(sites, key=lambda pk: (names[pk].name.casefold(), pk)):
            share = _share(counted, site_id, sites, sheet.hours.get(day.weekday()))
            if share is None:
                continue
            minutes = _rounded(share.minutes)
            lines.append(
                SiteDay(
                    number=names[site_id].number,
                    name=names[site_id].name,
                    url=reverse("worksites:detail", args=[names[site_id].number]),
                    minutes=minutes,
                    text=rules.hours_text(minutes),
                    notes=share.notes(today=day == now.date()),
                )
            )
        if lines:
            result[day] = tuple(lines)
    return result


class SiteHours:
    """Fournisseur inscrit dans ``apps.worksites.hours`` (D-265)."""

    def of(self, worksite, now: datetime) -> WorksiteHours:
        """Total des heures de ce chantier jusqu'à ``now`` et la part de chaque personne."""
        return self.many([worksite], now)[worksite.pk]

    def many(self, worksites, now: datetime) -> dict[int, WorksiteHours]:
        """Heures de chaque chantier jusqu'à ``now``, par son identifiant."""
        by_id = {worksite.pk: worksite for worksite in worksites}
        if not by_id:
            return {}
        now = timezone.localtime(now)
        steps: dict[int, list] = defaultdict(list)
        for site_id, start, end, user_id in _team_days(
            step__worksite_id__in=by_id, step__start_date__lte=now.date()
        ).values_list("step__worksite_id", "step__start_date", "until", "user_id"):
            steps[site_id].append((start, end, user_id))
        periods = _periods(steps, by_id, now.date())
        team_days: dict[int, set[TeamDay]] = {}
        if periods:
            opened = sorted(
                planning.open_days(
                    min(first for first, _last in periods.values()),
                    max(last for _first, last in periods.values()),
                )
            )
            for site_id, (_first, last) in periods.items():
                team_days[site_id] = {
                    (user_id, day)
                    for start, end, user_id in steps[site_id]
                    for day in _between(opened, start, min(end, last))
                }
        noted = list(
            Overtime.objects.filter(worksite_id__in=by_id, removed_at__isnull=True)
            .values("worksite_id", "worker_id", "day")
            .annotate(noted=Sum("minutes"))
            .values_list("worksite_id", "worker_id", "day", "noted")
        )
        team = {user_id for found in team_days.values() for user_id, _day in found}
        every = {user_id for _site, user_id, _day, _minutes in noted}
        people = {user.pk: user for user in get_user_model().objects.filter(pk__in=team | every)}
        # Par chantier, puis par personne : ce que chaque jour lui donne.
        shares: dict[int, dict[int, dict[date, _Share]]] = {
            site_id: defaultdict(dict) for site_id in by_id
        }
        left_out: dict[int, dict[int, date]] = defaultdict(dict)
        counted_days = [day for found in team_days.values() for _user_id, day in found]
        if counted_days:
            first, last = min(counted_days), max(counted_days)
            sharing = _sharing(team, first, last, opened)
            sheet = days.read([people[pk] for pk in team], first, last, now=now)
            for site_id, found in team_days.items():
                for user_id, day in found:
                    counted = sheet.day(user_id, day)
                    hours = sheet.hours.get(day.weekday())
                    share = _share(counted, site_id, sharing[user_id, day], hours)
                    if share is not None:
                        shares[site_id][user_id][day] = share
                    if counted.base:
                        continue
                    employed = sheet.employments[user_id]
                    before = day < employed.first and not employed.dated
                    if before and days.counts(people[user_id], employed, day):
                        left_out[site_id][user_id] = employed.first
        for site_id, user_id, day, minutes in noted:
            found = shares[site_id][user_id]
            found[day] = replace(found.get(day, _Share()), noted=minutes)
        return {
            site_id: _hours(shares[site_id], people, left_out.get(site_id, {}), today=now.date())
            for site_id in by_id
        }


def _worked_days(found: dict[date, _Share], today: date) -> tuple[WorkedDay, ...]:
    """Les jours d'une personne, dans l'ordre. Chacun prend la suite de l'arrondi du précédent :
    ensemble, ils font exactement ses heures."""
    lines, exact, told = [], Fraction(0), 0
    for day, share in sorted(found.items()):
        exact += share.minutes
        minutes = _rounded(exact) - told
        told += minutes
        text = rules.hours_text(minutes)
        lines.append(WorkedDay(day, minutes, text, share.notes(today=day == today)))
    return tuple(lines)


def _hours(shares: dict, people: dict, left_out: dict, *, today: date) -> WorksiteHours:
    worked = {
        pk: sum((share.minutes for share in found.values()), Fraction())
        for pk, found in shares.items()
    }
    order = sorted(
        (pk for pk, minutes in worked.items() if _rounded(minutes)),
        key=lambda pk: (planning.name_order(people[pk]), people[pk].display_name),
    )
    total = _rounded(sum(worked.values(), Fraction()))
    return WorksiteHours(
        total=rules.hours_text(total),
        people=tuple(
            (people[pk].display_name, rules.hours_text(_rounded(worked[pk]))) for pk in order
        ),
        days=tuple(_worked_days(shares[pk], today) for pk in order),
        # Le même total en minutes (lot F7, D-337) : budget d'heures et rentabilité.
        minutes=total,
        left_out=tuple(
            LeftOut(people[pk].display_name, left_out[pk], reverse("staff:edit", args=[pk]))
            for pk in sorted(left_out, key=lambda pk: planning.name_order(people[pk]))
        ),
    )


PROVIDER = SiteHours()
