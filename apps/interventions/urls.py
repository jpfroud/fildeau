from django.urls import path, register_converter

from . import views, views_attachments


class NumberConverter:
    """Numéro d'une intervention : « AAAA-NNNN » (quatre chiffres ou plus après le tiret)."""

    regex = r"[0-9]{4}-[0-9]{4,}"

    def to_python(self, value: str) -> str:
        return value

    def to_url(self, value) -> str:
        return str(value)


register_converter(NumberConverter, "numero")

app_name = "interventions"

urlpatterns = [
    path("", views.intervention_list, name="list"),
    path("nouvelle/", views.create, name="create"),
    path("<numero:number>/", views.detail, name="detail"),
    path("<numero:number>/modifier/", views.update, name="update"),
    path("<numero:number>/pieces-jointes/", views_attachments.add, name="attachments_add"),
]
