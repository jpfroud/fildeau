"""Recette P50-1 (D-788) : « Heures suivies depuis le », dans « Horaires ».

Migration d'ajout, compatible avec la version en service (elle ignore la colonne, vide par
défaut). Aucune donnée n'est écrite ici (règle des migrations, ``apps/core/migration_safety``) :
sans date choisie, l'application des heures part de la plus ancienne journée notée
(``apps/timesheets/days.tracking_start``), et la page « Horaires » la propose.
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0005_form_submission")]

    operations = [
        migrations.AddField(
            model_name="sitesettings",
            name="hours_since",
            field=models.DateField(blank=True, null=True, verbose_name="heures suivies depuis le"),
        ),
    ]
