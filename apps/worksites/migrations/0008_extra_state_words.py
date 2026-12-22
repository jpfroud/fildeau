# Mot de l'état d'un travail supplémentaire non classé : « À décider » au lieu de « À classer »
# (relecture iOS R-42, D-539). Seul le libellé des choix change, pas leurs valeurs : aucune
# instruction SQL, la version encore en service lit et écrit les mêmes valeurs (D-071).

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("worksites", "0007_step_moment"),
    ]

    operations = [
        migrations.AlterField(
            model_name="extrawork",
            name="state",
            field=models.CharField(
                choices=[
                    ("to_classify", "À décider"),
                    ("billable", "À facturer"),
                    ("not_billable", "Non facturable"),
                ],
                db_default="to_classify",
                default="to_classify",
                max_length=20,
                verbose_name="état",
            ),
        ),
    ]
