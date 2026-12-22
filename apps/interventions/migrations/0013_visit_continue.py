# Passage « Continue comme prévu » (recette R14-1, D-756) : un travail prévu sur plusieurs jours
# enregistre son passage avant le dernier jour sans motif, et l'intervention reste planifiée.
# Les deux contraintes s'élargissent seulement : la version encore en service pendant la mise
# en ligne n'écrit jamais cette issue, et chaque ligne existante les respecte déjà. Aucune
# donnée reprise.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("interventions", "0012_attachment_prices"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="visit",
            name="interventions_visit_outcome_valid",
        ),
        migrations.RemoveConstraint(
            model_name="visit",
            name="interventions_visit_reason_with_continue",
        ),
        migrations.AlterField(
            model_name="visit",
            name="outcome",
            field=models.CharField(
                choices=[
                    ("terminee", "Intervention terminée"),
                    ("a_poursuivre", "À poursuivre"),
                    ("continue", "Continue comme prévu"),
                ],
                max_length=20,
                verbose_name="issue",
            ),
        ),
        migrations.AddConstraint(
            model_name="visit",
            constraint=models.CheckConstraint(
                condition=models.Q(("outcome__in", ["terminee", "a_poursuivre", "continue"])),
                name="interventions_visit_outcome_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="visit",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("outcome", "a_poursuivre"),
                        models.Q(("continue_reason_kind", ""), _negated=True),
                    ),
                    models.Q(
                        ("outcome__in", ["terminee", "continue"]),
                        ("continue_access", ""),
                        ("continue_reason", ""),
                        ("continue_reason_kind", ""),
                    ),
                    _connector="OR",
                ),
                name="interventions_visit_reason_with_continue",
            ),
        ),
    ]
