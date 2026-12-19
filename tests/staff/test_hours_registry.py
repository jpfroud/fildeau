"""Registre de la carte « Heures – <mois> » d'un employé (lot F6, T005 ; FR-036) : sans
fournisseur, pas de carte, comme avant le lot ; un seul fournisseur inscrit."""

from django.utils import timezone

from apps.staff import hours


def test_without_provider_there_is_no_card():
    with hours.use():
        assert hours.provider() is hours.EMPTY
        assert hours.month_card(object(), timezone.now()) is None


def test_one_provider_at_a_time():
    saved = hours.provider()
    first, second = object(), object()
    with hours.use():
        assert hours.register(first) is first
        hours.register(second)
        hours.register(second)
        assert hours.provider() is second
    assert hours.provider() is saved
