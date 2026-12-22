"""Onglet « Étapes des chantiers » de Paramètres (lot L5, rang 10, D-485) :
/reglages/etapes-des-chantiers/.

À part des adresses des chantiers, comme le coût horaire : il appartient à la rubrique
« Paramètres » ; son nom ``usual_steps:settings`` est cité par ``apps/core/sections.py``
seulement (USUAL_STEPS_LINKS de ``tests/test_boundaries.py``)."""

from django.urls import path

from . import views

app_name = "usual_steps"

urlpatterns = [
    path("", views.usual_steps_settings, name="settings"),
]
