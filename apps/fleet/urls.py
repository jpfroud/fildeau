"""Adresses de la rubrique « Géolocalisation » (lot F12 ; contracts/routes.md), sous
/geolocalisation/, l'adresse de l'ancienne page « bientôt » de la rubrique."""

from django.urls import path

from . import views

app_name = "fleet"

urlpatterns = [
    path("", views.day_map, name="map"),
    path("carte.json", views.map_data, name="map_data"),
    path("vehicules/", views.vehicles, name="vehicles"),
    path("vehicules/nouveau/", views.vehicle_add, name="vehicle_add"),
    path("vehicules/<int:pk>/", views.vehicle, name="vehicle"),
    path("vehicules/<int:pk>/modifier/", views.vehicle_edit, name="vehicle_edit"),
    # « Service fait » et « Expertise passée » (G4) : la prochaine date seule.
    path(
        "vehicules/<int:pk>/service-fait/",
        views.deadline_done,
        {"field": "service_due"},
        name="service_done",
    ),
    path(
        "vehicules/<int:pk>/expertise-passee/",
        views.deadline_done,
        {"field": "inspection_due"},
        name="inspection_done",
    ),
    path("vehicules/<int:pk>/retirer/", views.vehicle_retire, name="vehicle_retire"),
    path("vehicules/<int:pk>/remettre/", views.vehicle_restore, name="vehicle_restore"),
    path("positions/", views.reception, name="reception"),
    path("positions/activer/", views.reception_on, name="reception_on"),
    path("positions/couper/", views.reception_off, name="reception_off"),
    path("traceurs/", views.tracker, name="tracker"),
]
