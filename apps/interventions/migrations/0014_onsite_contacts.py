# Contacts sur place après le premier (D-872) : une table d'ajout seulement. Le premier contact garde
# ses colonnes ; la version encore en service pendant la mise en ligne ne connaît pas la table et
# n'a pas à la connaître (D-071). Aucune donnée reprise.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("directory", "0002_building_concierge"),
        ("interventions", "0013_visit_continue"),
    ]

    operations = [
        migrations.CreateModel(
            name="OnsiteContact",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("occupant", "Occupant"),
                            ("concierge", "Concierge"),
                            ("autre", "Autre"),
                        ],
                        default="autre",
                        max_length=20,
                        verbose_name="rôle",
                    ),
                ),
                ("position", models.PositiveSmallIntegerField(verbose_name="ordre")),
                (
                    "intervention",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="more_contacts",
                        to="interventions.intervention",
                        verbose_name="intervention",
                    ),
                ),
                (
                    "person",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="more_contacts+",
                        to="directory.person",
                        verbose_name="personne",
                    ),
                ),
            ],
            options={
                "verbose_name": "contact sur place",
                "verbose_name_plural": "contacts sur place",
                "ordering": ["position"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("intervention", "person"),
                        name="interventions_onsitecontact_person_once",
                    ),
                    models.UniqueConstraint(
                        fields=("intervention", "position"),
                        name="interventions_onsitecontact_position",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("role__in", ["occupant", "concierge", "autre"])),
                        name="interventions_onsitecontact_role_valid",
                    ),
                ],
            },
        ),
    ]
