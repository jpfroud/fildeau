"""Recette P50-6 (D-790) : « Déjà pris avant Fildeau » dans les droits annuels.

Migration d'ajout, compatible avec la version en service : la colonne a une valeur par défaut
dans la base (0), que la version d'avant laisse à chaque ligne qu'elle écrit.
"""

import django.db.models.expressions
import django.db.models.functions.math
import django.db.models.lookups
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("staff", "0003_work_email_and_documents")]

    operations = [
        migrations.AddField(
            model_name="leaveentitlement",
            name="taken_before",
            field=models.DecimalField(
                db_default=0,
                decimal_places=1,
                default=0,
                max_digits=5,
                verbose_name="déjà pris avant Fildeau (jours)",
            ),
        ),
        migrations.AddConstraint(
            model_name="leaveentitlement",
            constraint=models.CheckConstraint(
                condition=models.Q(("taken_before__gte", 0), ("taken_before__lte", 365)),
                name="staff_entitlement_before_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="leaveentitlement",
            constraint=models.CheckConstraint(
                condition=django.db.models.lookups.Exact(
                    django.db.models.functions.math.Mod(
                        django.db.models.expressions.CombinedExpression(
                            models.F("taken_before"), "*", models.Value(2)
                        ),
                        1,
                    ),
                    0,
                ),
                name="staff_entitlement_before_half",
            ),
        ),
    ]
