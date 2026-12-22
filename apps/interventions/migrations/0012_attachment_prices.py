# Documents d'une intervention (D-643) : « Contient des prix », faux par défaut dans la base
# (``db_default``) ; la version encore en service pendant la mise en ligne écrit ses lignes
# sans lui. Le texte d'aide de « visible par le technicien » change, sans toucher la base.
# Aucune donnée reprise : les pièces déjà jointes gardent leur visibilité.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("interventions", "0011_meetings"),
    ]

    operations = [
        migrations.AddField(
            model_name="attachment",
            name="has_prices",
            field=models.BooleanField(
                db_default=False, default=False, verbose_name="contient des prix"
            ),
        ),
        migrations.AlterField(
            model_name="attachment",
            name="visible_to_field",
            field=models.BooleanField(
                help_text="Décochée par défaut pour le bon et les autres documents, cochée pour "
                "les photos (D-020, D-643).",
                verbose_name="visible par le technicien",
            ),
        ),
    ]
