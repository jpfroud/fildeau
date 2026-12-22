from django.db import migrations, models


class Migration(migrations.Migration):
    """Concierge lu dans un bon en plus du contact (demande A10, D-618) : colonnes ajoutées avec
    une valeur par défaut en base, que la version encore en service ignore (D-071)."""

    dependencies = [("intake", "0002_message_text")]

    operations = [
        migrations.AddField(
            model_name="receivedorder",
            name="concierge_read_from",
            field=models.CharField(
                blank=True,
                choices=[("pdf", "lu dans le PDF"), ("email", "lu dans l'e-mail")],
                db_default="",
                default="",
                max_length=5,
                verbose_name="concierge lu dans",
            ),
        ),
        migrations.AddField(
            model_name="receivedorder",
            name="proposed_concierge_name",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=200,
                verbose_name="concierge proposé",
            ),
        ),
        migrations.AddField(
            model_name="receivedorder",
            name="proposed_concierge_phone",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=50,
                verbose_name="téléphone du concierge proposé",
            ),
        ),
    ]
