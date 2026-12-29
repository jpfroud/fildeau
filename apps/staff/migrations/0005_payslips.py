"""Fiches de salaire (D-864) : une sorte de plus et son mois, « period ».

Migration d'ajout, compatible avec la version en service (D-071) : la colonne est facultative et la
version d'avant, qui ne range aucune fiche de salaire, la laisse vide, comme les contraintes le
demandent. La contrainte des sortes est refaite plus large dans la même transaction.
"""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("staff", "0004_taken_before"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="employeedocument",
            name="staff_document_kind_valid",
        ),
        migrations.AddField(
            model_name="employeedocument",
            name="period",
            field=models.DateField(blank=True, null=True, verbose_name="mois"),
        ),
        migrations.AlterField(
            model_name="employeedocument",
            name="kind",
            field=models.CharField(
                choices=[
                    ("contrat", "Contrat"),
                    ("permis", "Permis"),
                    ("attestation", "Attestation"),
                    ("formation", "Certificat de formation"),
                    ("salaire", "Fiche de salaire"),
                ],
                max_length=12,
                verbose_name="sorte",
            ),
        ),
        migrations.AddConstraint(
            model_name="employeedocument",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("kind__in", ["contrat", "permis", "attestation", "formation", "salaire"])
                ),
                name="staff_document_kind_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="employeedocument",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("content_type", "application/pdf"),
                        ("kind", "salaire"),
                        ("period__day", 1),
                        ("period__isnull", False),
                    ),
                    models.Q(
                        models.Q(("kind", "salaire"), _negated=True), ("period__isnull", True)
                    ),
                    _connector="OR",
                ),
                name="staff_document_payslip_valid",
            ),
        ),
    ]
