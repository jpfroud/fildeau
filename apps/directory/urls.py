from django.urls import path

from . import views, views_suggest

app_name = "directory"

urlpatterns = [
    path("repertoire/", views.index, name="index"),
    path("repertoire/demandeurs/<int:pk>/", views.requester, name="requester"),
    path("repertoire/immeubles/<int:pk>/", views.building, name="building"),
    path("repertoire/immeubles/<int:pk>/modifier/", views.building_update, name="building_update"),
    path("repertoire/lieux/<int:pk>/", views.location, name="location"),
    path("repertoire/lieux/<int:pk>/modifier/", views.location_update, name="location_update"),
    path("repertoire/lieux/<int:pk>/occupant/", views.occupant, name="occupant"),
    path("repertoire/personnes/<int:pk>/", views.person, name="person"),
    path("repertoire/personnes/<int:pk>/effacer/", views.person_erase, name="person_erase"),
    path("suggestions/<str:kind>/", views_suggest.suggest, name="suggest"),
    path("suggestions/<str:kind>/choix/", views_suggest.choose, name="choose"),
]
