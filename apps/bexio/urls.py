"""Adresses de bexio (contracts/routes.md) : toutes en 404 sans activation, refusées au terrain."""

from django.urls import path

from . import views

app_name = "bexio"

urlpatterns = [
    path("reglages/bexio/", views.settings_tab, name="settings"),
    path("reglages/bexio/relier/", views.connect, name="connect"),
    path("reglages/bexio/retour/", views.callback, name="callback"),
    path("reglages/bexio/deconnecter/", views.disconnect, name="disconnect"),
    path("reglages/bexio/articles/", views.articles, name="articles"),
    path("reglages/bexio/article/", views.article, name="article"),
]
