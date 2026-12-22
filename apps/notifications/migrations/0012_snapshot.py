# La cloche garde ce que la personne savait à l'envoi (D-625, constats R27-3, R26-5, R26-6,
# R32-2, R32-3) : deux colonnes ajoutées, « objet » et « lieu », vides par défaut dans la base
# (``db_default``) : la version encore en service pendant la mise en ligne écrit ses lignes sans
# elles, qui restent vides et s'affichent comme avant. Aucune donnée reprise.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0011_meetings"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="title",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=200,
                verbose_name="objet à l'envoi",
            ),
        ),
        migrations.AddField(
            model_name="notification",
            name="place",
            field=models.CharField(
                blank=True,
                db_default="",
                default="",
                max_length=200,
                verbose_name="lieu à l'envoi",
            ),
        ),
    ]
