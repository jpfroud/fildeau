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

    def purge_expired(self) -> str:
        """Crochet de la purge de nuit : jetons d'envoi de plus de 90 jours (D-908)."""
        from .models import FormSubmission
        from .submissions import forget_old

        count = forget_old(FormSubmission)
        return f"Jetons d'envoi anciens effacés : {count}." if count else ""
