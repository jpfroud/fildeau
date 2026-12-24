"""Planning du bureau : mois, semaine, jour, absences, rendez-vous simples (spécification 025) et
à planifier (contracts/routes.md)."""

from django.urls import path

from . import views_meetings, views_planning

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
    path("planning/liste/", views_planning.person_list, name="person_list"),
    path("planning/rendez-vous/nouveau/", views_meetings.meeting_new, name="meeting_new"),
    path("planning/rendez-vous/personnes/", views_meetings.meeting_people, name="meeting_people"),
    path("planning/rendez-vous/<int:meeting_id>/", views_meetings.meeting_detail, name="meeting"),
    path(
        "planning/rendez-vous/<int:meeting_id>/modifier/",
        views_meetings.meeting_edit,
        name="meeting_edit",
    ),
    path(
        "planning/rendez-vous/<int:meeting_id>/retirer/",
        views_meetings.meeting_remove,
        name="meeting_remove",
    ),
    path(
        "planning/rendez-vous/<int:meeting_id>/rendue/",
        views_meetings.meeting_handed,
        name="meeting_handed",
    ),
    path("a-planifier/", views_planning.to_plan, name="to_plan"),
]
