"""Adresses des notifications et des urgences (spec 004, contracts/routes.md)."""

from django.urls import path

from apps.interventions.converters import NUMBER

from . import views, views_urgent

app_name = "notifications"

urlpatterns = [
    path("notifications/", views.notification_list, name="list"),
    path("notifications/pastille/", views.bell, name="bell"),
    path("notifications/tout-lu/", views.read_all, name="read_all"),
    path("notifications/<int:pk>/", views.open_notification, name="open"),
    path("profil/notifications/", views.devices, name="devices"),
    path("profil/notifications/activer/", views.subscribe, name="subscribe"),
    path("profil/notifications/<int:pk>/essai/", views.test, name="test"),
    path("profil/notifications/<int:pk>/retirer/", views.remove, name="remove"),
    path("sw.js", views.service_worker, name="service_worker"),
    path(f"urgences/<{NUMBER}:number>/envoyer/", views_urgent.dispatch, name="dispatch"),
    path("urgences/<int:pk>/", views_urgent.card, name="card"),
    path("urgences/<int:pk>/renvoyer/", views_urgent.resend, name="resend"),
    path("urgences/<int:pk>/retirer/", views_urgent.withdraw, name="withdraw"),
    path("urgences/<int:pk>/repondre/", views_urgent.answer, name="answer"),
    path("urgences/<int:pk>/prendre/", views_urgent.take, name="take"),
    path("reglages/notifications/", views_urgent.alert_settings, name="settings"),
]
