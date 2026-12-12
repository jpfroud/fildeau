"""Routes de Fildeau. Chaque vue déclare sa politique d'accès (contracts/routes.md)."""

from django.urls import include, path

from apps.accounts import views as account_views
from apps.core import views as core_views
from apps.core import views_settings

urlpatterns = [
    path("", account_views.home, name="home"),
    path("healthz", core_views.healthz, name="healthz"),
    path("reglages/", views_settings.site_settings, name="site_settings"),
    path("reglages/logo/", views_settings.site_logo, name="site_logo"),
    path("", include("apps.accounts.urls")),
    path("", include("apps.directory.urls")),
    path("interventions/", include("apps.interventions.urls")),
    path("pieces-jointes/", include("apps.interventions.urls_attachments")),
]
