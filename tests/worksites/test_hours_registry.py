"""Registre des heures d'un chantier (lot F6, T005 ; D-264, research.md R7) : sans
fournisseur, aucune carte, comme avant le lot ; un seul fournisseur inscrit. « Voir les jours »
sous chaque personne (recette R17-1, D-683)."""

from datetime import date

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.worksites import hours

from . import make


def test_without_provider_there_is_no_card():
    with hours.use():
        assert hours.provider() is hours.EMPTY
        assert hours.of(object(), timezone.now()) is None


def test_without_provider_many_sites_have_no_hours():
    """Lot F15 (research.md R2) : la lecture groupée du tableau « Chantiers », sans app des
    heures, ne rend rien ; ses colonnes d'heures restent vides, jamais 0 h."""
    with hours.use():
        assert hours.many([object(), object()], timezone.now()) == {}


def test_one_provider_at_a_time():
    saved = hours.provider()
    first, second = object(), object()
    with hours.use():
        assert hours.register(first) is first
        hours.register(second)
        hours.register(second)
        assert hours.provider() is second
    assert hours.provider() is saved


def test_worksite_hours_default_to_no_people():
    assert hours.WorksiteHours("22 h 30").people == ()


def test_minutes_default_to_none_never_zero():
    """Lot F7 (D-337, revue technique 1.4) : un relevé sans minutes ne vaut jamais 0 h."""
    assert hours.WorksiteHours("22 h 30").minutes is None


class _Days:
    """Une semaine donnée : un jour coupé par une intervention."""

    def of(self, worksite, now):
        return hours.WorksiteHours(
            "14 h 30",
            (("Tom Terrain", "14 h 30"), ("Lou Lavabo", "0 h 30")),
            minutes=870,
            days=(
                (
                    hours.WorkedDay(date(2026, 12, 28), 390, "6 h 30", ("1 h 30 retirée",)),
                    hours.WorkedDay(date(2026, 12, 29), 480, "8 h"),
                ),
                (),
            ),
        )


@pytest.mark.django_db
def test_the_days_of_each_person_are_on_the_sheet_for_the_office_only(
    office, field, bureau, technicien
):
    """R17-1 : le jour, ses heures et ce qui en est retiré ; jamais une page de l'ouvrier."""
    site = make.worksite(bureau, team=[technicien])
    make.step(site, bureau, team=[technicien])
    address = reverse("worksites:detail", args=[site.number])
    with hours.use(_Days()):
        page = office.get(address).content.decode()
        seen_by_the_worker = field.get(address).content.decode()
    assert page.count("Voir les jours") == 1  # Lou n'a pas de jour à montrer
    assert "lundi 28.12" in page and "6 h 30" in page and "1 h 30 retirée" in page
    assert "Voir les jours" not in seen_by_the_worker and "6 h 30" not in seen_by_the_worker
