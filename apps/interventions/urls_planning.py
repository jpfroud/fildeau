"""Planning du bureau : mois, semaine, jour, absences et à planifier (contracts/routes.md)."""

from django.urls import path

from . import views_planning

app_name = "planning"

urlpatterns = [
    path("planning/", views_planning.week, name="week"),
    path("planning/mois/", views_planning.month, name="month"),
    path("planning/jour/", views_planning.day, name="day"),
    path("planning/absences/", views_planning.absence_list, name="absences"),
    path(
        "planning/absences/<int:absence_id>/retirer/",
        views_planning.absence_remove,
        name="absence_remove",
    ),
    path("a-planifier/", views_planning.to_plan, name="to_plan"),
]
