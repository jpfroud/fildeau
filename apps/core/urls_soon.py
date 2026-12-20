"""Rubriques du menu final dont la fonction arrive avec un lot suivant (D-144).

Chaque adresse est celle que la rubrique gardera : son lot remplace la vue, pas le lien.
"""

from django.urls import path

from . import views

app_name = "soon"

# La géolocalisation a sa rubrique depuis le lot F12 (spec 019), à la même adresse.
urlpatterns = [
    path("tableaux/", views.coming_soon_office, {"slug": "tableaux"}, name="tableaux"),
]
