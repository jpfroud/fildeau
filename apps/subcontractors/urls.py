"""Routes des sous-traitants (lot F11, contracts/routes.md) : son accueil, puis les pages du
bureau sous /chantiers/sous-traitants/."""

from django.urls import path

from . import views

app_name = "subcontractors"

urlpatterns = [
    path("sous-traitant/", views.home, name="home"),
]
