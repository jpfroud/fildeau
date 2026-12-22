"""Compteur « Heures du jour » de l'accueil du téléphone (lot F6, spec 015, FR-007), et carte
« Heures – <mois> » de la fiche d'un employé (s1-14, FR-036).

Les heures comptées depuis le début du jour jusqu'à l'instant : plages de base écoulées,
heures d'intervention hors des heures déjà saisies, heures supplémentaires notées du jour.
Tant que les horaires de l'entreprise ne sont pas saisis, la journée de base vaut 0 : le
compteur montre alors les heures saisies et notées du jour. La tuile mène à « Mes heures ».
"""

from datetime import datetime

from django.urls import reverse
from django.utils import timezone

from apps.interventions.timekeeping import HomeHours
from apps.staff.hours import MonthHours

from . import days, pages, rules


def home_hours(user, now: datetime) -> HomeHours:
    today = timezone.localdate(now)
    sheet = days.read([user], today, today, now=now)
    return HomeHours(rules.hours_text(sheet.day(user.pk, today).total), reverse("timesheets:mine"))


def month_card(person, now: datetime) -> MonthHours | None:
    """Le mois en cours d'une personne suivie ou qui l'a été : heures effectuées et heures en
    plus de la journée de base ; rien pour une personne sans heures."""
    if not days.ever_tracked(person):
        return None
    now = timezone.localtime(now)
    first, last = days.month_bounds(now.date())
    sheet = days.read([person], first, last, now=now)
    month = pages.MonthView(first, rules.totals(sheet.span(person.pk, first, last)))
    return MonthHours(
        title=f"Heures – {month.title.lower()}",
        worked=month.worked,
        extra=month.extra,
        url=reverse("timesheets:person", args=[person.pk]),
    )
