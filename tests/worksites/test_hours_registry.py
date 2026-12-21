"""Registre des heures d'un chantier (lot F6, T005 ; D-264, research.md R7) : sans
fournisseur, aucune carte, comme avant le lot ; un seul fournisseur inscrit."""

from django.utils import timezone

from apps.worksites import hours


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
