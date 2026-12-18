"""Rubriques du menu final dont la fonction arrive avec un lot suivant (D-144).

Chaque adresse est celle que la rubrique gardera : son lot remplace la vue, pas le lien.
"""

from django.urls import path

from . import views

app_name = "soon"

urlpatterns = [
    path("chantiers/", views.coming_soon, {"slug": "chantiers"}, name="chantiers"),
    path("discussions/", views.coming_soon, {"slug": "discussions"}, name="discussions"),
    path("notifications/", views.coming_soon, {"slug": "notifications"}, name="notifications"),
    path("heures/", views.coming_soon_office, {"slug": "heures"}, name="heures"),
    path(
        "geolocalisation/",
        views.coming_soon_office,
        {"slug": "geolocalisation"},
        name="geolocalisation",
    ),
    path("tableaux/", views.coming_soon_office, {"slug": "tableaux"}, name="tableaux"),
]
