from django.urls import path

from . import views, views_attachments, views_planning
from .converters import NUMBER

app_name = "interventions"

urlpatterns = [
    path("", views.intervention_list, name="list"),
    path("nouvelle/", views.create, name="create"),
    path(f"<{NUMBER}:number>/", views.detail, name="detail"),
    path(f"<{NUMBER}:number>/modifier/", views.update, name="update"),
    path(f"<{NUMBER}:number>/planifier/", views_planning.plan, name="plan"),
    path(f"<{NUMBER}:number>/pieces-jointes/", views_attachments.add, name="attachments_add"),
]
