# Unité changée (R51-5, D-693) : une sorte de mouvement de plus. Les quatre règles s'élargissent
# seulement : la version encore en service pendant la mise en ligne n'écrit que les sortes d'avant,
# que ces règles acceptent, comme toutes les lignes déjà enregistrées (D-071).

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("stock", "0001_initial")]

    operations = [
        migrations.RemoveConstraint(
            model_name="movement",
            name="stock_movement_kind_valid",
        ),
        migrations.RemoveConstraint(
            model_name="movement",
            name="stock_movement_quantity_sign",
        ),
        migrations.RemoveConstraint(
            model_name="movement",
            name="stock_movement_count_balance",
        ),
        migrations.RemoveConstraint(
            model_name="movement",
            name="stock_movement_note_kinds",
        ),
        migrations.AlterField(
            model_name="movement",
            name="kind",
            field=models.CharField(
                choices=[
                    ("start", "Stock de départ"),
                    ("take", "Prise"),
                    ("cancel", "Prise annulée"),
                    ("entry", "Entrée"),
                    ("count", "Inventaire"),
                    ("unit", "Unité changée"),
                ],
                max_length=10,
                verbose_name="type",
            ),
        ),
        migrations.AddConstraint(
            model_name="movement",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("kind__in", ["start", "take", "cancel", "entry", "count", "unit"])
                ),
                name="stock_movement_kind_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="movement",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind", "take"), ("quantity__lt", 0)),
                    models.Q(("kind__in", ("cancel", "entry")), ("quantity__gt", 0)),
                    models.Q(("kind", "start"), ("quantity__gte", 0)),
                    ("kind__in", ("count", "unit")),
                    _connector="OR",
                ),
                name="stock_movement_quantity_sign",
            ),
        ),
        migrations.AddConstraint(
            model_name="movement",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind__in", ("count", "unit")), _negated=True),
                    ("balance__gte", 0),
                    _connector="OR",
                ),
                name="stock_movement_count_balance",
            ),
        ),
        migrations.AddConstraint(
            model_name="movement",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("note", ""), ("kind__in", ("entry", "count", "unit")), _connector="OR"
                ),
                name="stock_movement_note_kinds",
            ),
        ),
    ]
