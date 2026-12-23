from django.apps import AppConfig
from django.core.validators import EmailValidator

# Les mots du champ, « E-mail » : la traduction de Django parle de « courriel » (constat R05-4).
BAD_EMAIL = "Écrivez une adresse e-mail valide, par exemple nom@example.com."


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    label = "core"
    verbose_name = "Socle"

    def ready(self):
        EmailValidator.message = BAD_EMAIL
