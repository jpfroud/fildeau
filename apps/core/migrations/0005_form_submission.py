# Jeton d'envoi d'un formulaire (D-040, D-562) : une table neuve, rien d'autre. La version encore
# en service l'ignore, et continue de tourner sur la base migrée (D-071).

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_auditentry_object_index"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FormSubmission",
            fields=[
                (
                    "token",
                    models.UUIDField(primary_key=True, serialize=False, verbose_name="jeton"),
                ),
                ("path", models.CharField(max_length=200, verbose_name="adresse du formulaire")),
                (
                    "created_at",
                    models.DateTimeField(default=django.utils.timezone.now, verbose_name="reçu le"),
                ),
                (
                    "actor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="envoyé par",
                    ),
                ),
            ],
            options={
                "verbose_name": "envoi d'un formulaire",
                "verbose_name_plural": "envois des formulaires",
            },
        ),
    ]
