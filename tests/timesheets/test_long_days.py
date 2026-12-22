"""Horaires d'une faute de frappe, enregistrés avant qu'ils soient refusés (recette R57-2, D-714).

« 23:59 » au lieu de « 16:30 » : la journée compte 16 h au plus, et la base des heures
supplémentaires s'arrête au même endroit. Aucune page ne montre d'heures négatives, semaine validée
par la version d'avant comprise. Données fictives.
"""

import html
import re
from datetime import time

import pytest

from apps.timesheets import weeks
from apps.timesheets.models import WeekValidation

from .conftest import AFTER_WEEK, WEEK, set_company_hours

ABSURD = (time(0), time(12), time(13), time(23, 59))
BASE = 12 * 60 + 10 * 60 + 59
QUERY = {"semaine": f"{WEEK:%Y-%m-%d}"}


def _page(response) -> str:
    assert response.status_code == 200
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def _pages(login_client, direction, worker) -> list[str]:
    """Les heures vues par la Direction (tous, une personne, sa fiche) et par la personne."""
    boss, field = login_client(direction), login_client(worker)
    return [
        _page(boss.get("/heures/", QUERY)),
        _page(boss.get(f"/heures/{worker.pk}/", QUERY)),
        _page(boss.get(f"/employes/{worker.pk}/")),
        _page(field.get("/profil/heures/", QUERY)),
    ]


@pytest.mark.parametrize("validated", [False, True])
def test_absurd_hours_never_show_negative_overtime(
    clock, login_client, direction, worker, validated
):
    set_company_hours(ABSURD)
    if validated:
        weeks.validate([worker.pk], WEEK, actor=direction, now=AFTER_WEEK)
        kept = WeekValidation.objects.get(worker=worker, monday=WEEK)
        for entry in kept.snapshot["days"]:
            if entry["base"]:
                entry["base"] = BASE  # écrit par la version d'avant
        kept.save(update_fields=["snapshot"])
    pages = _pages(login_client, direction, worker)
    for page in pages:
        assert not re.search(r"[-−] ?\d+ (h|min)\b", page)
    # Quatre jours ouverts (Noël est férié) à 16 h : rien en plus, le surplus se lit.
    assert "64 h" in pages[0] and "64 h" in pages[1]
    assert "Au-delà de 16 h, non compté" in pages[1]
