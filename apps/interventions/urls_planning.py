"""Planning du bureau : la semaine et les demandes à planifier (US3, contracts/routes.md)."""

from django.urls import path

from . import views_planning

app_name = "planning"

urlpatterns = [
    path("planning/", views_planning.week, name="week"),
    path("a-planifier/", views_planning.to_plan, name="to_plan"),
]
