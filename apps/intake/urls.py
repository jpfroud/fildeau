"""Routes des bons reçus (contracts/routes.md) : toutes au bureau, l'état de la relève à la
Direction."""

from django.urls import path

from . import views

app_name = "intake"

urlpatterns = [
    path("bons/", views.inbox, name="inbox"),
    path("bons/deposer/", views.upload, name="upload"),
    path("bons/<int:pk>/", views.detail, name="detail"),
    path("bons/<int:pk>/contact/", views.contact, name="contact"),
    path("bons/<int:pk>/fichier/", views.order_file, name="file"),
    path("bons/<int:pk>/creer-la-demande/", views.create_request, name="create_request"),
    path("bons/<int:pk>/adresse/<int:rank>/", views.choose_address, name="choose_address"),
    path("bons/<int:pk>/rattacher/", views.attach, name="attach"),
    path("bons/<int:pk>/classer/", views.dismiss, name="dismiss"),
    path("bons/<int:pk>/supprimer/", views.delete, name="delete"),
    path("bons/<int:pk>/remettre/", views.restore, name="restore"),
    path("bons/<int:pk>/detacher/", views.detach, name="detach"),
    path("reglages/bons/", views.mailbox, name="mailbox"),
]
