"""Adresses de la rubrique « Documents » (lot F8 ; contracts/routes.md)."""

from django.urls import path

from . import views, views_suggest

app_name = "documents"

urlpatterns = [
    path("", views.documents, name="list"),
    path("ajouter/", views.add, name="add"),
    # « Rattaché à » en tapant (D-692) : propositions, puis ligne choisie.
    path("rattacher/", views_suggest.suggest, name="suggest"),
    path("rattacher/choix/", views_suggest.choose, name="choose"),
    # Toucher une rangée ouvre le fichier, une adresse par sorte (R52-5, D-696).
    path("pieces-jointes/<int:pk>/", views.attachment, name="attachment"),
    path("chantiers/<int:pk>/", views.worksite_document, name="worksite_document"),
    path("photos/<int:pk>/", views.worksite_photo, name="worksite_photo"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/fichier/", views.file, name="file"),
    path("<int:pk>/modifier/", views.edit, name="edit"),
    path("<int:pk>/retirer/", views.remove, name="remove"),
]
