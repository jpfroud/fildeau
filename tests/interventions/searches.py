"""Chercher des interventions comme le bureau : le groupe de la recherche générale et « Suivi »,
qui doivent dire la même chose (recette du 22.12.2026, D-793 à D-795). Données fictives."""

import re
from datetime import UTC, date, datetime

from django.urls import reverse

from apps.core import search
from apps.directory.models import Occupancy
from apps.interventions.models import Intervention
from tests import factories

SUIVI = reverse("billing:tracking")
NUMBER = re.compile(r"\b(\d{4}-\d{4,}) · ")
ROW_NUMBER = re.compile(r'<td class="number">.*?<a href="[^"]+">(\d{4}-\d{4,})</a>', re.S)


def group(user, text) -> list[str]:
    """Les numéros du groupe « Interventions » de la recherche générale, dans son ordre."""
    found = dict(search.providers())["interventions"].search(user, text)
    return [NUMBER.match(hit.title)[1] for hit in found.hits] if found else []


def tracking(client, text, **filters) -> list[str]:
    """Ceux de « Suivi », dans tous les états."""
    page = client.get(SUIVI, {"etat": "toutes", "q": text, **filters}).content.decode()
    return ROW_NUMBER.findall(page)


def done(bureau, location, day: date, **extra) -> Intervention:
    """Un travail terminé, reçu et fait ce jour-là."""
    intervention = factories.intervention(bureau, location_=location, **extra)
    moment = datetime(day.year, day.month, day.day, 9, tzinfo=UTC)
    Intervention.objects.filter(pk=intervention.pk).update(created_at=moment, status="terminee")
    return intervention


def lives(person, location, start, end=None) -> None:
    Occupancy.objects.create(person=person, location=location, start_date=start, end_date=end)
