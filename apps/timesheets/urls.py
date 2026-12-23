"""Adresses des heures (lot F6, spec 015, contracts/routes.md)."""

from django.urls import path

from . import views, views_export, views_mine

app_name = "timesheets"

urlpatterns = [
    path("heures/", views.week, name="week"),
    path("heures/valider/", views.validate_all, name="validate_all"),
    path("heures/<int:pk>/", views.person, name="person"),
    path("heures/<int:pk>/valider/", views.validate, name="validate"),
    path("heures/<int:pk>/rouvrir/", views.reopen, name="reopen"),
    path("heures/<int:pk>/mois.xlsx", views_export.month_xlsx, name="month_xlsx"),
    path("heures/<int:pk>/mois.csv", views_export.month_csv, name="month_csv"),
    path("heures/<int:pk>/supplementaires/", views.overtime_add, name="overtime_add"),
    path(
        "heures/supplementaires/<int:pk>/retirer/",
        views.overtime_remove,
        name="overtime_remove",
    ),
    path("heures/demandes/", views.requests, name="requests"),
    path("heures/demandes/<int:pk>/repondre/", views.request_answer, name="request_answer"),
    path(
        "heures/demandes/<int:pk>/chronometre/arreter/",
        views.request_timer_stop,
        name="request_timer_stop",
    ),
    path("profil/heures/", views_mine.mine, name="mine"),
    path("profil/heures/correction/", views_mine.my_request_new, name="my_request_new"),
    path(
        "profil/heures/correction/<int:pk>/retirer/",
        views_mine.my_request_withdraw,
        name="my_request_withdraw",
    ),
    path("profil/heures/supplementaires/", views_mine.my_overtime_add, name="my_overtime_add"),
    path(
        "profil/heures/supplementaires/<int:pk>/retirer/",
        views_mine.my_overtime_remove,
        name="my_overtime_remove",
    ),
]
