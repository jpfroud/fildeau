"""Adresses du dépôt (spec 017, contracts/routes.md) sous ``/depot/``."""

from django.urls import path

from . import views, views_field

app_name = "stock"

urlpatterns = [
    # Bureau (US2, US4).
    path("", views.index, name="index"),
    path("articles/nouveau/", views.article_new, name="article_new"),
    path("articles/<int:pk>/", views.article, name="article"),
    path("articles/<int:pk>/modifier/", views.article_edit, name="article_edit"),
    path("articles/<int:pk>/entree/", views.entry, name="entry"),
    path("articles/<int:pk>/inventaire/", views.count, name="count"),
    path("articles/<int:pk>/archiver/", views.archive, name="archive"),
    path("articles/<int:pk>/reactiver/", views.reactivate, name="reactivate"),
    path("familles/", views.families, name="families"),
    path("familles/<int:pk>/renommer/", views.family_rename, name="family_rename"),
    path("familles/<int:pk>/retirer/", views.family_remove, name="family_remove"),
    path("mouvements/", views.movements, name="movements"),
    # Paramètres › Dépôt, pour la Direction (US3).
    path("reglages/", views.stock_settings, name="settings"),
    # Terrain (US1, US5).
    path("pris/", views_field.take, name="take"),
    path("pris/<int:pk>/annuler/", views_field.take_cancel, name="take_cancel"),
]
