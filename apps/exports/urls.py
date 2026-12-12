from django.urls import path

from apps.interventions.converters import NUMBER

from . import views

app_name = "exports"

# Lecture seule, Bureau et Direction (contracts/routes.md, L5).
urlpatterns = [
    path("exports/liste.xlsx", views.list_xlsx, name="list_xlsx"),
    path("exports/liste.csv", views.list_csv, name="list_csv"),
    path(f"interventions/<{NUMBER}:number>/rapport.pdf", views.report_pdf, name="report_pdf"),
]
