from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    label = "accounts"
    verbose_name = "Comptes"

    def ready(self):
        from apps.core import follow_up

        from . import (
            open_work,
            signals,  # noqa: F401  (branche les récepteurs du journal)
        )

        follow_up.register(open_work.follow_up)
