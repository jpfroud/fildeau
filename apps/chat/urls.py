"""Routes des groupes de discussion (contracts/routes.md), montées à ``/discussions/`` : la page
« Bientôt » de la rubrique est remplacée à la même adresse (D-144, revue R6)."""

from django.urls import path

from . import views, views_conversation

app_name = "chat"

urlpatterns = [
    path("", views.groups, name="groups"),
    path("tous/", views.all_groups, name="all"),
    path("nouveau/", views.create, name="create"),
    path("<int:pk>/", views_conversation.conversation, name="conversation"),
    path("<int:pk>/nouveaux/", views_conversation.poll, name="poll"),
    path("<int:pk>/precedents/", views_conversation.older, name="older"),
    path("<int:pk>/envoyer/", views_conversation.send, name="send"),
    path("<int:pk>/absent/", views_conversation.away, name="away"),
    path("<int:pk>/notifications/", views_conversation.mute, name="mute"),
    path(
        "<int:pk>/messages/<int:message_id>/retirer/",
        views_conversation.retract,
        name="retract",
    ),
    path(
        "<int:pk>/messages/<int:message_id>/pouce/",
        views_conversation.thumbs_up,
        name="thumbs_up",
    ),
    path("<int:pk>/membres/", views.members, name="members"),
    path("<int:pk>/membres/<int:user_id>/retirer/", views.take_out, name="take_out"),
    path("<int:pk>/rejoindre/", views.join, name="join"),
    path("<int:pk>/archiver/", views.archive, name="archive"),
    path("<int:pk>/reactiver/", views.reactivate, name="reactivate"),
    path("fichiers/<int:pk>/", views_conversation.file, name="file"),
    path("fichiers/<int:pk>/voir/", views_conversation.photo_open, name="photo_open"),
    path("fichiers/<int:pk>/vignette/", views_conversation.thumb, name="thumb"),
]
