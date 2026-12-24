"""Pièces jointes : servies seulement par ces vues, jamais sous /media/ (FR-027)."""

from django.urls import path

from . import views_attachments

app_name = "attachments"

urlpatterns = [
    path("<int:pk>/", views_attachments.serve, name="serve"),
    path("<int:pk>/voir/", views_attachments.photo_open, name="photo_open"),
    path("<int:pk>/vignette/", views_attachments.thumb, name="thumb"),
    path("<int:pk>/visibilite/", views_attachments.visibility, name="visibility"),
    path("<int:pk>/etiquette/", views_attachments.label, name="label"),
    path("<int:pk>/retirer/", views_attachments.remove, name="remove"),
]
