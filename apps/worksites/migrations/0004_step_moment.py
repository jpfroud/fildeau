# Moment d'une étape de chantier (spécification 024, D-497, research.md R1) : « Toute la
# journée », « Matin », « Après-midi » ou « Heures précises », avec ses deux heures. Ajouts
# seulement : ``slot`` a un ``db_default`` (« journee »), les heures sont facultatives ; la
# version encore en service pendant la mise en ligne crée des étapes sans connaître ces colonnes,
# qui valent alors « Toute la journée » sans heures, et les contraintes ajoutées sont vraies pour
# elles comme pour toutes les étapes existantes (D-071). Numéro : le dernier arrivé renumérote
# (lot L5, « Ordre avec le lot L5 » du plan, revue technique RV4).

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("worksites", "0003_step_announced_end"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="step",
            name="end_time",
            field=models.TimeField(blank=True, null=True, verbose_name="heure de fin"),
        ),
        migrations.AddField(
            model_name="step",
            name="slot",
            field=models.CharField(
                choices=[
                    ("matin", "Matin"),
                    ("apres_midi", "Après-midi"),
                    ("journee", "Toute la journée"),
                    ("heure", "Heures précises"),
                ],
                db_default="journee",
                default="journee",
                max_length=10,
                verbose_name="moment",
            ),
        ),
        migrations.AddField(
            model_name="step",
            name="start_time",
            field=models.TimeField(blank=True, null=True, verbose_name="heure de début"),
        ),
        migrations.AddConstraint(
            model_name="step",
            constraint=models.CheckConstraint(
                condition=models.Q(("slot__in", ["matin", "apres_midi", "journee", "heure"])),
                name="worksites_step_slot_known",
            ),
        ),
        migrations.AddConstraint(
            model_name="step",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("slot", "heure"),
                        ("end_time__isnull", False),
                        ("start_time__isnull", False),
                        ("end_time__gt", models.F("start_time")),
                    ),
                    models.Q(
                        models.Q(("slot", "heure"), _negated=True),
                        ("end_time__isnull", True),
                        ("start_time__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="worksites_step_slot_times",
            ),
        ),
    ]
