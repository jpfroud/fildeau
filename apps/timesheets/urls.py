"""Adresses des heures (lot F6, spec 015, contracts/routes.md)."""

from django.urls import path

from . import views, views_mine

app_name = "timesheets"

urlpatterns = [
    path("heures/", views.week, name="week"),
    path("heures/valider/", views.validate_all, name="validate_all"),
    path("heures/<int:pk>/", views.person, name="person"),
    path("heures/<int:pk>/valider/", views.validate, name="validate"),
    path("heures/<int:pk>/rouvrir/", views.reopen, name="reopen"),
    path("profil/heures/", views_mine.mine, name="mine"),
]
