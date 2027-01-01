"""Adresses de bexio (contracts/routes.md) : toutes en 404 sans activation, refusées au terrain."""

from django.urls import path

from apps.interventions.converters import NUMBER
from apps.worksites.converters import NUMBER as SITE

from . import views

app_name = "bexio"

urlpatterns = [
    path("reglages/bexio/", views.settings_tab, name="settings"),
    path("reglages/bexio/relier/", views.connect, name="connect"),
    path("reglages/bexio/retour/", views.callback, name="callback"),
    path("reglages/bexio/deconnecter/", views.disconnect, name="disconnect"),
    path("reglages/bexio/articles/", views.articles, name="articles"),
    path("reglages/bexio/article/", views.article, name="article"),
    path("bexio/demandeurs/<int:pk>/contact/", views.contact_choose, name="contact_search"),
    path("bexio/demandeurs/<int:pk>/contact/", views.contact_choose, name="contact_link"),
    path("bexio/demandeurs/<int:pk>/contact/retirer/", views.contact_unlink, name="contact_unlink"),
    path("bexio/demandeurs/<int:pk>/contact/nouveau/", views.contact_create, name="contact_create"),
    path(
        f"bexio/interventions/<{NUMBER}:number>/facture/",
        views.intervention_draft,
        name="intervention_draft",
    ),
    path(
        f"bexio/interventions/<{NUMBER}:number>/facture/vu/",
        views.intervention_seen,
        name="intervention_seen",
    ),
    path(f"bexio/chantiers/<{SITE}:number>/facture/", views.worksite_draft, name="worksite_draft"),
    path(
        f"bexio/chantiers/<{SITE}:number>/facture/vu/",
        views.worksite_seen,
        name="worksite_seen",
    ),
    path("bexio/devis/", views.quotes, name="quotes"),
    path("bexio/relire/", views.refresh, name="refresh"),
]
