"""Adresses de la rubrique « Tableaux » (lot F15, contracts/routes.md), sous /tableaux/."""

from django.urls import path

from . import views, views_import

app_name = "tables"

urlpatterns = [
    path("", views.index, name="index"),
    path("chantiers/", views.worksites, name="worksites"),
    path("sans-bon/", views.no_order, name="no_order"),
    path("heures/", views.hours, name="hours"),
    path("a-facturer/", views.to_invoice, name="to_invoice"),
    path("entretiens/", views.maintenance, name="maintenance"),
    path("statistiques/", views.statistics, name="stats"),
    path("import/", views_import.page, name="import"),
    path("import/verifier/", views_import.check, name="import_check"),
    path("import/importer/", views_import.run, name="import_run"),
    path(
        "import/modele/<slug:kind>.<str:fmt>",
        views_import.template,
        name="import_template",
    ),
    path("<str:table>/export/<str:extension>/", views.export, name="export"),
]
