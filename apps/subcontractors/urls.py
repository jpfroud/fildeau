"""Routes des sous-traitants (lot F11, contracts/routes.md) : son accueil, puis les pages du
bureau sous /chantiers/sous-traitants/ (onglet de la rubrique « Chantiers », D-304)."""

from django.urls import path

from . import views

app_name = "subcontractors"

OFFICE = "chantiers/sous-traitants/"

urlpatterns = [
    path("sous-traitant/", views.home, name="home"),
    path(OFFICE, views.subcontractor_list, name="list"),
    path(f"{OFFICE}nouveau/", views.create, name="create"),
    path(f"{OFFICE}<int:pk>/", views.detail, name="detail"),
    path(f"{OFFICE}<int:pk>/modifier/", views.edit, name="edit"),
    path(f"{OFFICE}<int:pk>/fin-acces/", views.end_access, name="end_access"),
    path(f"{OFFICE}<int:pk>/mot-de-passe/", views.password, name="password"),
    path(f"{OFFICE}<int:pk>/debloquer/", views.unlock, name="unlock"),
    path(
        f"{OFFICE}<int:pk>/double-authentification/",
        views.two_factor_reset,
        name="two_factor_reset",
    ),
]
