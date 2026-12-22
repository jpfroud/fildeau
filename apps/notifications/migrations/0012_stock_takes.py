# Dépôt (D-686) : les prises qu'annonce une ligne de la cloche, pour dire celle qu'on annule. Une
# table de liens, rien d'autre : la version encore en service pendant la mise en ligne écrit ses
# lignes sans elle (D-071) ; une ligne d'avant, sans lien, garde simplement son texte. Numéro : à
# la suite de 0011_meetings (spécification 025).

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0011_meetings"),
        ("stock", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="stock_takes",
            field=models.ManyToManyField(
                blank=True,
                related_name="+",
                to="stock.movement",
                verbose_name="prises annoncées",
            ),
        ),
    ]
