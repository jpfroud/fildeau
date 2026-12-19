"""Adresses des entretiens périodiques (contracts/routes.md), sous ``entretiens/``."""

from django.urls import path

from . import views

app_name = "maintenance"

urlpatterns = [
    path("", views.rule_list, name="list"),
    path("nouveau/", views.create, name="create"),
    path("apercu/", views.preview, name="preview"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/modifier/", views.edit, name="edit"),
    path("<int:pk>/suspendre/", views.suspend, name="suspend"),
    path("<int:pk>/reprendre/", views.resume, name="resume"),
    path("<int:pk>/arreter/", views.stop, name="stop"),
]
