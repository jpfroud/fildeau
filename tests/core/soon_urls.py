"""Adresses des essais de la page « bientôt » (D-144) : le site, plus une rubrique d'essai.

Depuis le lot F15 (spec 021), chaque rubrique du menu final a sa page ; la page « bientôt » reste
prête pour une rubrique à venir, et ses essais la servent ici, à une adresse d'essai.
"""

from django.urls import include, path

from apps.core import views

urlpatterns = [
    path("essai-bientot/", views.coming_soon_office, {"slug": "essai"}, name="essai_bientot"),
    path("", include("config.urls")),
]
