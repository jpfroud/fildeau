"""Écrans de l'intervenant : son planning et ses interventions (L2 en lecture, D-031)."""

from django.urls import path

from . import views_field
from .converters import NUMBER

app_name = "field"

urlpatterns = [
    path("", views_field.my_planning, name="planning"),
    path(f"<{NUMBER}:number>/", views_field.detail, name="detail"),
]
