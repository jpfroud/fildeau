from django.urls import path

from . import views, views_suggest

app_name = "directory"

urlpatterns = [
    path("repertoire/", views.index, name="index"),
    path("repertoire/demandeurs/<int:pk>/", views.requester, name="requester"),
    path(
        "repertoire/demandeurs/<int:pk>/modifier/",
        views.requester_update,
        name="requester_update",
    ),
    path("repertoire/immeubles/<int:pk>/", views.building, name="building"),
    path("repertoire/immeubles/<int:pk>/modifier/", views.building_update, name="building_update"),
    path("repertoire/lieux/<int:pk>/", views.location, name="location"),
    path("repertoire/lieux/<int:pk>/modifier/", views.location_update, name="location_update"),
    path("repertoire/lieux/<int:pk>/occupant/", views.occupant, name="occupant"),
    # Dates corrigées, départ noté, ligne enregistrée par erreur retirée (R09-4, D-782).
    path(
        "repertoire/occupants/<int:pk>/modifier/",
        views.occupancy_update,
        name="occupancy_update",
    ),
    path(
        "repertoire/occupants/<int:pk>/retirer/",
        views.occupancy_remove,
        name="occupancy_remove",
    ),
    path("repertoire/personnes/<int:pk>/", views.person, name="person"),
    path("repertoire/personnes/<int:pk>/modifier/", views.person_update, name="person_update"),
    path("repertoire/personnes/<int:pk>/effacer/", views.person_erase, name="person_erase"),
    # Une fiche à laquelle rien ne se rattache (R09-13, D-784).
    path(
        "repertoire/demandeurs/<int:pk>/supprimer/",
        views.record_remove,
        {"kind": "requester"},
        name="requester_remove",
    ),
    path(
        "repertoire/immeubles/<int:pk>/supprimer/",
        views.record_remove,
        {"kind": "building"},
        name="building_remove",
    ),
    path(
        "repertoire/lieux/<int:pk>/supprimer/",
        views.record_remove,
        {"kind": "location"},
        name="location_remove",
    ),
    path(
        "repertoire/personnes/<int:pk>/supprimer/",
        views.record_remove,
        {"kind": "person"},
        name="person_remove",
    ),
    # Lot F11 (FR-006) : entreprises des sous-traitants.
    path("repertoire/entreprises/<int:pk>/", views.company, name="company"),
    path("repertoire/entreprises/<int:pk>/modifier/", views.company_update, name="company_update"),
    path("suggestions/<str:kind>/", views_suggest.suggest, name="suggest"),
    path("suggestions/<str:kind>/choix/", views_suggest.choose, name="choose"),
    path(
        "suggestions/concierge/remplacer/",
        views_suggest.replace_concierge,
        name="replace_concierge",
    ),
]
