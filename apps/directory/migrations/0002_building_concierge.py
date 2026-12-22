import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Concierge de l'immeuble (demande A10, D-616) : une colonne facultative ajoutée, que la
    version encore en service ignore (D-071)."""

    dependencies = [("directory", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="building",
            name="concierge",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="concierge_of",
                to="directory.person",
                verbose_name="concierge",
            ),
        ),
    ]
