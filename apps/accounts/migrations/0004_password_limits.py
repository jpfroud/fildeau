"""Mot de passe provisoire à changer dans les 30 jours (D-556) et essais du mot de passe actuel
(D-555).

Colonnes nouvelles seulement, remplies par la base : la version précédente continue de lire et
d'écrire les comptes (déploiement sans interruption, retour arrière). ``provisional_since`` prend
l'heure de la migration pour les comptes déjà créés : leur délai part de la mise en ligne.
"""

import django.db.models.functions.datetime
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_subcontractors"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="last_password_failure_at",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="dernier mot de passe actuel faux le"
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="password_failures",
            field=models.PositiveSmallIntegerField(
                db_default=0, default=0, verbose_name="mots de passe actuels faux de suite"
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="provisional_since",
            field=models.DateTimeField(
                db_default=django.db.models.functions.datetime.Now(),
                default=django.utils.timezone.now,
                help_text="Ne compte que tant que le mot de passe est à changer.",
                verbose_name="mot de passe provisoire donné le",
            ),
        ),
    ]
