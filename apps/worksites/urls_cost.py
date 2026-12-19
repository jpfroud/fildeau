"""Onglet « Coût horaire » de Paramètres (spec 020, FR-017, D-334) : /reglages/cout-horaire/.

À part des adresses des chantiers : il appartient à la rubrique « Paramètres », réservée à la
Direction ; son nom ``hourly_cost:settings`` est cité par ``apps/core/sections.py`` seulement
(COST_LINKS de ``tests/test_boundaries.py``)."""

from django.urls import path

from . import views_finance

app_name = "hourly_cost"

urlpatterns = [
    path("", views_finance.cost_settings, name="settings"),
]
