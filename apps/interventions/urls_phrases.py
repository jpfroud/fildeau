"""Phrases types (F1, contracts/routes.md) : sous « /reglages/phrases-types/ », Direction seule."""

from django.urls import path

from . import views_phrases

app_name = "phrases"

urlpatterns = [
    path("", views_phrases.phrase_list, name="list"),
    path("<int:pk>/", views_phrases.phrase_update, name="update"),
    path("<int:pk>/deplacer/", views_phrases.phrase_move, name="move"),
    path("<int:pk>/desactiver/", views_phrases.phrase_deactivate, name="deactivate"),
    path("<int:pk>/reactiver/", views_phrases.phrase_reactivate, name="reactivate"),
]
