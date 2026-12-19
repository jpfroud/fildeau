"""Écrans de l'intervenant : son planning, ses interventions et les saisies du terrain.

L2 en lecture (D-031) ; L3 ajoute les saisies sur les mêmes adresses (D-035, contracts/routes.md) ;
F1 termine par un passage signé sur « terminer/ », « fin/ » y renvoie (R11).
"""

from django.urls import path

from . import views_field
from .converters import NUMBER

app_name = "field"

ONE = f"<{NUMBER}:number>/"

urlpatterns = [
    path("", views_field.my_planning, name="planning"),
    path("semaine/", views_field.week, name="week"),
    path(ONE, views_field.detail, name="detail"),
    path(f"{ONE}demarrer/", views_field.start, name="start"),
    path(f"{ONE}heures/", views_field.hours, name="hours"),
    # Chronomètre commun (lot F6, R4) : « Arrêter sans enregistrer », depuis « Terminer ».
    path(f"{ONE}arreter/", views_field.stop, name="stop"),
    path(f"{ONE}heures/<int:pk>/retirer/", views_field.hours_remove, name="hours_remove"),
    path(f"{ONE}materiel/", views_field.material, name="material"),
    path(f"{ONE}materiel/<int:pk>/retirer/", views_field.material_remove, name="material_remove"),
    path(f"{ONE}photos/", views_field.photos, name="photos"),
    path(f"{ONE}photos/<int:pk>/retirer/", views_field.photo_remove, name="photo_remove"),
    path(f"{ONE}compte-rendu/", views_field.report, name="report"),
    path(f"{ONE}fin/", views_field.end, name="end"),
    path(f"{ONE}terminer/", views_field.visit, name="visit"),
    path(f"{ONE}photos/<int:pk>/etiquette/", views_field.photo_label, name="photo_label"),
]
