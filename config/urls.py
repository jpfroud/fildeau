"""Routes de Fildeau. Chaque vue déclare sa politique d'accès (contracts/routes.md)."""

from django.urls import include, path

from apps.accounts import views as account_views
from apps.core import views as core_views

urlpatterns = [
    path("", account_views.home, name="home"),
    path("healthz", core_views.healthz, name="healthz"),
    path("", include("apps.accounts.urls")),
    path("", include("apps.directory.urls")),
    path("interventions/", include("apps.interventions.urls")),
]
