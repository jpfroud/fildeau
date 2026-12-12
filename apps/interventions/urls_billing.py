"""Listes du contrôle et vue de suivi du bureau (L4, D-049, D-050, contracts/routes.md)."""

from django.urls import path

from . import views_billing

app_name = "billing"

urlpatterns = [
    path("a-facturer/", views_billing.to_invoice, name="to_invoice"),
    path("a-reprogrammer/", views_billing.to_reschedule, name="to_reschedule"),
    path("suivi/", views_billing.tracking_page, name="tracking"),
]
