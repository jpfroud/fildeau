"""Adresses de la rubrique « Documents » (lot F8 ; contracts/routes.md)."""

from django.urls import path

from . import views

app_name = "documents"

urlpatterns = [
    path("", views.documents, name="list"),
    path("ajouter/", views.add, name="add"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/fichier/", views.file, name="file"),
    path("<int:pk>/modifier/", views.edit, name="edit"),
    path("<int:pk>/retirer/", views.remove, name="remove"),
]
